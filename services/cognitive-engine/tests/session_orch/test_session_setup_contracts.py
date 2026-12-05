"""Offline FastAPI contract tests for home dashboard, session setup, and unified RAG/FSRS core."""

from __future__ import annotations

from datetime import timedelta

import pytest
from httpx import AsyncClient

from core.config import Settings
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from tests.conftest import (
    FrozenClock,
    LeakingGeminiStub,
    make_unit_basis_vector,
)


async def test_dashboard_home_contract(
    api_client: AsyncClient,
    test_settings: Settings,
) -> None:
    """GET /api/v1/dashboard/home returns deterministic telemetry and setup defaults."""
    response = await api_client.get("/api/v1/dashboard/home")
    assert response.status_code == 200

    body = response.json()
    assert body["user_id"] == str(test_settings.default_user_id)
    assert body["cefr_band"] == "B2"
    assert body["timezone"] == "America/Sao_Paulo"
    assert body["available_durations"] == [5, 10, 15, 20, 30]
    assert body["recommended_duration_minutes"] in {10, 15, 20, 30}
    assert isinstance(body["today_curated_topic_preview"], str)
    assert len(body["today_curated_topic_preview"]) > 0
    assert body["gamification"]["current_streak_days"] >= 0
    assert body["due_warmup_count"] >= 0
    assert 0.0 <= body["procedural_migration_rate"] <= 1.0


@pytest.mark.parametrize(
    ("payload", "expected_warmup_sec", "expected_prod_sec", "expected_fb_sec"),
    [
        (
            {
                "duration_minutes": 15,
                "session_mode": "interview_prep",
                "session_track": "hr_interview",
                "modality": "speaking",
            },
            180,
            540,
            180,
        ),
        (
            {
                "duration_minutes": 20,
                "session_mode": "interview_prep",
                "session_track": "tech_interview",
                "modality": "speaking",
            },
            240,
            720,
            240,
        ),
        (
            {
                "duration_minutes": 10,
                "session_mode": "daily_learning",
                "session_track": "curated_topics",
                "modality": "writing",
            },
            120,
            360,
            120,
        ),
        (
            {
                "duration_minutes": 30,
                "session_mode": "daily_learning",
                "session_track": "free_topic",
                "modality": "writing",
                "custom_topic": "Observability trade-offs in distributed microservices",
            },
            360,
            1080,
            360,
        ),
    ],
)
async def test_create_session_valid_mode_track_combinations(
    api_client: AsyncClient,
    payload: dict[str, object],
    expected_warmup_sec: int,
    expected_prod_sec: int,
    expected_fb_sec: int,
) -> None:
    """POST /api/v1/sessions accepts all valid mode x track pairs and persists session bootstrap."""
    response = await api_client.post("/api/v1/sessions", json=payload)
    assert response.status_code == 201

    body = response.json()
    assert body["session_mode"] == payload["session_mode"]
    assert body["session_track"] == payload["session_track"]
    assert body["modality"] == payload["modality"]
    if payload["session_track"] == "free_topic":
        assert body["custom_topic"] == payload["custom_topic"]
    else:
        assert body["custom_topic"] is None

    alloc = body["time_allocation"]
    assert alloc["warmup_seconds"] == expected_warmup_sec
    assert alloc["production_seconds"] == expected_prod_sec
    assert alloc["feedback_seconds"] == expected_fb_sec
    assert alloc["warmup_item_cap"] in {2, 3, 4, 5}

    # Noticing guardrail: zero direct L1 translation in bootstrapped scenario
    noticing = body["production_scenario"]["noticing_annotations"]
    assert noticing["allow_direct_translation"] is False
    assert noticing["max_highlighted_token_pct"] == 15

    # Round-trip fetch via GET /api/v1/sessions/{session_id}
    session_id = body["session_id"]
    fetched = await api_client.get(f"/api/v1/sessions/{session_id}")
    assert fetched.status_code == 200
    assert fetched.json()["session_id"] == session_id


@pytest.mark.parametrize(
    "invalid_payload",
    [
        # Invalid cross mode x track combinations
        {
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "free_topic",
            "modality": "speaking",
            "custom_topic": "Kubernetes autoscaling",
        },
        {
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "curated_topics",
            "modality": "speaking",
        },
        {
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "hr_interview",
            "modality": "writing",
        },
        {
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "tech_interview",
            "modality": "writing",
        },
        # free_topic missing or shorter than 3 non-whitespace characters
        {
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "free_topic",
            "modality": "speaking",
        },
        {
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "free_topic",
            "modality": "speaking",
            "custom_topic": "   ",
        },
        {
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "free_topic",
            "modality": "speaking",
            "custom_topic": "AI",
        },
    ],
)
async def test_create_session_rejects_invalid_combinations_and_short_free_topic(
    api_client: AsyncClient,
    invalid_payload: dict[str, object],
) -> None:
    """POST /api/v1/sessions returns HTTP 422 on invalid mode x track or invalid free_topic."""
    response = await api_client.post("/api/v1/sessions", json=invalid_payload)
    assert response.status_code == 422


async def test_unified_rag_fsrs_core_shares_daily_learning_error_with_tech_interview(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    gemini_stub: LeakingGeminiStub,
    fsrs_adapter: PyFSRSSchedulerAdapter,
    test_settings: Settings,
) -> None:
    """ADR-001 proof: ErrorNode from daily_learning surfaces in interview_prep/tech_interview."""
    now_utc = frozen_clock.now_utc()
    user_id = test_settings.default_user_id

    daily_error_rule = "present perfect with since for unfinished engineering tenure"
    daily_error_node = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="I work with distributed queues since 2022",
        original_span="I work with distributed queues since 2022",
        target_correction="I have worked with distributed queues since 2022",
        abstract_rule=daily_error_rule,
        contrastive_explanation="Use present perfect with 'since' for ongoing duration.",
        error_category=ErrorCategory.VERB_TENSE,
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=4),
            stability=2.0,
            difficulty=7.0,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=9),
            target_reached=False,
        ),
        embedding_text=(
            f"[verb_tense] gap: I work since 2022 | target: {daily_error_rule} "
            "| anchor: I have worked with distributed queues since 2022"
        ),
        embedding=make_unit_basis_vector(0),
        created_at=now_utc - timedelta(days=10),
        updated_at=now_utc - timedelta(days=9),
    )
    await rag_repo.upsert_learning_unit(daily_error_node)

    # 1. Direct RAG context verification: daily_learning unit appears in target_i_plus_1 pool
    context_bundle = await rag_repo.build_session_context(
        user_id=user_id,
        topic_embedding=make_unit_basis_vector(0),
        now_utc=now_utc,
        fsrs_factor=fsrs_adapter.fsrs_factor,
        fsrs_decay=fsrs_adapter.fsrs_decay,
        cefr_band="B2",
    )
    target_pool_ids = [item.unit.unit_id for item in context_bundle.target_items]
    assert daily_error_node.unit_id in target_pool_ids
    matched_item = next(
        item
        for item in context_bundle.target_items
        if item.unit.unit_id == daily_error_node.unit_id
    )
    assert matched_item.pool_role == "target_i_plus_1"
    assert matched_item.unit.origin_mode == "daily_learning"

    # 2. HTTP bootstrap of an interview_prep / tech_interview session recovers that same ErrorNode
    response = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 20,
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "speaking",
        },
    )
    assert response.status_code == 201
    body = response.json()

    assert body["production_scenario"]["target_count"] >= 1
    assert str(daily_error_node.unit_id) in body["watchlist_error_ids"]
    warmup_ids = [item["unit_id"] for item in body["warmup_items"]]
    assert str(daily_error_node.unit_id) in warmup_ids

    # Confirm the unified target_i_plus_1 rule was injected into the tech_interview scenario prompt
    assert gemini_stub.last_scenario_request is not None
    assert daily_error_rule in gemini_stub.last_scenario_request["target_items"]  # type: ignore[operator]


async def test_feedback_http_endpoints_block_stage1_leak_and_forged_fields(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """HTTP layer enforces Stage 1 withholding, leak interception, and extra='forbid'."""
    now_utc = frozen_clock.now_utc()
    error_node = LearningUnitDocument(
        user_id=test_settings.default_user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="Yesterday I go",
        original_span="Yesterday I go",
        target_correction="Yesterday I went",
        error_category=ErrorCategory.VERB_TENSE,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        fsrs=FSRSCardState(due_at=now_utc),
        embedding_text="[verb_tense] gap: Yesterday I go | anchor: Yesterday I went",
        embedding=make_unit_basis_vector(7),
        created_at=now_utc,
        updated_at=now_utc,
    )
    await rag_repo.upsert_learning_unit(error_node)

    # Dispatch Stage 1 prompt via HTTP
    prompt_resp = await api_client.post(f"/api/v1/feedback/{error_node.unit_id}/prompt")
    assert prompt_resp.status_code == 200
    prompt_body = prompt_resp.json()
    assert "target_correction" not in prompt_body
    assert "contrastive_explanation" not in prompt_body
    assert "went" not in prompt_body["hint_prompt"].lower()

    # Client attempting to forge reveal=true or attempt_count=2 is rejected with HTTP 422
    forged_resp = await api_client.post(
        f"/api/v1/feedback/{error_node.unit_id}/attempt",
        json={"submission": "Yesterday I go", "reveal": True, "attempt_count": 2},
    )
    assert forged_resp.status_code == 422

    # Unchanged submission returns HTTP 422 with structured code UNCHANGED_OR_EMPTY_ATTEMPT
    unchanged_resp = await api_client.post(
        f"/api/v1/feedback/{error_node.unit_id}/attempt",
        json={"submission": "Yesterday I go"},
    )
    assert unchanged_resp.status_code == 422
    assert unchanged_resp.json()["error"]["code"] == "UNCHANGED_OR_EMPTY_ATTEMPT"
