"""Comprehensive offline tests for the TAB (Bipolar Affective Disorder) adaptive rule layer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fsrs import Rating
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from core.config import Settings
from core.embeddings import DeterministicHashEmbeddingProvider
from core.exceptions import InvalidStateTransitionError
from core.gemini_client import (
    AttemptVerificationResult,
    GeminiDetectedChunkItem,
    GeminiDetectedErrorItem,
    GeminiInteractionsClient,
    GeminiProductionAnalysis,
    StubGeminiClient,
    TabPromptContext,
)
from features.auth.schemas import UpdatePreferencesRequest
from features.feedback_loop.hint_guard import leaks_target
from features.feedback_loop.schemas import (
    AllowedHintType,
    ErrorCategory,
    FeedbackState,
    Stage1PromptResponse,
    Stage2RecastResponse,
    SubmitAttemptRequest,
)
from features.feedback_loop.state_machine import FeedbackStateMachine
from features.fsrs_scheduler.rating_mapper import compute_fsrs_rating, is_high_friction
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import (
    ContextPoolItem,
    LearningUnitDocument,
    SalienceLevel,
    UnitType,
)
from features.session_orch.gamification import apply_consistency_xp, build_gamification_snapshot
from features.session_orch.schemas import SessionTrack
from features.session_orch.tab_adaptation import (
    TabSessionAdaptationDTO,
    apply_single_category_blocking,
    build_semantic_clusters,
    build_sentence_starters,
    build_tab_feedback_scaffolds,
    build_tab_session_adaptation,
)
from features.session_orch.time_allocator import allocate_session_time
from main import create_app
from tests.conftest import FrozenClock, LeakingGeminiStub, make_unit_basis_vector


def _make_error_unit(
    *,
    user_id: UUID,
    now_utc: datetime,
    error_category: ErrorCategory,
    original_span: str,
    target_correction: str,
    axis: int,
    rank_score: float = 0.8,
) -> ContextPoolItem:
    unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text=original_span,
        original_span=original_span,
        target_correction=target_correction,
        abstract_rule=f"rule:{error_category.value}:{axis}",
        contrastive_explanation=f"Use '{target_correction}' naturally.",
        error_category=error_category,
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=1),
            stability=2.0,
            difficulty=6.0,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=4),
        ),
        embedding_text=f"[{error_category.value}] {original_span}",
        embedding=make_unit_basis_vector(axis),
        created_at=now_utc - timedelta(days=5),
        updated_at=now_utc - timedelta(days=4),
    )
    return ContextPoolItem(
        unit=unit,
        pool_role="target_i_plus_1",
        topic_similarity=0.8,
        retrievability=0.7,
        rank_score=rank_score,
    )


def _make_consolidated_item(
    *,
    user_id: UUID,
    now_utc: datetime,
    canonical_text: str,
    axis: int,
    error_category: ErrorCategory | None = None,
) -> ContextPoolItem:
    unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ACTIVE_CHUNK if error_category is None else UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text=canonical_text,
        original_span=canonical_text if error_category else "",
        target_correction=canonical_text if error_category else "",
        error_category=error_category,
        syntactic_frame="frame" if error_category is None else "",
        user_anchor_sentence=f"We applied {canonical_text} during our sprint review."
        if error_category is None
        else "",
        noticed=True,
        feedback_state=FeedbackState.RESOLVED if error_category else None,
        memory_stage=MemoryStage.PROCEDURAL,
        fsrs=FSRSCardState(
            due_at=now_utc + timedelta(days=10),
            stability=25.0,
            difficulty=4.0,
            reps=4,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=1),
        ),
        embedding_text=canonical_text,
        embedding=make_unit_basis_vector(axis),
        created_at=now_utc - timedelta(days=10),
        updated_at=now_utc - timedelta(days=1),
    )
    return ContextPoolItem(
        unit=unit,
        pool_role="consolidated_i",
        topic_similarity=0.9,
        retrievability=0.95,
        rank_score=0.9,
    )


async def test_preferences_patch_onboarding_persistence_and_standard_switch(
    frozen_clock: FrozenClock,
) -> None:
    """PATCH /api/v1/auth/preferences works at onboarding/dashboard and persists."""
    settings = Settings(
        jwt_secret_key="tab-adaptation-test-jwt-secret-key-32bytes!",
        seed_users_on_startup=True,
        seed_nicolas_password="test-nicolas-pass",
        seed_flavia_password="test-flavia-pass",
    )
    app = create_app(
        settings=settings,
        clock=frozen_clock,
        embeddings=DeterministicHashEmbeddingProvider(),
        gemini_client=StubGeminiClient(),
        use_in_memory_repo=True,
    )

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Unauthenticated -> 401
            unauth = await client.patch(
                "/api/v1/auth/preferences",
                json={"cognitive_profile": "tab_support"},
            )
            assert unauth.status_code == 401

            login = await client.post(
                "/api/v1/auth/login",
                json={"username": "Nicolas", "password": "test-nicolas-pass"},
            )
            assert login.status_code == 200
            assert login.json()["user"]["cognitive_profile"] == "standard"
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            # Extra fields forbidden & invalid profile rejected with 422
            bad_extra = await client.patch(
                "/api/v1/auth/preferences",
                headers=headers,
                json={"cognitive_profile": "tab_support", "forged": True},
            )
            assert bad_extra.status_code == 422
            bad_val = await client.patch(
                "/api/v1/auth/preferences",
                headers=headers,
                json={"cognitive_profile": "unknown_mode"},
            )
            assert bad_val.status_code == 422

            # Allowed before/during onboarding (depends only on get_current_user)
            pref_resp = await client.patch(
                "/api/v1/auth/preferences",
                headers=headers,
                json={"cognitive_profile": "tab_support"},
            )
            assert pref_resp.status_code == 200
            assert pref_resp.json()["cognitive_profile"] == "tab_support"

            me_resp = await client.get("/api/v1/auth/me", headers=headers)
            assert me_resp.status_code == 200
            assert me_resp.json()["cognitive_profile"] == "tab_support"

            # CEFR onboarding preserves cognitive_profile and uses TAB support cleanly
            cefr = await client.post(
                "/api/v1/onboarding/cefr",
                headers=headers,
                json={
                    "input_modality": "text",
                    "task_prompt": "Describe how you organize your work week.",
                    "user_response": (
                        "Yesterday I go to the office early because I am responsible of "
                        "coordinating our weekly schedule although things changed fast."
                    ),
                },
            )
            assert cefr.status_code == 200
            assert cefr.json()["onboarding_completed"] is True

            # Dashboard reflects tab_support durations & adaptations
            dash_tab = await client.get("/api/v1/dashboard/home", headers=headers)
            assert dash_tab.status_code == 200
            dash_body = dash_tab.json()
            assert dash_body["cognitive_profile"] == "tab_support"
            assert dash_body["available_durations"] == [5, 10, 15, 20, 30]
            assert dash_body["tab_adaptations"] is not None
            assert dash_body["tab_adaptations"]["enabled"] is True
            assert dash_body["tab_adaptations"]["hide_countdown_timer"] is True
            assert dash_body["tab_adaptations"]["enable_mindfulness_anchor"] is True
            assert dash_body["tab_adaptations"]["compassionate_streak_grace_days"] == 3
            assert len(dash_body["tab_adaptations"]["semantic_clusters"]) >= 1
            assert 2 <= len(dash_body["tab_adaptations"]["sentence_starters"]) <= 3

            # Switching back to standard restores standard dashboard contract
            revert_resp = await client.patch(
                "/api/v1/auth/preferences",
                headers=headers,
                json={"cognitive_profile": "standard"},
            )
            assert revert_resp.status_code == 200
            assert revert_resp.json()["cognitive_profile"] == "standard"

            dash_std = await client.get("/api/v1/dashboard/home", headers=headers)
            assert dash_std.status_code == 200
            assert dash_std.json()["cognitive_profile"] == "standard"
            assert dash_std.json()["available_durations"] == [10, 15, 20, 30]
            assert dash_std.json()["tab_adaptations"] is None

    # Validate UpdatePreferencesRequest strictness directly
    with pytest.raises(ValidationError):
        UpdatePreferencesRequest.model_validate({"cognitive_profile": "tab_support", "x": 1})


async def test_micro_duration_5min_allowed_only_in_tab_support(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
) -> None:
    """5-minute duration requires allow_micro_duration / cognitive_profile='tab_support'."""
    with pytest.raises(ValueError, match="Unsupported session duration"):
        allocate_session_time(5)

    alloc = allocate_session_time(5, allow_micro_duration=True)
    assert alloc.duration_minutes == 5
    assert alloc.total_seconds == 300
    assert alloc.warmup_seconds == 60
    assert alloc.production_seconds == 180
    assert alloc.feedback_seconds == 60
    assert alloc.warmup_item_cap == 2

    # Standard user -> HTTP 422 on duration_minutes=5
    std_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 5,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
        },
    )
    assert std_resp.status_code == 422
    assert std_resp.json()["error"]["code"] == "MICRO_DURATION_REQUIRES_TAB_SUPPORT"

    # Enable tab_support via PATCH /preferences -> 5-minute session succeeds with HTTP 201
    pref = await api_client.patch(
        "/api/v1/auth/preferences",
        json={"cognitive_profile": "tab_support"},
    )
    assert pref.status_code == 200

    tab_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 5,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "low_energy",
        },
    )
    assert tab_resp.status_code == 201
    body = tab_resp.json()
    assert body["cognitive_profile"] == "tab_support"
    assert body["energy_mood_state"] == "low_energy"
    assert body["xp_reward_estimate"] == 20
    assert body["time_allocation"] == {
        "duration_minutes": 5,
        "total_seconds": 300,
        "warmup_seconds": 60,
        "production_seconds": 180,
        "feedback_seconds": 60,
        "warmup_pct": 20,
        "production_pct": 60,
        "feedback_pct": 20,
        "warmup_item_cap": 2,
    }
    assert body["production_scenario"]["word_count_target"] == {
        "min_words": 45,
        "max_words": 70,
    }
    assert body["tab_adaptations"]["gentle_hint_support"] is True
    assert body["tab_adaptations"]["single_channel_recommended"] is True
    assert body["tab_adaptations"]["break_checkpoint_after_sec"] is None

    # 20-min low_energy session reduces word targets (~70%) and sets break checkpoint at 600s
    sess_20 = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 20,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "low_energy",
        },
    )
    assert sess_20.status_code == 201
    body_20 = sess_20.json()
    assert body_20["production_scenario"]["word_count_target"] == {
        "min_words": 112,
        "max_words": 147,
    }
    assert body_20["tab_adaptations"]["break_checkpoint_after_sec"] == 600

    # Complete the 5-min session with 46 words (within 45-70 target) -> completed, not abandoned
    sess5_id = body["session_id"]
    writing_46 = " ".join(["calm"] * 46)
    gemini_turn_resp = await api_client.post(
        f"/api/v1/sessions/{sess5_id}/production/turn",
        json={
            "submission_text": writing_46,
            "response_latency_ms": 9000,
            "edit_backtrack_count": 0,
        },
    )
    assert gemini_turn_resp.status_code == 200
    assert gemini_turn_resp.json()["ready_for_feedback_block"] is True

    complete_5 = await api_client.post(
        f"/api/v1/sessions/{sess5_id}/complete",
        json={"force_early_exit": False},
    )
    assert complete_5.status_code == 200
    assert complete_5.json()["status"] == "completed"
    assert complete_5.json()["duration_minutes"] == 5
    assert complete_5.json()["ingestion_report"]["abandoned"] is False


def test_single_category_blocking_semantic_clusters_and_sentence_starters() -> None:
    """Pure TAB functions enforce single-category blocking, 3-4 cluster caps, and starters."""
    user_id = uuid4()
    now_utc = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)

    items = [
        _make_error_unit(
            user_id=user_id,
            now_utc=now_utc,
            error_category=ErrorCategory.PREPOSITION,
            original_span="responsible of",
            target_correction="responsible for",
            axis=1,
            rank_score=0.95,
        ),
        _make_error_unit(
            user_id=user_id,
            now_utc=now_utc,
            error_category=ErrorCategory.VERB_TENSE,
            original_span="yesterday i go",
            target_correction="yesterday i went",
            axis=2,
            rank_score=0.90,
        ),
        _make_error_unit(
            user_id=user_id,
            now_utc=now_utc,
            error_category=ErrorCategory.VERB_TENSE,
            original_span="last week she see",
            target_correction="last week she saw",
            axis=3,
            rank_score=0.85,
        ),
        _make_error_unit(
            user_id=user_id,
            now_utc=now_utc,
            error_category=ErrorCategory.VERB_TENSE,
            original_span="two days ago we buy",
            target_correction="two days ago we bought",
            axis=4,
            rank_score=0.80,
        ),
    ]

    # Filters to at most 2 items belonging strictly to the predominant category (verb_tense)
    blocked = apply_single_category_blocking(items, pacing_guard_active=False)
    assert len(blocked) == 2
    assert all(i.unit.error_category == ErrorCategory.VERB_TENSE for i in blocked)

    # Pacing guard active -> 0 target items
    blocked_paced = apply_single_category_blocking(items, pacing_guard_active=True)
    assert blocked_paced == []

    # Semantic clusters cap each group at 3-4 items max even with 7 items in one category
    consolidated = [
        _make_consolidated_item(
            user_id=user_id,
            now_utc=now_utc,
            canonical_text=f"anchor phrase {idx}",
            axis=20 + idx,
        )
        for idx in range(7)
    ]
    clusters = build_semantic_clusters(consolidated, session_track="tech_interview")
    assert len(clusters) == 2
    assert all(3 <= len(c.items) <= 4 for c in clusters)
    assert sum(len(c.items) for c in clusters) == 7

    # Cold-start clusters also stay bounded at 3-4 items
    cold_clusters = build_semantic_clusters([], session_track="hr_interview")
    assert len(cold_clusters) == 2
    assert all(3 <= len(c.items) <= 4 for c in cold_clusters)

    # Sentence starters return 2-3 items tailored to track/focus
    starters_focus = build_sentence_starters(
        session_track="tech_interview",
        single_category_focus="verb_tense",
    )
    assert 2 <= len(starters_focus) <= 3
    assert any("Yesterday" in s or "Last week" in s for s in starters_focus)

    starters_track = build_sentence_starters(session_track="hr_interview")
    assert 2 <= len(starters_track) <= 3

    # TabSessionAdaptationDTO invariant check for 30-min session
    dto, blocked_out = build_tab_session_adaptation(
        energy_mood_state="stable",
        duration_minutes=30,
        sessions_today=0,
        session_track=SessionTrack.TECH_INTERVIEW.value,
        consolidated_items=consolidated,
        target_items=items,
    )
    assert isinstance(dto, TabSessionAdaptationDTO)
    assert len(blocked_out) == 2
    assert dto.single_category_focus == "verb_tense"
    assert dto.break_checkpoint_after_sec == 900
    assert dto.gentle_hint_support is False
    assert dto.pacing_guard_active is False
    assert dto.max_new_units_today == 4


async def test_fsrs_latency_exemption_unit_and_warmup_http(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """TAB latency exemption prevents executive slowness from downgrading Good -> Hard."""
    slow_speaking = PerformanceSignals(
        task_measure_type=TaskMeasureType.CR,
        modality="speaking",
        produced_correctly_first_try=True,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=False,
        hint_used=False,
        used_in_novel_context=False,
        response_latency_ms=14000,
        hesitation_ratio=0.65,
        edit_backtrack_count=0,
        ignore_latency_penalties=False,
    )
    assert is_high_friction(slow_speaking) is True
    assert compute_fsrs_rating(slow_speaking) == Rating.Hard

    exempt_speaking = PerformanceSignals(
        **{**slow_speaking.model_dump(), "ignore_latency_penalties": True}
    )
    assert is_high_friction(exempt_speaking) is False
    assert compute_fsrs_rating(exempt_speaking) == Rating.Good

    # Writing: slow latency is exempted, while non-temporal edit_backtrack_count >= 3 still applies
    slow_writing_clean = PerformanceSignals(
        task_measure_type=TaskMeasureType.CR,
        modality="writing",
        produced_correctly_first_try=True,
        attempt_count=1,
        recast_shown=False,
        self_repaired_on_prompt=False,
        hint_used=False,
        used_in_novel_context=False,
        response_latency_ms=25000,
        hesitation_ratio=0.5,
        edit_backtrack_count=1,
        ignore_latency_penalties=True,
    )
    assert is_high_friction(slow_writing_clean) is False
    assert compute_fsrs_rating(slow_writing_clean) == Rating.Good

    backtrack_writing = PerformanceSignals(
        **{**slow_writing_clean.model_dump(), "edit_backtrack_count": 3}
    )
    assert is_high_friction(backtrack_writing) is True
    assert compute_fsrs_rating(backtrack_writing) == Rating.Hard

    # HTTP warmup check: TAB user with 18s latency & 0.70 hesitation still gets Good (3)
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()
    due_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="Yesterday I go",
        original_span="Yesterday I go",
        target_correction="Yesterday I went",
        abstract_rule="simple past",
        contrastive_explanation="Use 'went' for past.",
        error_category=ErrorCategory.VERB_TENSE,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=1),
            stability=3.0,
            difficulty=6.0,
            reps=1,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=4),
        ),
        embedding_text="[verb_tense] Yesterday I go",
        embedding=make_unit_basis_vector(41),
        created_at=now_utc - timedelta(days=5),
        updated_at=now_utc - timedelta(days=4),
    )
    await rag_repo.upsert_learning_unit(due_unit)
    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})

    sess_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "speaking",
        },
    )
    assert sess_resp.status_code == 201
    sess_id = sess_resp.json()["session_id"]

    warmup_resp = await api_client.post(
        f"/api/v1/sessions/{sess_id}/warmup/{due_unit.unit_id}/submit",
        json={
            "submission_text": "Yesterday I went to the store before lunch.",
            "modality": "speaking",
            "response_latency_ms": 18000,
            "hesitation_ratio": 0.70,
            "edit_backtrack_count": 0,
            "hint_used": False,
        },
    )
    assert warmup_resp.status_code == 200
    assert warmup_resp.json()["is_correct"] is True
    assert warmup_resp.json()["fsrs_rating_applied"] == 3


async def test_tab_low_energy_keeps_hint_first_and_explicit_reveal(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    gemini_stub: LeakingGeminiStub,
    fsrs_adapter: PyFSRSSchedulerAdapter,
    test_settings: Settings,
) -> None:
    """Casos 12 & 13 (v2): hint first for every TAB mood; the answer only on explicit request."""
    now_utc = frozen_clock.now_utc()
    user_id = uuid4()

    # 1. Unit test FeedbackStateMachine in stable TAB mode
    err_stable = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="I work here since 2023",
        original_span="I work here since 2023",
        target_correction="I have worked here since 2023",
        abstract_rule="present perfect with since",
        contrastive_explanation="Use 'have worked' with 'since' for ongoing duration.",
        error_category=ErrorCategory.VERB_TENSE,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        fsrs=FSRSCardState(due_at=now_utc),
        embedding_text="[verb_tense] I work here since 2023",
        embedding=make_unit_basis_vector(12),
        created_at=now_utc,
        updated_at=now_utc,
    )
    await rag_repo.upsert_learning_unit(err_stable)

    fsrs_service = FSRSSchedulerService(
        scheduler=fsrs_adapter,
        clock=frozen_clock,
        review_log_store=rag_repo,
    )
    fsm = FeedbackStateMachine(
        repository=rag_repo,
        gemini_client=gemini_stub,
        fsrs_service=fsrs_service,
        clock=frozen_clock,
    )

    stage1 = await fsm.dispatch_stage1_prompt(
        user_id,
        err_stable.unit_id,
        supportive_note_pt="Sem pressa: tente ajustar o tempo verbal.",
        word_bank_cues=["worked", "have", "since + start point", "last year"],
        tab_context=TabPromptContext(enabled=True, energy_mood_state="stable"),
    )
    assert isinstance(stage1, Stage1PromptResponse)
    assert stage1.attempt_count == 1
    assert "target_correction" not in stage1.model_dump()
    assert not leaks_target(
        stage1.hint_prompt, err_stable.original_span, err_stable.target_correction
    )
    # Leaking delta tokens ('worked', 'have') must be stripped from word_bank_cues
    assert "worked" not in stage1.word_bank_cues
    assert "have" not in stage1.word_bank_cues
    assert "last year" in stage1.word_bank_cues
    assert stage1.supportive_note_pt is not None

    # 2. HTTP flow: switch to tab_support and verify low_energy vs stable production turns
    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})

    # 2a. Stable session -> Stage 1 strict prompt
    stable_sess = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "stable",
        },
    )
    assert stable_sess.status_code == 201
    stable_id = stable_sess.json()["session_id"]

    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript="Yesterday I go to the office and shared our weekly notes.",
            asr_confidence=1.0,
            hesitation_ratio=0.0,
            fluency_summary="Clear writing.",
            interlocutor_followup="What happened next?",
            detected_errors=[
                GeminiDetectedErrorItem(
                    original_span="Yesterday I go to the office",
                    target_correction="Yesterday I went to the office",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Try saying 'Yesterday I went to the office'.",
                    contrastive_explanation="Use simple past 'went' with 'yesterday'.",
                    normalized_pattern="yesterday i go stable",
                    severity="global",
                )
            ],
            detected_chunks=[],
        )
    )
    stable_turn = await api_client.post(
        f"/api/v1/sessions/{stable_id}/production/turn",
        json={
            "submission_text": "Yesterday I go to the office and shared our weekly notes.",
            "response_latency_ms": 1500,
            "edit_backtrack_count": 0,
        },
    )
    assert stable_turn.status_code == 200
    stable_node = stable_turn.json()["pending_error_nodes"][0]
    assert stable_node["stage"] == "stage_1_prompt"
    assert stable_node["attempt_count"] == 1
    assert "target_correction" not in stable_node
    assert "went" not in stable_node["hint_prompt"].lower()
    assert stable_node["supportive_note_pt"] is not None

    # 2b. Low-energy session -> still hint first (v2, p16), lighter: most explicit hint,
    # supportive note and word bank, never the corrected form.
    low_sess = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 5,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "low_energy",
        },
    )
    assert low_sess.status_code == 201
    low_id = low_sess.json()["session_id"]

    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript="I am responsible of the weekly report for our squad.",
            asr_confidence=1.0,
            hesitation_ratio=0.0,
            fluency_summary="Gentle progress.",
            interlocutor_followup="Tell me one step in simple words.",
            detected_errors=[
                GeminiDetectedErrorItem(
                    original_span="responsible of the weekly report",
                    target_correction="responsible for the weekly report",
                    error_category=ErrorCategory.PREPOSITION,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Check the preposition.",
                    contrastive_explanation="Pair 'responsible' with 'for' naturally.",
                    normalized_pattern="responsible of weekly report",
                    severity="global",
                )
            ],
            detected_chunks=[],
        )
    )
    low_turn = await api_client.post(
        f"/api/v1/sessions/{low_id}/production/turn",
        json={
            "submission_text": "I am responsible of the weekly report for our squad.",
            "response_latency_ms": 6000,
            "edit_backtrack_count": 0,
        },
    )
    assert low_turn.status_code == 200
    low_hint = low_turn.json()["pending_error_nodes"][0]
    assert low_hint["stage"] == "stage_1_prompt"
    assert low_hint["feedback_state"] == "prompted"
    assert low_hint["hint_type"] == AllowedHintType.METALINGUISTIC_CLUE.value
    assert "target_correction" not in low_hint
    assert low_hint["supportive_note_pt"] is not None
    assert low_hint["word_bank_cues"]

    persisted_low = await rag_repo.get_learning_unit(
        test_settings.default_user_id,
        UUID(low_hint["error_node_id"]),
    )
    assert persisted_low is not None
    assert persisted_low.feedback_state == FeedbackState.PROMPTED
    assert persisted_low.recast_shown is False

    # The direct detected -> recast_shown shortcut is forbidden for every profile.
    with pytest.raises(InvalidStateTransitionError):
        FeedbackStateMachine.transition_state(FeedbackState.DETECTED, FeedbackState.RECAST_SHOWN)

    # 3. Explicit reveal without acknowledging the warning -> 422
    no_ack = await api_client.post(
        f"/api/v1/feedback/{low_hint['error_node_id']}/explicit-reveal",
        json={},
    )
    assert no_ack.status_code == 422

    # Explicit reveal with acknowledged warning -> recast + warning + explicit_choices record
    reveal = await api_client.post(
        f"/api/v1/feedback/{low_hint['error_node_id']}/explicit-reveal",
        json={"acknowledged_warning": True},
    )
    assert reveal.status_code == 200
    low_node = reveal.json()
    assert low_node["stage"] == "stage_2_recast"
    assert low_node["feedback_state"] == "recast_shown"
    assert low_node["target_correction"] == "responsible for the weekly report"
    assert low_node["requires_original_sentence"] is True
    assert low_node["explicit_choice_warning"]
    choices = await rag_repo.list_explicit_choices(
        user_id=test_settings.default_user_id, kind="reveal_answer"
    )
    assert len(choices) == 1

    # Verbatim copy still blocked -> stays in recast_shown
    copy_attempt = await api_client.post(
        f"/api/v1/feedback/{low_node['error_node_id']}/attempt",
        json={"submission": "responsible for the weekly report", "modality": "writing"},
    )
    assert copy_attempt.status_code == 200
    assert copy_attempt.json()["stage"] == "stage_2_recast"

    # Original reformulation completes repair -> reformulation_verified
    gemini_stub.enqueue_verification(
        AttemptVerificationResult(
            target_structure_fixed=True,
            meaning_coherent=True,
            feedback_note="Verified original reformulation.",
        )
    )
    novel_attempt = await api_client.post(
        f"/api/v1/feedback/{low_node['error_node_id']}/attempt",
        json={
            "submission": (
                "My colleague is responsible for deploying the analytics service every Friday."
            ),
            "modality": "writing",
        },
    )
    assert novel_attempt.status_code == 200
    assert novel_attempt.json()["stage"] == "verified"
    assert novel_attempt.json()["feedback_state"] == "reformulation_verified"
    # Revealed answer closes with Rating.Again, like any recast.
    assert novel_attempt.json()["fsrs_rating_applied"] == 1


def test_compassionate_streak_grace_days_1_to_3_preserved_4_plus_reset() -> None:
    """TAB compassionate streak preserves gaps of 1-3 days and resets on 4+ day gaps."""
    tz = "America/Sao_Paulo"
    base_raw = {
        "current_streak_days": 7,
        "longest_streak_days": 10,
        "total_xp": 400,
        "daily_xp_today": 50,
        "daily_goal_xp": 100,
        "last_active_local_date": "2026-12-01",
    }

    # Day +1 (Dec 2, gap=1): both standard and TAB preserve without grace flag
    day1_utc = datetime(2026, 12, 2, 15, 0, 0, tzinfo=UTC)
    std_d1 = build_gamification_snapshot(
        base_raw, now_utc=day1_utc, user_timezone=tz, streak_grace_days=0
    )
    tab_d1 = build_gamification_snapshot(
        base_raw, now_utc=day1_utc, user_timezone=tz, streak_grace_days=3
    )
    assert std_d1.current_streak_days == 7 and std_d1.streak_protected_by_grace is False
    assert tab_d1.current_streak_days == 7 and tab_d1.streak_protected_by_grace is False

    # Day +2 (Dec 3, gap=2): standard resets; TAB keeps 7 with streak_protected_by_grace=True
    day2_utc = datetime(2026, 12, 3, 15, 0, 0, tzinfo=UTC)
    std_d2 = build_gamification_snapshot(
        base_raw, now_utc=day2_utc, user_timezone=tz, streak_grace_days=0
    )
    tab_d2 = build_gamification_snapshot(
        base_raw, now_utc=day2_utc, user_timezone=tz, streak_grace_days=3
    )
    assert std_d2.current_streak_days == 0 and std_d2.streak_protected_by_grace is False
    assert tab_d2.current_streak_days == 7 and tab_d2.streak_protected_by_grace is True

    # Day +3 (Dec 4, gap=3): TAB still preserves 7 with streak_protected_by_grace=True
    day3_utc = datetime(2026, 12, 4, 15, 0, 0, tzinfo=UTC)
    tab_d3 = build_gamification_snapshot(
        base_raw, now_utc=day3_utc, user_timezone=tz, streak_grace_days=3
    )
    assert tab_d3.current_streak_days == 7 and tab_d3.streak_protected_by_grace is True

    # Practicing on Day +3 extends the protected streak (7 -> 8) and clears grace flag
    resumed = apply_consistency_xp(
        tab_d3,
        xp_delta=10,
        now_utc=day3_utc,
        user_timezone=tz,
        streak_grace_days=3,
    )
    assert resumed.current_streak_days == 8
    assert resumed.streak_protected_by_grace is False

    # Day +4 (Dec 5, gap=4): resets to 0 cleanly
    day4_utc = datetime(2026, 12, 5, 15, 0, 0, tzinfo=UTC)
    tab_d4 = build_gamification_snapshot(
        base_raw, now_utc=day4_utc, user_timezone=tz, streak_grace_days=3
    )
    assert tab_d4.current_streak_days == 0
    assert tab_d4.streak_protected_by_grace is False


async def test_pacing_guard_blocks_new_units_in_accelerated_mood_and_2plus_sessions(
    api_client: AsyncClient,
    gemini_stub: LeakingGeminiStub,
) -> None:
    """Pacing guard activates on accelerated mood or >= 2 sessions/day, capping new units to 0."""
    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})

    # 1. Accelerated mood activates pacing_guard_active and sets max_new_units_today == 0
    acc_sess = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "accelerated",
        },
    )
    assert acc_sess.status_code == 201
    acc_body = acc_sess.json()
    assert acc_body["tab_adaptations"]["pacing_guard_active"] is True
    assert acc_body["tab_adaptations"]["max_new_units_today"] == 0
    assert acc_body["tab_adaptations"]["gentle_hint_support"] is False
    assert acc_body["production_scenario"]["target_count"] == 0

    acc_id = acc_body["session_id"]
    writing_text = " ".join(["architecture"] * 55)
    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript=writing_text,
            asr_confidence=1.0,
            hesitation_ratio=0.0,
            fluency_summary="High energy flow.",
            interlocutor_followup="Let's wrap up calmly.",
            detected_errors=[],
            detected_chunks=[
                GeminiDetectedChunkItem(
                    canonical_text="weigh the trade-offs",
                    syntactic_frame="weigh + the trade-offs",
                    user_anchor_sentence=(
                        "Engineering teams always weigh the trade-offs carefully before shipping."
                    ),
                    cefr_band="C1",
                )
            ],
        )
    )
    await api_client.post(
        f"/api/v1/sessions/{acc_id}/production/turn",
        json={
            "submission_text": writing_text,
            "response_latency_ms": 500,
            "edit_backtrack_count": 0,
        },
    )
    acc_complete = await api_client.post(
        f"/api/v1/sessions/{acc_id}/complete",
        json={"force_early_exit": False},
    )
    assert acc_complete.status_code == 200
    assert acc_complete.json()["ingestion_report"]["active_chunks_created"] == 0

    # 2. Second session today (stable) -> prior sessions == 1 (< 2), pacing_guard_active is False
    sess_2 = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "stable",
        },
    )
    assert sess_2.status_code == 201
    assert sess_2.json()["tab_adaptations"]["pacing_guard_active"] is False
    assert sess_2.json()["tab_adaptations"]["max_new_units_today"] == 4

    # 3. Third session today (even in stable mood) -> prior == 2 -> pacing_guard_active=True
    sess_3 = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "stable",
        },
    )
    assert sess_3.status_code == 201
    assert sess_3.json()["tab_adaptations"]["pacing_guard_active"] is True
    assert sess_3.json()["tab_adaptations"]["max_new_units_today"] == 0

    # Dashboard also reflects pacing guard after >= 2 sessions today
    dash = await api_client.get("/api/v1/dashboard/home")
    assert dash.status_code == 200
    assert dash.json()["tab_adaptations"]["pacing_guard_active"] is True
    assert dash.json()["tab_adaptations"]["max_new_units_today"] == 0


async def test_tab_gemini_prompt_context_in_stub_and_interactions_client() -> None:
    """TabPromptContext produces consistent plain-language prompts in Stub & Interactions."""
    stub = StubGeminiClient()
    ctx = TabPromptContext(
        enabled=True,
        energy_mood_state="low_energy",
        single_category_focus="verb_tense",
        sentence_starters=["Yesterday, I started by..."],
    )

    scenario = await stub.generate_production_scenario(
        session_mode="daily_learning",
        session_track="curated_topics",
        modality="speaking",
        topic_title="Daily Routines",
        topic_description="Share your morning routine.",
        cefr_band="B1",
        consolidated_items=[],
        target_items=["past simple"],
        episodic_notes=[],
        tab_context=ctx,
    )
    assert "Yesterday, I started by..." in scenario.opening_prompt
    assert all(q.count("?") <= 1 for q in scenario.follow_up_prompts)

    analysis = await stub.analyze_production(
        modality="speaking",
        session_mode="daily_learning",
        session_track="curated_topics",
        topic_title="Daily Routines",
        cefr_band="B1",
        watchlist_errors=[],
        text_input="Yesterday I went to work calmly.",
        tab_context=ctx,
    )
    assert "simpler words" in analysis.interlocutor_followup.lower()

    hint = await stub.generate_stage1_hint(
        original_span="Yesterday I go",
        target_correction="Yesterday I went",
        error_category="verb_tense",
        hint_type="metalinguistic_clue",
        tab_context=ctx,
    )
    assert "went" not in hint.lower()
    assert "take your time" in hint.lower()

    cefr = await stub.evaluate_cefr_placement(
        input_modality="text",
        task_prompt="Describe your week.",
        user_response="Yesterday I worked on our release notes and helped my teammate.",
        tab_context=ctx,
    )
    assert "paráfrases" in cefr.next_focus_pt.lower()

    # Interactions client appends TAB cognitive accessibility section when tab_context is active
    captured: list[dict[str, object]] = []

    class _FakeInteractions:
        def create(self, **kwargs: object) -> object:
            captured.append(kwargs)
            return SimpleNamespace(
                output_text=(
                    '{"scenario_title":"Daily Routines","interviewer_persona":"Partner",'
                    '"opening_prompt":"How did you start your morning?","follow_up_prompts":[],'
                    '"tts_style":"calm","support_text":"Simple context.",'
                    '"target_structures_embedded":[]}'
                )
            )

    client = GeminiInteractionsClient(api_key="test-key")
    client._client = SimpleNamespace(interactions=_FakeInteractions())
    await client.generate_production_scenario(
        session_mode="daily_learning",
        session_track="curated_topics",
        modality="speaking",
        topic_title="Daily Routines",
        topic_description="Share your morning routine.",
        cefr_band="B1",
        consolidated_items=[],
        target_items=[],
        episodic_notes=[],
        tab_context=ctx,
    )
    assert len(captured) == 1
    sys_instr = str(captured[0]["system_instruction"])
    assert "COGNITIVE ACCESSIBILITY (TAB SUPPORT)" in sys_instr
    assert "single-clause" in sys_instr
    assert "circumlocution" in sys_instr


async def test_tab_complete_session_enforces_4_new_units_per_day_budget(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """In tab_support (non-pacing-guarded), complete_session caps new units per day at 4."""
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()

    # Seed 3 units already created today
    for idx in range(3):
        await rag_repo.upsert_learning_unit(
            LearningUnitDocument(
                user_id=user_id,
                unit_type=UnitType.ACTIVE_CHUNK,
                cefr_band="B2",
                origin_mode="daily_learning",
                canonical_text=f"existing phrase {idx}",
                syntactic_frame="frame",
                user_anchor_sentence=f"We applied existing phrase {idx} in production today.",
                noticed=True,
                memory_stage=MemoryStage.DECLARATIVE,
                fsrs=FSRSCardState(due_at=now_utc + timedelta(days=1), stability=1.0),
                embedding_text=f"existing phrase {idx}",
                embedding=make_unit_basis_vector(60 + idx),
                created_at=now_utc,
                updated_at=now_utc,
            )
        )

    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})
    sess_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "energy_mood_state": "stable",
        },
    )
    assert sess_resp.status_code == 201
    sess_id = sess_resp.json()["session_id"]

    # Turn produces 3 valid novel chunks, but daily TAB cap=4 allows only 1 more (3 + 1 == 4)
    writing_text = " ".join(["clarity"] * 55)
    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript=writing_text,
            asr_confidence=1.0,
            hesitation_ratio=0.0,
            fluency_summary="Calm flow.",
            interlocutor_followup="What else?",
            detected_errors=[],
            detected_chunks=[
                GeminiDetectedChunkItem(
                    canonical_text="novel chunk alpha",
                    syntactic_frame="novel + chunk + alpha",
                    user_anchor_sentence=(
                        "Teams practice novel chunk alpha calmly during weekly reviews."
                    ),
                    cefr_band="B2",
                ),
                GeminiDetectedChunkItem(
                    canonical_text="novel chunk beta",
                    syntactic_frame="novel + chunk + beta",
                    user_anchor_sentence=(
                        "Teams practice novel chunk beta calmly during weekly reviews."
                    ),
                    cefr_band="B2",
                ),
                GeminiDetectedChunkItem(
                    canonical_text="novel chunk gamma",
                    syntactic_frame="novel + chunk + gamma",
                    user_anchor_sentence=(
                        "Teams practice novel chunk gamma calmly during weekly reviews."
                    ),
                    cefr_band="B2",
                ),
            ],
        )
    )
    await api_client.post(
        f"/api/v1/sessions/{sess_id}/production/turn",
        json={
            "submission_text": writing_text,
            "response_latency_ms": 1000,
            "edit_backtrack_count": 0,
        },
    )
    complete_resp = await api_client.post(
        f"/api/v1/sessions/{sess_id}/complete",
        json={"force_early_exit": False},
    )
    assert complete_resp.status_code == 200
    report = complete_resp.json()["ingestion_report"]
    assert report["active_chunks_created"] == 1
    assert report["active_chunks_discarded"] == 2


async def test_novice_a1_tab_adaptation_delivers_beginner_starters_and_l1_gloss() -> None:
    """Verify Sweller expertise-reversal & Sakın formulaic starters adapt to CEFR A1 vs B2."""
    a1_adaptation, _ = build_tab_session_adaptation(
        energy_mood_state="low_energy",
        duration_minutes=15,
        sessions_today=0,
        session_track="free_topic",
        cefr_band="A1",
    )
    assert a1_adaptation.cefr_band == "A1"
    assert a1_adaptation.show_l1_gloss is True
    assert "My name is ..., and I live in ..." in a1_adaptation.sentence_starters
    assert "What matters most to me here is..." not in a1_adaptation.sentence_starters
    assert a1_adaptation.semantic_clusters[0].category_label == "Para Começar a Frase (A1)"
    for starter in a1_adaptation.sentence_starters:
        assert "Significa:" in a1_adaptation.item_hints[starter]

    b2_adaptation, _ = build_tab_session_adaptation(
        energy_mood_state="stable",
        duration_minutes=15,
        sessions_today=0,
        session_track="free_topic",
        cefr_band="B2",
    )
    assert b2_adaptation.cefr_band == "B2"
    assert b2_adaptation.show_l1_gloss is False
    assert "Something I notice about this is..." in b2_adaptation.sentence_starters

    stub = StubGeminiClient()
    a1_scenario = await stub.generate_production_scenario(
        session_mode="daily_learning",
        session_track="free_topic",
        modality="speaking",
        topic_title="Minha Rotina",
        topic_description="Descrever o dia com palavras simples.",
        cefr_band="A1",
        consolidated_items=[],
        target_items=[],
        episodic_notes=[],
        tab_context=TabPromptContext(
            enabled=True,
            energy_mood_state="low_energy",
            sentence_starters=a1_adaptation.sentence_starters,
            cefr_band="A1",
        ),
    )
    assert "simple words" in a1_scenario.opening_prompt.lower()
    assert a1_adaptation.sentence_starters[0] in a1_scenario.opening_prompt


async def test_tab_feedback_word_bank_has_real_insertable_cues_and_preserves_stage2_retries(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
) -> None:
    """Word-bank cues must be real insertable starters (never 'base form') across retries."""
    forbidden_fragments = ("base form", "finished action", "singular subject", "+", "/")
    for band in ("A1", "A2", "B2"):
        for cat in ErrorCategory:
            _recast, note_pt, cues = build_tab_feedback_scaffolds(
                error_category=cat,
                energy_mood_state="low_energy",
                cefr_band=band,
            )
            assert note_pt
            assert cues
            for cue in cues:
                lower_cue = cue.lower()
                for forbidden in forbidden_fragments:
                    assert forbidden not in lower_cue

    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})
    now_utc = frozen_clock.now_utc()
    user_id = UUID("00000000-0000-4000-8000-000000000001")
    test_profile = await rag_repo.get_user_profile(user_id)
    assert test_profile is not None
    await rag_repo.upsert_user_profile(
        user_id,
        {**test_profile, "cefr_band": "A1", "preferred_energy_mood": "low_energy"},
    )

    err_node = LearningUnitDocument(
        user_id=UUID("00000000-0000-4000-8000-000000000001"),
        unit_type=UnitType.ERROR_NODE,
        cefr_band="A1",
        origin_mode="daily_learning",
        canonical_text="like + verb-ing",
        original_span="like drink",
        target_correction="like drinking",
        abstract_rule="After like, use verb-ing.",
        contrastive_explanation="Verbs following like often take the gerund or infinitive form.",
        error_category=ErrorCategory.MORPHOLOGICAL_INFLECTION,
        noticed=True,
        feedback_state=FeedbackState.RECAST_SHOWN,
        attempt_count=2,
        recast_shown=True,
        fsrs=FSRSCardState(due_at=now_utc),
        embedding_text="[morphological_inflection] like + verb-ing",
        embedding=make_unit_basis_vector(21),
        created_at=now_utc,
        updated_at=now_utc,
    )
    await rag_repo.upsert_learning_unit(err_node)

    # Short Stage 2 retry fails anti-copy (<5 words) while keeping A1 word_bank_cues & feedback_note
    retry_resp = await api_client.post(
        f"/api/v1/feedback/{err_node.unit_id}/attempt",
        json=SubmitAttemptRequest(submission="Every day I like").model_dump(),
    )
    assert retry_resp.status_code == 200
    body = Stage2RecastResponse.model_validate(retry_resp.json())
    assert body.attempt_count == 3
    assert body.supportive_note_pt is not None
    assert "Every day I" in body.word_bank_cues
    assert "base form" not in body.word_bank_cues
    assert body.feedback_note is not None and "5 palavras" in body.feedback_note
