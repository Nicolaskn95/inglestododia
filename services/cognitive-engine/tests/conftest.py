"""Shared offline pytest fixtures and deterministic stubs for cognitive-engine tests."""

from __future__ import annotations

import io
import math
import wave
from collections import deque
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient

from core.config import Settings
from core.dependencies import (
    get_clock,
    get_embeddings,
    get_fsrs_adapter,
    get_gemini_client,
    get_rag_repo,
    get_settings,
)
from core.embeddings import EMBEDDING_DIMENSIONS, l2_normalize
from core.gemini_client import (
    AttemptVerificationResult,
    GeminiDetectedChunkItem,
    GeminiDetectedErrorItem,
    GeminiProductionAnalysis,
    GeneratedScenarioPayload,
    StubGeminiClient,
    TabPromptContext,
)
from features.auth.dependencies import get_current_user, require_onboarded_user
from features.auth.schemas import UserDocument
from features.feedback_loop.schemas import AllowedHintType, ErrorCategory
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.music_immersion.schemas import LrcLineDTO, MusicCurationOutput
from main import app

DEFAULT_TEST_USER_ID = UUID("00000000-0000-4000-8000-000000000001")


def build_valid_wav_bytes(sample_rate: int = 24000, num_frames: int = 2400) -> bytes:
    """Build a minimal valid RIFF/WAVE 16-bit mono PCM byte payload."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(b"\x00\x00" * num_frames)
    return buffer.getvalue()


def make_unit_basis_vector(
    axis: int,
    dimensions: int = EMBEDDING_DIMENSIONS,
) -> list[float]:
    """Return an L2-normalized standard basis vector e_axis of length 768."""
    vec = [0.0] * dimensions
    vec[axis % dimensions] = 1.0
    return vec


def make_vector_with_exact_cosine(
    reference_vec: Sequence[float],
    target_cosine: float,
    orthogonal_axis: int,
) -> list[float]:
    """Construct a 768d unit vector with exact cosine `target_cosine` to `reference_vec`."""
    if not -1.0 <= target_cosine <= 1.0:
        raise ValueError(f"target_cosine must be in [-1.0, 1.0], got {target_cosine}.")

    u = l2_normalize(reference_vec)
    dims = len(u)

    # Pick a basis vector not collinear with u and apply Gram-Schmidt orthogonalization.
    axis = orthogonal_axis % dims
    if abs(u[axis]) > 0.99:
        axis = (axis + 1) % dims

    e_axis = make_unit_basis_vector(axis, dims)
    proj = u[axis]
    ortho = [e_axis[i] - proj * u[i] for i in range(dims)]
    ortho_unit = l2_normalize(ortho)

    sin_component = math.sqrt(max(0.0, 1.0 - target_cosine * target_cosine))
    combined = [target_cosine * u[i] + sin_component * ortho_unit[i] for i in range(dims)]
    return l2_normalize(combined)


class FrozenClock:
    """Deterministic ClockPort implementation with configurable and advanceable UTC time."""

    def __init__(self, initial_utc: datetime | None = None) -> None:
        base = initial_utc or datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)
        if base.tzinfo is None:
            base = base.replace(tzinfo=UTC)
        self._current: datetime = base.astimezone(UTC)

    def now_utc(self) -> datetime:
        """Return the currently pinned timezone-aware UTC timestamp."""
        return self._current

    def set_utc(self, target_utc: datetime) -> None:
        """Pin the frozen clock to a specific UTC datetime."""
        if target_utc.tzinfo is None:
            target_utc = target_utc.replace(tzinfo=UTC)
        self._current = target_utc.astimezone(UTC)

    def advance(self, delta: timedelta) -> datetime:
        """Advance the frozen clock by `delta` and return the new UTC timestamp."""
        self._current = self._current + delta
        return self._current


class DeterministicEmbeddingStub:
    """Offline EmbeddingPort mapping configured texts to orthogonal or exact-cosine 768d vectors."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self._dimensions: int = dimensions
        self._next_axis: int = 0
        self._exact_vectors: dict[str, list[float]] = {}
        self._pattern_vectors: dict[str, list[float]] = {}
        self._auto_cache: dict[str, list[float]] = {}

    def _allocate_axis(self) -> int:
        axis = self._next_axis
        self._next_axis += 1
        return axis

    def register_exact(self, text: str, vector: Sequence[float]) -> list[float]:
        """Bind an exact text string to a specific L2-normalized vector."""
        normalized = l2_normalize(vector)
        self._exact_vectors[text.strip().lower()] = normalized
        return list(normalized)

    def register_orthogonal_pattern(self, pattern: str) -> list[float]:
        """Bind a case-insensitive substring pattern to a fresh orthogonal unit basis vector."""
        vec = make_unit_basis_vector(self._allocate_axis(), self._dimensions)
        self._pattern_vectors[pattern.strip().lower()] = vec
        return list(vec)

    def register_with_cosine_pattern(
        self,
        pattern: str,
        *,
        reference_vec: Sequence[float],
        target_cosine: float,
    ) -> list[float]:
        """Bind a substring pattern to a unit vector having exact `target_cosine` to reference."""
        vec = make_vector_with_exact_cosine(
            reference_vec=reference_vec,
            target_cosine=target_cosine,
            orthogonal_axis=self._allocate_axis(),
        )
        self._pattern_vectors[pattern.strip().lower()] = vec
        return list(vec)

    def _resolve_vector(self, text: str) -> list[float]:
        key = text.strip().lower()
        if key in self._exact_vectors:
            return list(self._exact_vectors[key])

        # Match longest registered substring first for deterministic precedence
        for pattern in sorted(self._pattern_vectors, key=len, reverse=True):
            if pattern in key:
                return list(self._pattern_vectors[pattern])

        if key not in self._auto_cache:
            self._auto_cache[key] = make_unit_basis_vector(self._allocate_axis(), self._dimensions)
        return list(self._auto_cache[key])

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Deterministically embed a batch of texts into 768d unit vectors."""
        return [self._resolve_vector(text) for text in texts]


class LeakingGeminiStub:
    """Offline GeminiPort stub that intentionally attempts Stage 1 target_correction leaks."""

    def __init__(
        self,
        *,
        leaked_hint_prompt: str | None = None,
        verification_queue: Sequence[AttemptVerificationResult] = (),
        default_verification: AttemptVerificationResult | None = None,
        production_analysis_queue: Sequence[GeminiProductionAnalysis] = (),
        default_production_analysis: GeminiProductionAnalysis | None = None,
        tts_audio_bytes: bytes | None = None,
    ) -> None:
        self._leaked_hint_prompt: str | None = leaked_hint_prompt
        self._verification_queue: deque[AttemptVerificationResult] = deque(verification_queue)
        self._default_verification: AttemptVerificationResult = (
            default_verification
            or AttemptVerificationResult(
                target_structure_fixed=True,
                meaning_coherent=True,
                feedback_note="Default stub verification passed.",
            )
        )
        self._production_analysis_queue: deque[GeminiProductionAnalysis] = deque(
            production_analysis_queue
        )
        self._default_production_analysis: GeminiProductionAnalysis | None = (
            default_production_analysis
        )
        self._tts_audio_bytes: bytes = tts_audio_bytes or build_valid_wav_bytes()
        self._scenario_delegate: StubGeminiClient = StubGeminiClient()
        self.hint_calls: list[dict[str, str]] = []
        self.verification_calls: list[dict[str, str]] = []
        self.last_scenario_request: dict[str, object] | None = None
        self.production_analysis_calls: list[dict[str, object]] = []
        self.tts_calls: list[dict[str, str]] = []

    def enqueue_verification(self, result: AttemptVerificationResult) -> None:
        """Append a scripted AttemptVerificationResult to the FIFO response queue."""
        self._verification_queue.append(result)

    def enqueue_production_analysis(self, analysis: GeminiProductionAnalysis) -> None:
        """Append a scripted GeminiProductionAnalysis to the FIFO response queue."""
        self._production_analysis_queue.append(analysis)

    def set_production_analysis(self, analysis: GeminiProductionAnalysis) -> None:
        """Set the default GeminiProductionAnalysis returned by analyze_production."""
        self._default_production_analysis = analysis

    async def generate_stage1_hint(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        hint_type: str,
        context_sentence: str = "",
        tab_context: TabPromptContext | None = None,
        cefr_band: str = "B2",
    ) -> str:
        """Return a hint that intentionally leaks target_correction to test HintLeakGuard."""
        _ = (tab_context, cefr_band)
        self.hint_calls.append(
            {
                "original_span": original_span,
                "target_correction": target_correction,
                "error_category": error_category,
                "hint_type": hint_type,
                "context_sentence": context_sentence,
            }
        )
        if self._leaked_hint_prompt is not None:
            return self._leaked_hint_prompt
        return f"Try saying '{target_correction}' instead of '{original_span}'."

    async def verify_feedback_attempt(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        user_attempt: str,
        stage: Literal["stage_1_prompt", "stage_2_recast"],
        contrastive_explanation: str = "",
        cefr_band: str = "B2",
        tab_context: TabPromptContext | None = None,
    ) -> AttemptVerificationResult:
        """Return the next scripted verification result (or default)."""
        _ = (contrastive_explanation, cefr_band, tab_context)
        self.verification_calls.append(
            {
                "original_span": original_span,
                "target_correction": target_correction,
                "error_category": error_category,
                "user_attempt": user_attempt,
                "stage": stage,
            }
        )
        if self._verification_queue:
            return self._verification_queue.popleft()
        return self._default_verification

    async def generate_production_scenario(
        self,
        *,
        session_mode: str,
        session_track: str,
        modality: str,
        topic_title: str,
        topic_description: str,
        cefr_band: str,
        consolidated_items: list[str],
        target_items: list[str],
        episodic_notes: list[str],
        tab_context: TabPromptContext | None = None,
    ) -> GeneratedScenarioPayload:
        """Record scenario inputs (including target_i_plus_1 items) and return offline scenario."""
        self.last_scenario_request = {
            "session_mode": session_mode,
            "session_track": session_track,
            "modality": modality,
            "topic_title": topic_title,
            "topic_description": topic_description,
            "cefr_band": cefr_band,
            "consolidated_items": list(consolidated_items),
            "target_items": list(target_items),
            "episodic_notes": list(episodic_notes),
            "tab_context": tab_context,
        }
        return await self._scenario_delegate.generate_production_scenario(
            session_mode=session_mode,
            session_track=session_track,
            modality=modality,
            topic_title=topic_title,
            topic_description=topic_description,
            cefr_band=cefr_band,
            consolidated_items=consolidated_items,
            target_items=target_items,
            episodic_notes=episodic_notes,
            tab_context=tab_context,
        )

    async def analyze_production(
        self,
        *,
        modality: str,
        session_mode: str,
        session_track: str,
        topic_title: str,
        cefr_band: str,
        watchlist_errors: list[str],
        text_input: str | None = None,
        audio_bytes: bytes | None = None,
        audio_mime_type: str | None = None,
        tab_context: TabPromptContext | None = None,
        personal_goal: str | None = None,
    ) -> GeminiProductionAnalysis:
        """Return configurable GeminiProductionAnalysis (defaults to a leaking Stage 1 hint)."""
        self.production_analysis_calls.append(
            {
                "modality": modality,
                "session_mode": session_mode,
                "session_track": session_track,
                "topic_title": topic_title,
                "cefr_band": cefr_band,
                "watchlist_errors": list(watchlist_errors),
                "text_input": text_input,
                "audio_bytes_len": len(audio_bytes) if audio_bytes is not None else 0,
                "audio_mime_type": audio_mime_type,
                "tab_context": tab_context,
                "personal_goal": personal_goal,
            }
        )
        if self._production_analysis_queue:
            return self._production_analysis_queue.popleft()
        if self._default_production_analysis is not None:
            return self._default_production_analysis

        transcript = (
            text_input.strip()
            if text_input and text_input.strip()
            else (
                "Yesterday I go to the architecture review so our team could "
                "weigh the trade-offs before rolling out the migration."
            )
        )
        return GeminiProductionAnalysis(
            transcript=transcript,
            asr_confidence=0.95,
            hesitation_ratio=0.06,
            speech_rate_wpm=132.0 if modality == "speaking" else None,
            fluency_summary="Steady delivery with clear structure and one past-tense slip.",
            interlocutor_followup=(
                f"Thanks for sharing that perspective on {topic_title}. "
                "Which constraint mattered most when you evaluated alternatives?"
            ),
            detected_errors=[
                GeminiDetectedErrorItem(
                    original_span="Yesterday I go to the architecture review",
                    target_correction="Yesterday I went to the architecture review",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt=(
                        "Try saying 'Yesterday I went to the architecture review' "
                        "instead of 'Yesterday I go to the architecture review'."
                    ),
                    contrastive_explanation=(
                        "Use simple past for a finished event anchored by a past time marker."
                    ),
                    normalized_pattern="yesterday i go",
                    abstract_rule="simple past for completed past event",
                    severity="global",
                )
            ],
            detected_chunks=[
                GeminiDetectedChunkItem(
                    canonical_text="weigh the trade-offs",
                    syntactic_frame="weigh + the trade-offs + between X and Y",
                    user_anchor_sentence=(
                        "Our team had to weigh the trade-offs before rolling out the migration."
                    ),
                    cefr_band=cefr_band,
                )
            ],
        )

    async def synthesize_tts(
        self,
        *,
        text: str,
        style: str,
        voice: str = "Kore",
    ) -> bytes:
        """Record TTS call metadata and return valid offline RIFF/WAVE bytes."""
        self.tts_calls.append({"text": text, "style": style, "voice": voice})
        return self._tts_audio_bytes

    async def curate_music_excerpts(
        self,
        *,
        title: str,
        artist: str,
        cefr_band: str,
        timed_lines: list[LrcLineDTO],
        tab_context: TabPromptContext | None = None,
    ) -> MusicCurationOutput:
        """Delegate music excerpt curation to StubGeminiClient cleanly."""
        return await self._scenario_delegate.curate_music_excerpts(
            title=title,
            artist=artist,
            cefr_band=cefr_band,
            timed_lines=timed_lines,
            tab_context=tab_context,
        )


@pytest.fixture
def frozen_clock() -> FrozenClock:
    """Return a deterministic clock pinned at 2026-12-02T12:00:00Z."""
    return FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))


@pytest.fixture
def embedding_stub() -> DeterministicEmbeddingStub:
    """Return an offline 768d deterministic embedding stub."""
    return DeterministicEmbeddingStub()


@pytest.fixture
def gemini_stub() -> LeakingGeminiStub:
    """Return an offline controllable Gemini stub simulating Stage 1 hint leaks."""
    return LeakingGeminiStub()


@pytest.fixture
def rag_repo() -> InMemoryMemoryRAGRepository:
    """Return an isolated InMemoryMemoryRAGRepository with MongoDB pipeline parity."""
    return InMemoryMemoryRAGRepository()


@pytest.fixture
def fsrs_adapter() -> PyFSRSSchedulerAdapter:
    """Return a real py-fsrs Scheduler adapter configured with desired_retention=0.90."""
    return PyFSRSSchedulerAdapter(desired_retention=0.90)


@pytest.fixture
def test_settings() -> Settings:
    """Return offline Settings pinned to a deterministic local user and timezone."""
    return Settings(
        mongodb_uri="mongodb://offline-test:27017",
        mongodb_db_name="english_cognitive_test",
        gemini_api_key="",
        default_user_id=DEFAULT_TEST_USER_ID,
        default_cefr_band="B2",
        default_timezone="America/Sao_Paulo",
    )


@pytest.fixture
async def api_client(
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    embedding_stub: DeterministicEmbeddingStub,
    gemini_stub: LeakingGeminiStub,
    fsrs_adapter: PyFSRSSchedulerAdapter,
    test_settings: Settings,
) -> AsyncIterator[AsyncClient]:
    """Return an offline httpx.AsyncClient wired to FastAPI via app.dependency_overrides."""
    now_utc = frozen_clock.now_utc()
    test_user = UserDocument(
        user_id=DEFAULT_TEST_USER_ID,
        username="testuser",
        username_normalized="testuser",
        display_name="Test User",
        password_hash="test",
        onboarding_completed=True,
        cefr_band="B2",
        timezone="America/Sao_Paulo",
        created_at=now_utc,
        updated_at=now_utc,
    )
    app.dependency_overrides[get_rag_repo] = lambda: rag_repo
    app.dependency_overrides[get_clock] = lambda: frozen_clock
    app.dependency_overrides[get_embeddings] = lambda: embedding_stub
    app.dependency_overrides[get_gemini_client] = lambda: gemini_stub
    app.dependency_overrides[get_fsrs_adapter] = lambda: fsrs_adapter
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_current_user] = lambda: test_user
    app.dependency_overrides[require_onboarded_user] = lambda: test_user

    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client
    finally:
        app.dependency_overrides.clear()
