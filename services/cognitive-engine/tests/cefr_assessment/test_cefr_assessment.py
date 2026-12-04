"""Unit and HTTP contract tests for CEFR initial placement assessment."""

from __future__ import annotations

import importlib
import json
import sys
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel, ValidationError

from core.clock import FixedClock
from core.dependencies import get_clock, get_embeddings, get_gemini_client, get_rag_repo
from core.embeddings import DeterministicHashEmbeddingProvider
from core.exceptions import CognitiveEngineError, ResourceNotFoundError
from core.gemini_client import GeminiInteractionsClient, StubGeminiClient
from features.cefr_assessment.prompts import CEFR_ASSESSMENT_SYSTEM_PROMPT
from features.cefr_assessment.schemas import (
    CefrAssessmentRequest,
    CefrCriteriaBreakdown,
    CefrCriterionScore,
    CefrDetectedErrorItem,
    CefrEvaluationOutput,
    CefrOnboardingResponse,
)
from features.cefr_assessment.service import CefrAssessmentService
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import MemoryStage
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import UnitType

_REPO_ROOT = Path(__file__).resolve().parents[4]


def _resolve_json_schema_ref(
    schema: dict[str, object],
    root_schema: dict[str, object],
) -> dict[str, object]:
    ref = schema.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        def_name = ref.removeprefix("#/$defs/")
        defs = root_schema.get("$defs")
        assert isinstance(defs, dict)
        resolved = defs[def_name]
        assert isinstance(resolved, dict)
        return resolved
    return schema


class _LocalInMemoryCefrRepo(InMemoryMemoryRAGRepository):
    """Standalone test repository implementing CefrAssessmentRepositoryPort."""

    def __init__(self) -> None:
        super().__init__()
        self._cefr_assessments: dict[UUID, list[dict[str, object]]] = {}

    async def save_cefr_assessment(self, assessment_doc: dict[str, object]) -> None:
        uid = UUID(str(assessment_doc["user_id"]))
        self._cefr_assessments.setdefault(uid, []).append(dict(assessment_doc))

    async def get_latest_cefr_assessment(self, user_id: UUID) -> dict[str, object] | None:
        records = self._cefr_assessments.get(user_id, [])
        if not records:
            return None
        latest = max(records, key=lambda rec: str(rec.get("assessed_at", "")))
        return dict(latest)


class _ScriptedCefrGeminiStub:
    """Controllable CefrGeminiPort stub returning caller-supplied CefrEvaluationOutput."""

    def __init__(self, output: CefrEvaluationOutput) -> None:
        self._output: CefrEvaluationOutput = output
        self.calls: list[dict[str, str]] = []

    async def evaluate_cefr_placement(
        self,
        *,
        input_modality: Literal["text", "audio_transcript"],
        task_prompt: str,
        user_response: str,
    ) -> CefrEvaluationOutput:
        self.calls.append(
            {
                "input_modality": input_modality,
                "task_prompt": task_prompt,
                "user_response": user_response,
            }
        )
        return self._output


def _make_sample_breakdown(
    level: Literal["A1", "A2", "B1", "B2", "C1", "C2"],
    score: int,
) -> CefrCriteriaBreakdown:
    criterion = CefrCriterionScore(level=level, score=score, evidence="Sample evidence.")
    return CefrCriteriaBreakdown(
        lexical_range=criterion,
        grammatical_accuracy=criterion,
        syntactic_complexity=criterion,
        coherence_and_cohesion=criterion,
    )


def test_prompt_matches_docs_prompt_md_byte_for_byte() -> None:
    prompt_path = _REPO_ROOT / "docs" / "levelCEFR" / "prompt.md"
    assert prompt_path.exists(), f"Missing canonical prompt file at {prompt_path}"
    expected_bytes = prompt_path.read_bytes()
    actual_bytes = CEFR_ASSESSMENT_SYSTEM_PROMPT.encode("utf-8")
    assert actual_bytes == expected_bytes


def test_json_schema_matches_docs_json_schema_md() -> None:
    schema_path = _REPO_ROOT / "docs" / "levelCEFR" / "JSONSchema.md"
    canonical = json.loads(schema_path.read_text(encoding="utf-8"))
    generated = CefrEvaluationOutput.model_json_schema()

    assert generated["additionalProperties"] is False
    assert set(generated["required"]) == set(canonical["required"])
    assert len(generated["required"]) == 8

    # Validate cefr_level enum
    cefr_enum = generated["properties"]["cefr_level"]["enum"]
    assert cefr_enum == canonical["properties"]["cefr_level"]["enum"]

    # Validate criteria_breakdown required keys and nested CefrCriterionScore schema
    cb_schema = _resolve_json_schema_ref(generated["properties"]["criteria_breakdown"], generated)
    cb_canonical = canonical["properties"]["criteria_breakdown"]
    assert cb_schema["additionalProperties"] is False
    assert set(cb_schema["required"]) == set(cb_canonical["required"])

    for dim_name in cb_canonical["required"]:
        dim_schema = _resolve_json_schema_ref(cb_schema["properties"][dim_name], generated)
        dim_canonical = cb_canonical["properties"][dim_name]
        assert dim_schema["additionalProperties"] is False
        assert set(dim_schema["required"]) == set(dim_canonical["required"])
        assert (
            dim_schema["properties"]["level"]["enum"]
            == dim_canonical["properties"]["level"]["enum"]
        )

    # Validate detected_errors item schema and category enum
    err_item_schema = _resolve_json_schema_ref(
        generated["properties"]["detected_errors"]["items"], generated
    )
    err_item_canonical = canonical["properties"]["detected_errors"]["items"]
    assert err_item_schema["additionalProperties"] is False
    assert set(err_item_schema["required"]) == set(err_item_canonical["required"])
    assert (
        err_item_schema["properties"]["category"]["enum"]
        == err_item_canonical["properties"]["category"]["enum"]
    )

    # Validate strict request validators (blank rejection and extra='forbid')
    with pytest.raises(ValidationError):
        CefrAssessmentRequest(
            input_modality="text",
            task_prompt="Describe your career goals in English.",
            user_response="              ",
        )
    with pytest.raises(ValidationError):
        CefrAssessmentRequest.model_validate(
            {
                "input_modality": "text",
                "task_prompt": "Describe your career goals in English.",
                "user_response": "I work as a software engineer and love learning.",
                "unexpected": True,
            }
        )


async def test_gemini_client_temperature_for_35_vs_omitted_for_4x_and_38() -> None:
    sample_output = CefrEvaluationOutput(
        cefr_level="B2",
        numeric_score=71,
        confidence_score=0.82,
        word_count=55,
        criteria_breakdown=_make_sample_breakdown("B2", 71),
        gating_caps_triggered=[],
        detected_errors=[],
        next_focus_pt="Continue praticando colocações formais e condicionais mistas.",
    )
    sample_json = sample_output.model_dump_json()

    class _FakeInteractions:
        def __init__(self) -> None:
            self.calls: list[dict[str, object]] = []

        def create(self, **kwargs: object) -> object:
            self.calls.append(kwargs)
            return types.SimpleNamespace(output_text=sample_json)

    class _FakeGenAIClient:
        def __init__(self) -> None:
            self.interactions = _FakeInteractions()

    # 1. gemini-3.5-flash-lite includes temperature=0.15 and thinking_level='minimal'
    fake_35 = _FakeGenAIClient()
    client_35 = GeminiInteractionsClient(
        api_key="test-key",
        model="gemini-3.5-flash-lite",
        thinking_level="minimal",
    )
    client_35._client = fake_35
    result_35 = await client_35.evaluate_cefr_placement(
        input_modality="text",
        task_prompt="Describe a recent engineering challenge.",
        user_response=(
            "Although our deployment pipeline faced intermittent timeouts, we refactored "
            "the worker queue so that retries remained idempotent across every region."
        ),
    )
    assert result_35.cefr_level == "B2"
    assert len(fake_35.interactions.calls) == 1
    call_35 = fake_35.interactions.calls[0]
    assert call_35["system_instruction"] == CEFR_ASSESSMENT_SYSTEM_PROMPT
    assert "input_modality: text" in str(call_35["input"])
    assert "task_prompt:" in str(call_35["input"])
    assert "user_response:" in str(call_35["input"])
    assert call_35["response_format"] == {
        "type": "text",
        "mime_type": "application/json",
        "schema": CefrEvaluationOutput.model_json_schema(),
    }
    assert call_35["generation_config"] == {
        "thinking_level": "minimal",
        "temperature": 0.15,
    }

    # 2. gemini-4-hydrogen omits temperature and clamps minimal -> low
    for modern_model in (
        "gemini-4-hydrogen",
        "gemini-3.6-flash",
        "gemini-3.7-pro",
        "gemini-3.8-flash",
    ):
        fake_modern = _FakeGenAIClient()
        client_modern = GeminiInteractionsClient(
            api_key="test-key",
            model=modern_model,
            thinking_level="minimal",
        )
        client_modern._client = fake_modern
        await client_modern.evaluate_cefr_placement(
            input_modality="audio_transcript",
            task_prompt="Tell me about a project you led.",
            user_response="i led a migration project and worked closely with backend engineers.",
        )
        gen_cfg = fake_modern.interactions.calls[0]["generation_config"]
        assert isinstance(gen_cfg, dict)
        assert "temperature" not in gen_cfg
        if modern_model.startswith(("gemini-4", "gemini-3.8")):
            assert gen_cfg["thinking_level"] == "low"


async def test_stub_gemini_client_cefr_placement_rules_and_modalities() -> None:
    stub = StubGeminiClient()

    # Short sample (< 20 words): capped at B1 max, confidence <= 0.40
    short_res = await stub.evaluate_cefr_placement(
        input_modality="text",
        task_prompt="Describe your job in English.",
        user_response="Although architecture requires nuance, scalable stakeholders align.",
    )
    assert short_res.word_count < 20
    assert short_res.cefr_level in {"A1", "A2", "B1"}
    assert short_res.numeric_score <= 59
    assert short_res.confidence_score <= 0.40
    assert short_res.gating_caps_triggered

    # Medium sample (20..49 words) with L1-PT errors
    med_res = await stub.evaluate_cefr_placement(
        input_modality="text",
        task_prompt="Describe your work routine and recent tasks.",
        user_response=(
            "Yesterday I go to the office early because I am engineer and I am responsible of "
            "the release. Always I check the logs before we make a meeting and I pretend to "
            "recieve the report by noon when she have time."
        ),
    )
    assert 20 <= med_res.word_count <= 49
    assert 0.45 <= med_res.confidence_score <= 0.70
    categories = {err.category for err in med_res.detected_errors}
    assert "verb_tense" in categories
    assert "preposition" in categories
    assert "collocation_vocabulary" in categories
    assert "subject_verb_agreement" in categories
    assert "article_determiner" in categories
    assert "false_friend_l1" in categories
    assert "word_order" in categories
    assert "mechanics_spelling" in categories

    # Audio transcript ignores spelling/capitalization artifacts
    audio_res = await stub.evaluate_cefr_placement(
        input_modality="audio_transcript",
        task_prompt="Describe your daily workflow.",
        user_response=(
            "yesterday i worked on the deployment pipeline and i recieved alerts from the "
            "monitoring system although everything recovered quickly after we restarted the "
            "worker nodes and coordinated with the database team during the incident"
        ),
    )
    assert all(err.category != "mechanics_spelling" for err in audio_res.detected_errors)

    # Long rich sample (>= 50 words)
    long_res = await stub.evaluate_cefr_placement(
        input_modality="text",
        task_prompt="Explain how your team manages technical trade-offs.",
        user_response=(
            "Although tight deadlines often tempt engineering teams to cut corners, we weigh "
            "the trade-offs carefully from a scalability standpoint before changing core services. "
            "Whereas simple prototypes work well early on, distributed workloads require clear "
            "observability so that stakeholders can narrow down the root cause quickly whenever "
            "unexpected latency spikes occur in production."
        ),
    )
    assert long_res.word_count >= 50
    assert 0.75 <= long_res.confidence_score <= 0.95
    assert long_res.cefr_level in {"B2", "C1", "C2"}


async def test_service_post_calibration_anti_inflation() -> None:
    repo = _LocalInMemoryCefrRepo()
    clock = FixedClock(datetime(2026, 12, 3, 14, 0, 0, tzinfo=UTC))
    embedder = DeterministicHashEmbeddingProvider()
    user_id = uuid4()

    # Adversarial LLM claiming C2 with 0.92 confidence on an 11-word response
    overclaiming = CefrEvaluationOutput(
        cefr_level="C2",
        numeric_score=96,
        confidence_score=0.92,
        word_count=99,
        criteria_breakdown=_make_sample_breakdown("C2", 96),
        gating_caps_triggered=[],
        detected_errors=[],
        next_focus_pt="Produza respostas mais extensas para demonstrar repertório completo.",
    )
    service = CefrAssessmentService(
        repository=repo,
        embedding_provider=embedder,
        gemini_client=_ScriptedCefrGeminiStub(overclaiming),
        clock=clock,
    )

    resp_short = await service.assess_and_persist(
        user_id=user_id,
        request=CefrAssessmentRequest(
            input_modality="text",
            task_prompt="Describe your professional background and goals.",
            user_response=(
                "I build scalable distributed systems and lead engineering teams effectively."
            ),
        ),
    )
    assert resp_short.assessment.word_count == 10
    assert resp_short.assessment.cefr_level == "B1"
    assert resp_short.assessment.numeric_score <= 59
    assert resp_short.assessment.confidence_score <= 0.40
    assert resp_short.assessment.gating_caps_triggered

    # Medium length (20..49 words): clamps confidence into [0.45, 0.70]
    service_med = CefrAssessmentService(
        repository=repo,
        embedding_provider=embedder,
        gemini_client=_ScriptedCefrGeminiStub(
            overclaiming.model_copy(
                update={"cefr_level": "B2", "numeric_score": 68, "confidence_score": 0.95}
            )
        ),
        clock=clock,
    )
    med_words = " ".join(["word"] * 25)
    resp_med = await service_med.assess_and_persist(
        user_id=user_id,
        request=CefrAssessmentRequest(
            input_modality="text",
            task_prompt="Describe a recent project at work.",
            user_response=med_words,
        ),
    )
    assert resp_med.assessment.word_count == 25
    assert resp_med.assessment.confidence_score == 0.70

    # Long length (>= 50 words): clamps confidence into [0.75, 0.95]
    service_long = CefrAssessmentService(
        repository=repo,
        embedding_provider=embedder,
        gemini_client=_ScriptedCefrGeminiStub(
            overclaiming.model_copy(
                update={"cefr_level": "B2", "numeric_score": 72, "confidence_score": 0.42}
            )
        ),
        clock=clock,
    )
    long_words = " ".join(["word"] * 55)
    resp_long = await service_long.assess_and_persist(
        user_id=user_id,
        request=CefrAssessmentRequest(
            input_modality="audio_transcript",
            task_prompt="Describe a recent project at work.",
            user_response=long_words,
        ),
    )
    assert resp_long.assessment.word_count == 55
    assert resp_long.assessment.confidence_score == 0.75


async def test_service_persists_error_nodes_dedups_and_updates_user_profile() -> None:
    repo = _LocalInMemoryCefrRepo()
    now_utc = datetime(2026, 12, 3, 15, 30, 0, tzinfo=UTC)
    clock = FixedClock(now_utc)
    embedder = DeterministicHashEmbeddingProvider()
    user_id = uuid4()

    created_at = now_utc - timedelta(days=2)
    await repo.upsert_user_profile(
        user_id,
        {
            "user_id": str(user_id),
            "username": "nicolas_dev",
            "username_normalized": "nicolas_dev",
            "display_name": "Nicolas",
            "password_hash": "argon2id$hashed",
            "timezone": "America/Sao_Paulo",
            "created_at": created_at,
            "onboarding_completed": False,
        },
    )

    all_8_errors = [
        CefrDetectedErrorItem(
            original_span="Yesterday I go",
            correction="Yesterday I went",
            category="verb_tense",
            explanation_pt="Use simple past para ação concluída no passado.",
        ),
        CefrDetectedErrorItem(
            original_span="She have",
            correction="She has",
            category="subject_verb_agreement",
            explanation_pt="Na 3ª pessoa do singular, use 'has'.",
        ),
        CefrDetectedErrorItem(
            original_span="responsible of",
            correction="responsible for",
            category="preposition",
            explanation_pt="Use 'responsible for' em vez de 'of'.",
        ),
        CefrDetectedErrorItem(
            original_span="I am engineer",
            correction="I am an engineer",
            category="article_determiner",
            explanation_pt="Use o artigo indefinido 'an' antes de profissão.",
        ),
        CefrDetectedErrorItem(
            original_span="Always I check",
            correction="I always check",
            category="word_order",
            explanation_pt="Advérbio de frequência precede o verbo principal.",
        ),
        CefrDetectedErrorItem(
            original_span="pretend to study",
            correction="intend to study",
            category="false_friend_l1",
            explanation_pt="'Pretend' significa fingir; use 'intend to'.",
        ),
        CefrDetectedErrorItem(
            original_span="make a meeting",
            correction="schedule a meeting",
            category="collocation_vocabulary",
            explanation_pt="Em inglês, agenda-se com 'schedule a meeting'.",
        ),
        CefrDetectedErrorItem(
            original_span="enviroment",
            correction="environment",
            category="mechanics_spelling",
            explanation_pt="A grafia correta é 'environment'. " + ("x" * 240),
        ),
        # Should be skipped: empty span or normalized-equal span
        CefrDetectedErrorItem(
            original_span="   ",
            correction="something",
            category="mechanics_spelling",
            explanation_pt="Ignorar vazio.",
        ),
        CefrDetectedErrorItem(
            original_span="hello!",
            correction="Hello",
            category="mechanics_spelling",
            explanation_pt="Ignorar igual após normalização.",
        ),
    ]

    output = CefrEvaluationOutput(
        cefr_level="B1",
        numeric_score=52,
        confidence_score=0.62,
        word_count=32,
        criteria_breakdown=_make_sample_breakdown("B1", 52),
        gating_caps_triggered=["Basic tense errors disqualify from B2."],
        detected_errors=all_8_errors,
        next_focus_pt="Consolidar tempos passados e preposições.",
    )
    service = CefrAssessmentService(
        repository=repo,
        embedding_provider=embedder,
        gemini_client=_ScriptedCefrGeminiStub(output),
        clock=clock,
    )

    resp = await service.assess_and_persist(
        user_id=user_id,
        request=CefrAssessmentRequest(
            input_modality="audio_transcript",
            task_prompt="Describe your day yesterday and your current role.",
            user_response=" ".join(["sample"] * 32),
        ),
    )

    assert resp.onboarding_completed is True
    assert resp.input_modality == "audio_transcript"
    assert resp.persisted_error_nodes_count == 8

    units = await repo.list_learning_units(user_id, unit_type=UnitType.ERROR_NODE)
    assert len(units) == 8
    mapped_categories = {u.original_span: u.error_category for u in units}
    assert mapped_categories["Yesterday I go"] == ErrorCategory.VERB_TENSE
    assert mapped_categories["She have"] == ErrorCategory.SUBJECT_VERB_AGREEMENT
    assert mapped_categories["responsible of"] == ErrorCategory.PREPOSITION
    assert mapped_categories["I am engineer"] == ErrorCategory.ARTICLE_DETERMINER
    assert mapped_categories["Always I check"] == ErrorCategory.SYNTAX_ORDER
    assert mapped_categories["pretend to study"] == ErrorCategory.LEXICAL_COLLOCATION
    assert mapped_categories["make a meeting"] == ErrorCategory.LEXICAL_COLLOCATION
    assert mapped_categories["enviroment"] == ErrorCategory.MORPHOLOGICAL_INFLECTION

    for unit in units:
        assert unit.origin_mode == "cefr_onboarding"
        assert unit.cefr_band == "B1"
        assert unit.noticed is True
        assert unit.feedback_state == FeedbackState.DETECTED
        assert unit.memory_stage == MemoryStage.DECLARATIVE
        assert unit.fsrs.stability == 0.0
        assert unit.fsrs.fsrs_state == 0
        assert unit.fsrs.due_at == now_utc
        assert len(unit.contrastive_explanation) <= 220

    # Verify profile fields preserved and updated
    profile = await repo.get_user_profile(user_id)
    assert profile is not None
    assert profile["username"] == "nicolas_dev"
    assert profile["username_normalized"] == "nicolas_dev"
    assert profile["display_name"] == "Nicolas"
    assert profile["password_hash"] == "argon2id$hashed"
    assert profile["timezone"] == "America/Sao_Paulo"
    assert profile["created_at"] == created_at
    assert profile["cefr_band"] == "B1"
    assert profile["onboarding_completed"] is True
    assert profile["updated_at"] == now_utc
    cefr_prof = profile["cefr_profile"]
    assert isinstance(cefr_prof, dict)
    assert cefr_prof["cefr_level"] == "B1"
    assert cefr_prof["numeric_score"] == 52
    assert cefr_prof["confidence_score"] == 0.62
    assert cefr_prof["next_focus_pt"] == output.next_focus_pt
    assert cefr_prof["gating_caps_triggered"] == ["Basic tense errors disqualify from B2."]
    assert cefr_prof["assessed_at"] == now_utc

    # Verify latest retrieval
    latest = await service.get_latest_assessment(user_id=user_id)
    assert latest.assessment_id == resp.assessment_id
    assert latest.user_id == user_id
    assert latest.input_modality == "audio_transcript"

    # Re-run same errors: dedup (min_cosine=0.92) should increment occurrence_count
    clock.advance(timedelta(minutes=5))
    await service.assess_and_persist(
        user_id=user_id,
        request=CefrAssessmentRequest(
            input_modality="text",
            task_prompt="Describe your day yesterday and your current role.",
            user_response=" ".join(["sample"] * 32),
        ),
    )
    units_after = await repo.list_learning_units(user_id, unit_type=UnitType.ERROR_NODE)
    assert len(units_after) == 8
    assert all(u.occurrence_count == 2 for u in units_after)


async def test_service_get_latest_raises_resource_not_found() -> None:
    repo = _LocalInMemoryCefrRepo()
    service = CefrAssessmentService(
        repository=repo,
        embedding_provider=DeterministicHashEmbeddingProvider(),
        gemini_client=StubGeminiClient(),
        clock=FixedClock(datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)),
    )
    with pytest.raises(ResourceNotFoundError):
        await service.get_latest_assessment(user_id=uuid4())


async def test_http_onboarding_cefr_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = uuid4()
    try:
        importlib.import_module("features.auth.dependencies")
        importlib.import_module("features.auth.schemas")
        auth_exists = True
    except ModuleNotFoundError:
        auth_exists = False

    if not auth_exists:
        # Phase 1 parallel isolation: stub features.auth only for this test scope.
        auth_pkg = types.ModuleType("features.auth")
        auth_schemas = types.ModuleType("features.auth.schemas")
        auth_deps = types.ModuleType("features.auth.dependencies")

        class _StubUserDocument(BaseModel):
            user_id: UUID
            username: str = "learner"
            display_name: str = "Learner"
            cefr_band: str = "B1"
            timezone: str = "America/Sao_Paulo"
            onboarding_completed: bool = False

        async def _stub_get_current_user() -> _StubUserDocument:
            return _StubUserDocument(user_id=user_id)

        auth_schemas.UserDocument = _StubUserDocument  # type: ignore[attr-defined]
        auth_deps.get_current_user = _stub_get_current_user  # type: ignore[attr-defined]

        monkeypatch.setitem(sys.modules, "features.auth", auth_pkg)
        monkeypatch.setitem(sys.modules, "features.auth.schemas", auth_schemas)
        monkeypatch.setitem(sys.modules, "features.auth.dependencies", auth_deps)
        sys.modules.pop("features.cefr_assessment.router", None)

    try:
        from features.auth.dependencies import get_current_user
        from features.auth.schemas import UserDocument

        from features.cefr_assessment.router import router as cefr_router

        repo = _LocalInMemoryCefrRepo()
        now_utc = datetime(2026, 12, 3, 16, 0, 0, tzinfo=UTC)
        clock = FixedClock(now_utc)
        embedder = DeterministicHashEmbeddingProvider()
        stub_gemini = StubGeminiClient()

        await repo.upsert_user_profile(
            user_id,
            {
                "user_id": str(user_id),
                "username": "cefr_tester",
                "username_normalized": "cefr_tester",
                "display_name": "CEFR Tester",
                "password_hash": "hash123",
                "timezone": "America/Sao_Paulo",
                "created_at": now_utc - timedelta(days=1),
                "onboarding_completed": False,
            },
        )

        test_app = FastAPI()

        @test_app.exception_handler(CognitiveEngineError)
        async def _handle_domain_error(
            _request: Request,
            exc: CognitiveEngineError,
        ) -> JSONResponse:
            return JSONResponse(
                status_code=exc.status_code,
                content={
                    "error": {
                        "code": exc.code,
                        "message": exc.message,
                        "details": exc.details,
                    }
                },
            )

        test_app.include_router(cefr_router)

        fake_user = UserDocument.model_construct(
            user_id=user_id,
            username="cefr_tester",
            username_normalized="cefr_tester",
            display_name="CEFR Tester",
            password_hash="hash123",
            cefr_band="B1",
            timezone="America/Sao_Paulo",
            onboarding_completed=False,
            created_at=now_utc - timedelta(days=1),
            updated_at=now_utc - timedelta(days=1),
        )
        test_app.dependency_overrides[get_current_user] = lambda: fake_user
        test_app.dependency_overrides[get_rag_repo] = lambda: repo
        test_app.dependency_overrides[get_embeddings] = lambda: embedder
        test_app.dependency_overrides[get_gemini_client] = lambda: stub_gemini
        test_app.dependency_overrides[get_clock] = lambda: clock

        transport = ASGITransport(app=test_app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. GET /latest before assessment -> 404
            missing = await client.get("/api/v1/onboarding/cefr/latest")
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

            # 2. Validation guardrails (blank input and extra='forbid')
            blank_resp = await client.post(
                "/api/v1/onboarding/cefr",
                json={
                    "input_modality": "text",
                    "task_prompt": "Tell us about your work experience.",
                    "user_response": "               ",
                },
            )
            assert blank_resp.status_code == 422

            extra_resp = await client.post(
                "/api/v1/onboarding/cefr",
                json={
                    "input_modality": "text",
                    "task_prompt": "Tell us about your work experience.",
                    "user_response": "I work on distributed cloud backends.",
                    "unexpected_field": 123,
                },
            )
            assert extra_resp.status_code == 422

            # 3. POST text modality
            post_text = await client.post(
                "/api/v1/onboarding/cefr",
                json={
                    "input_modality": "text",
                    "task_prompt": "Describe a project you worked on recently.",
                    "user_response": (
                        "Yesterday I go to the office because I am responsible of the "
                        "migration plan, and we had to make a meeting before deploying."
                    ),
                },
            )
            assert post_text.status_code == 200
            body_text = CefrOnboardingResponse.model_validate(post_text.json())
            assert body_text.user_id == user_id
            assert body_text.input_modality == "text"
            assert body_text.onboarding_completed is True
            assert body_text.persisted_error_nodes_count >= 3

            # 4. GET /latest returns persisted text assessment
            latest_resp = await client.get("/api/v1/onboarding/cefr/latest")
            assert latest_resp.status_code == 200
            latest_body = CefrOnboardingResponse.model_validate(latest_resp.json())
            assert latest_body.assessment_id == body_text.assessment_id

            # 5. POST audio_transcript modality updates latest
            clock.advance(timedelta(minutes=2))
            post_audio = await client.post(
                "/api/v1/onboarding/cefr",
                json={
                    "input_modality": "audio_transcript",
                    "task_prompt": "Explain how you collaborate across engineering teams.",
                    "user_response": (
                        "although i had a tight deadline last week we aligned stakeholders "
                        "early whereas some teams delayed their review until we clarified "
                        "the requirements and tested every service thoroughly in staging"
                    ),
                },
            )
            assert post_audio.status_code == 200
            body_audio = CefrOnboardingResponse.model_validate(post_audio.json())
            assert body_audio.input_modality == "audio_transcript"
            assert body_audio.assessment.confidence_score >= 0.45

            latest_after_audio = await client.get("/api/v1/onboarding/cefr/latest")
            assert latest_after_audio.status_code == 200
            assert latest_after_audio.json()["assessment_id"] == str(body_audio.assessment_id)
    finally:
        if not auth_exists:
            sys.modules.pop("features.cefr_assessment.router", None)
