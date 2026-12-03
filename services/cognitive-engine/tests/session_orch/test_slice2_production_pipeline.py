"""Offline FastAPI contract tests for Slice 2: Warmup FSRS, Production Turn, and TTS."""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID

from httpx import AsyncClient

from core.config import Settings
from core.gemini_client import (
    AttemptVerificationResult,
    GeminiDetectedChunkItem,
    GeminiDetectedErrorItem,
    GeminiProductionAnalysis,
)
from features.feedback_loop.hint_guard import leaks_target
from features.feedback_loop.schemas import AllowedHintType, ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from tests.conftest import FrozenClock, LeakingGeminiStub, make_unit_basis_vector


async def test_warmup_submit_clean_caps_at_good_and_updates_fsrs(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """Clean Block 1 CR warmup caps rating at Good (3, never Easy=4), awards 10 XP, updates FSRS."""
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()

    due_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="Yesterday I go to the standup",
        original_span="Yesterday I go to the standup",
        target_correction="Yesterday I went to the standup",
        abstract_rule="simple past for finished event with yesterday",
        contrastive_explanation="Use past simple 'went' for a completed past event.",
        error_category=ErrorCategory.VERB_TENSE,
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=2),
            stability=3.0,
            difficulty=6.0,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=5),
            target_reached=False,
        ),
        embedding_text="[verb_tense] gap: Yesterday I go | anchor: Yesterday I went",
        embedding=make_unit_basis_vector(30),
        created_at=now_utc - timedelta(days=6),
        updated_at=now_utc - timedelta(days=5),
    )
    await rag_repo.upsert_learning_unit(due_unit)

    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
        },
    )
    assert session_resp.status_code == 201
    session_body = session_resp.json()
    session_id = session_body["session_id"]
    warmup_ids = [item["unit_id"] for item in session_body["warmup_items"]]
    assert str(due_unit.unit_id) in warmup_ids

    submit_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/warmup/{due_unit.unit_id}/submit",
        json={
            "submission_text": "Yesterday I went to the standup and shared our milestones.",
            "modality": "writing",
            "response_latency_ms": 800,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 0,
            "hint_used": False,
        },
    )
    assert submit_resp.status_code == 200
    body = submit_resp.json()

    assert body["is_correct"] is True
    assert body["fsrs_rating_applied"] == 3
    assert body["fsrs_rating_applied"] != 4
    assert body["xp_awarded"] == 10
    assert body["feedback_turn"] is None
    assert body["is_canonical_daily_review"] is True
    assert body["new_stability_days"] is not None
    assert body["new_stability_days"] > 3.0
    assert body["warmup_completed_count"] == 1
    assert body["block_completed"] is True
    assert body["next_block"] == "production"

    updated_unit = await rag_repo.get_learning_unit(user_id, due_unit.unit_id)
    assert updated_unit is not None
    assert updated_unit.fsrs.reps == 2
    assert updated_unit.fsrs.stability > 3.0
    assert updated_unit.consecutive_clean_reviews == 1


async def test_warmup_submit_error_returns_stage1_prompt_without_target_correction(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """Failed warmup returns Stage 1 prompt with zero target_correction or hint leak."""
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()

    due_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="interview_prep",
        canonical_text="Yesterday I go to the office",
        original_span="Yesterday I go to the office",
        target_correction="Yesterday I went to the office",
        abstract_rule="simple past for completed past event",
        contrastive_explanation="Use past simple 'went' for a completed past event.",
        error_category=ErrorCategory.VERB_TENSE,
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=1),
            stability=2.0,
            difficulty=6.5,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=4),
            target_reached=False,
        ),
        embedding_text="[verb_tense] gap: Yesterday I go to the office | anchor: went",
        embedding=make_unit_basis_vector(31),
        created_at=now_utc - timedelta(days=5),
        updated_at=now_utc - timedelta(days=4),
    )
    await rag_repo.upsert_learning_unit(due_unit)

    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "hr_interview",
            "modality": "writing",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    gemini_stub.enqueue_verification(
        AttemptVerificationResult(
            target_structure_fixed=False,
            meaning_coherent=True,
            feedback_note="Verb tense was not repaired.",
        )
    )

    submit_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/warmup/{due_unit.unit_id}/submit",
        json={
            "submission_text": "Yesterday I going to the office for the demo.",
            "modality": "writing",
            "response_latency_ms": 2200,
            "hesitation_ratio": 0.12,
            "edit_backtrack_count": 1,
            "hint_used": False,
        },
    )
    assert submit_resp.status_code == 200
    body = submit_resp.json()

    assert body["is_correct"] is False
    assert body["fsrs_rating_applied"] is None
    assert body["xp_awarded"] == 0

    feedback_turn = body["feedback_turn"]
    assert feedback_turn is not None
    assert feedback_turn["stage"] == "stage_1_prompt"
    assert feedback_turn["feedback_state"] == "prompted_attempt_1"
    assert feedback_turn["attempt_count"] == 1
    assert "target_correction" not in feedback_turn
    assert "contrastive_explanation" not in feedback_turn
    assert "went" not in feedback_turn["hint_prompt"].lower()
    assert not leaks_target(
        feedback_turn["hint_prompt"],
        due_unit.original_span,
        due_unit.target_correction,
    )
    assert len(gemini_stub.hint_calls) == 1


async def test_production_turn_text_filters_noise_caps_at_3_and_segregates_transcript(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """Writing turn discards noise, enforces 3-error cap + leak guard, and segregates raw text."""
    user_id = test_settings.default_user_id

    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 20,
            "session_mode": "daily_learning",
            "session_track": "free_topic",
            "modality": "writing",
            "custom_topic": "Distributed database migration post-mortem",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    raw_writing_text = (
        "Yesterday I go to teh release review because I am responsible of the migration, "
        "and we decided to make a meeting before launch. If I would know the latency spike "
        "earlier, teams who'd planned ahead could weigh the trade-offs more effectively."
    )

    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript=raw_writing_text,
            asr_confidence=1.0,
            hesitation_ratio=0.0,
            speech_rate_wpm=None,
            fluency_summary="Structured explanation with three targeted grammar gaps.",
            interlocutor_followup=(
                "Which metric alerted your team first when latency started climbing?"
            ),
            detected_errors=[
                # Noise 1: mechanical QWERTY typo
                GeminiDetectedErrorItem(
                    original_span="teh",
                    target_correction="the",
                    error_category=ErrorCategory.ARTICLE_DETERMINER,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Check the spelling of the determiner.",
                    contrastive_explanation="Typo for 'the'.",
                    severity="morphosyntactic",
                ),
                # Noise 2: online self-correction
                GeminiDetectedErrorItem(
                    original_span="we roll— we rolled out gradually",
                    target_correction="we rolled out gradually",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Check past tense.",
                    contrastive_explanation="Learner already self-corrected online.",
                    online_self_corrected=True,
                    severity="global",
                ),
                # Noise 3: low ASR confidence (< 0.70)
                GeminiDetectedErrorItem(
                    original_span="cluster scale rapidly",
                    target_correction="cluster scaled rapidly",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Check past tense.",
                    contrastive_explanation="Low confidence transcription.",
                    asr_confidence=0.55,
                    severity="global",
                ),
                # Noise 4: purely stylistic rewrite
                GeminiDetectedErrorItem(
                    original_span="more effectively",
                    target_correction="far more effectively",
                    error_category=ErrorCategory.LEXICAL_COLLOCATION,
                    hint_type=AllowedHintType.ELICITATION,
                    hint_prompt="Try a stronger intensifier.",
                    contrastive_explanation="Optional stylistic preference.",
                    severity="stylistic",
                ),
                # Real Error 1 (global, intentionally leaking target_correction in hint_prompt)
                GeminiDetectedErrorItem(
                    original_span="Yesterday I go to teh release review",
                    target_correction="Yesterday I went to the release review",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Try saying 'Yesterday I went to the release review' instead.",
                    contrastive_explanation=(
                        "Use past simple 'went' with an explicit finished time marker."
                    ),
                    normalized_pattern="yesterday i go",
                    abstract_rule="simple past with yesterday",
                    severity="global",
                ),
                # Real Error 2 (global)
                GeminiDetectedErrorItem(
                    original_span="responsible of the migration",
                    target_correction="responsible for the migration",
                    error_category=ErrorCategory.PREPOSITION,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Say 'responsible for the migration' next time.",
                    contrastive_explanation="Pair 'responsible' with 'for' in natural English.",
                    normalized_pattern="responsible of",
                    abstract_rule="responsible + for collocation",
                    severity="global",
                ),
                # Real Error 3 (global -> 3rd kept slot)
                GeminiDetectedErrorItem(
                    original_span="If I would know the latency spike",
                    target_correction="If I knew the latency spike",
                    error_category=ErrorCategory.CONDITIONAL_MODALITY,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Use 'If I knew' in the conditional clause.",
                    contrastive_explanation=(
                        "Use past simple in a hypothetical if-clause without 'would'."
                    ),
                    normalized_pattern="if i would know",
                    abstract_rule="second conditional past simple in if-clause",
                    severity="global",
                ),
                # Real Error 4 (morphosyntactic -> exceeds 3/session cap)
                GeminiDetectedErrorItem(
                    original_span="make a meeting",
                    target_correction="schedule a meeting",
                    error_category=ErrorCategory.LEXICAL_COLLOCATION,
                    hint_type=AllowedHintType.ELICITATION,
                    hint_prompt="Which verb pairs naturally with 'meeting'?",
                    contrastive_explanation="Use 'schedule' or 'hold' with 'meeting'.",
                    normalized_pattern="make a meeting",
                    abstract_rule="schedule/hold a meeting",
                    severity="morphosyntactic",
                ),
            ],
            detected_chunks=[
                GeminiDetectedChunkItem(
                    canonical_text="weigh the trade-offs",
                    syntactic_frame="weigh + the trade-offs + between X and Y",
                    user_anchor_sentence=(
                        "Teams who'd planned ahead could weigh the trade-offs more effectively."
                    ),
                    cefr_band="C1",
                )
            ],
        )
    )

    resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        json={
            "submission_text": raw_writing_text,
            "response_latency_ms": 1450,
            "edit_backtrack_count": 2,
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["modality"] == "writing"
    assert len(body["pending_error_nodes"]) == 3

    for node in body["pending_error_nodes"]:
        assert node["stage"] == "stage_1_prompt"
        assert node["attempt_count"] == 1
        assert "target_correction" not in node
        assert "contrastive_explanation" not in node

        persisted = await rag_repo.get_learning_unit(user_id, UUID(node["error_node_id"]))
        assert persisted is not None
        assert not leaks_target(
            node["hint_prompt"],
            persisted.original_span,
            persisted.target_correction,
        )
        assert persisted.target_correction.lower() not in node["hint_prompt"].lower()

    verb_node = next(n for n in body["pending_error_nodes"] if n["error_category"] == "verb_tense")
    assert "went" not in verb_node["hint_prompt"].lower()

    noticing = body["noticing_annotations"]
    assert noticing["allow_direct_translation"] is False
    assert noticing["max_highlighted_token_pct"] == 15

    # Raw transcript is strictly segregated outside learning_units
    assert len(rag_repo.raw_transcripts) == 1
    assert rag_repo.raw_transcripts[0]["raw_transcript"] == raw_writing_text

    all_units = await rag_repo.list_learning_units(user_id)
    error_units = [u for u in all_units if u.unit_type == UnitType.ERROR_NODE]
    assert len(error_units) == 3
    assert all(u.unit_type in {UnitType.ERROR_NODE, UnitType.ACTIVE_CHUNK} for u in all_units)
    assert all(raw_writing_text not in u.canonical_text for u in all_units)
    assert all(raw_writing_text not in u.embedding_text for u in all_units)


async def test_production_turn_multipart_audio_pipeline(
    api_client: AsyncClient,
    gemini_stub: LeakingGeminiStub,
) -> None:
    """Multipart audio turn runs speaking pipeline and rejects empty audio bytes with HTTP 422."""
    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "speaking",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    synthetic_webm = b"\x1a\x45\xdf\xa3" + b"\x01\x02\x03\x04" * 32
    resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        files={"audio": ("speaking-turn.webm", synthetic_webm, "audio/webm")},
        data={
            "audio_duration_sec": "45.0",
            "response_latency_ms": "1100",
        },
    )
    assert resp.status_code == 200
    body = resp.json()

    assert body["modality"] == "speaking"
    assert body["fluency_metrics"]["response_latency_ms"] == 1100
    assert isinstance(body["interlocutor_followup"], str)
    assert len(body["interlocutor_followup"].strip()) > 0
    assert body["noticing_annotations"]["allow_direct_translation"] is False
    assert len(gemini_stub.production_analysis_calls) == 1
    assert gemini_stub.production_analysis_calls[0]["modality"] == "speaking"
    assert gemini_stub.production_analysis_calls[0]["audio_bytes_len"] == len(synthetic_webm)

    for node in body["pending_error_nodes"]:
        assert "target_correction" not in node
        assert "contrastive_explanation" not in node
        assert "went" not in node["hint_prompt"].lower()

    # Empty audio payload must be rejected with HTTP 422
    empty_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        files={"audio": ("empty.webm", b"", "audio/webm")},
        data={
            "audio_duration_sec": "45.0",
            "response_latency_ms": "1100",
        },
    )
    assert empty_resp.status_code == 422


async def test_tts_endpoint_returns_valid_wav_and_validates_length(
    api_client: AsyncClient,
    gemini_stub: LeakingGeminiStub,
) -> None:
    """POST /api/v1/sessions/{id}/tts returns valid RIFF/WAVE audio and rejects bad lengths."""
    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "speaking",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/tts",
        json={
            "text": "Walk me through the architecture trade-offs you evaluated.",
            "persona": "tech_interviewer",
        },
    )
    assert resp.status_code == 200
    assert "audio/wav" in resp.headers.get("content-type", "").lower()
    assert resp.content[:4] == b"RIFF"
    assert resp.content[8:12] == b"WAVE"
    assert len(gemini_stub.tts_calls) == 1

    # Empty, whitespace-only, or > 600 chars must return HTTP 422
    empty_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/tts",
        json={"text": "", "persona": "daily_partner"},
    )
    assert empty_resp.status_code == 422

    blank_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/tts",
        json={"text": "   \t\n  ", "persona": "daily_partner"},
    )
    assert blank_resp.status_code == 422

    too_long_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/tts",
        json={"text": "a" * 601, "persona": "hr_recruiter"},
    )
    assert too_long_resp.status_code == 422
