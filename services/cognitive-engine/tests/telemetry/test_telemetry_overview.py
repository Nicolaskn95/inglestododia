"""Offline FastAPI tests for Slice 4 Cognitive Telemetry (GET /api/v1/telemetry/overview)."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from httpx import AsyncClient

from core.config import Settings
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from features.session_orch.gamification import apply_consistency_xp, build_gamification_snapshot
from tests.conftest import FrozenClock, make_unit_basis_vector


async def test_telemetry_overview_aggregates_migration_gaps_and_14d_volume(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """GET /api/v1/telemetry/overview returns migration %, ranked gaps, and 14d minutes."""
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()

    # 1. Procedural unit (migrated, target_reached=True)
    proc_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="interview_prep",
        canonical_text="discuss architecture",
        original_span="discuss about architecture",
        target_correction="discuss architecture",
        abstract_rule="discuss takes direct object without about",
        contrastive_explanation="Use 'discuss' directly without 'about'.",
        error_category=ErrorCategory.PREPOSITION,
        salience_level=SalienceLevel.BOUND,
        noticed=True,
        feedback_state=FeedbackState.RESOLVED,
        attempt_count=1,
        occurrence_count=2,
        memory_stage=MemoryStage.PROCEDURAL,
        fsrs=FSRSCardState(
            due_at=now_utc + timedelta(days=25),
            stability=24.0,
            difficulty=4.5,
            reps=4,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=2),
            target_reached=True,
        ),
        embedding_text="[preposition] gap: discuss about | anchor: discuss",
        embedding=make_unit_basis_vector(1),
        created_at=now_utc - timedelta(days=12),
        updated_at=now_utc - timedelta(days=2),
    )

    # 2. Active declarative recurring verb_tense unit within 30d (higher total occurrences)
    decl_verb = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="Yesterday I went",
        original_span="Yesterday I go",
        target_correction="Yesterday I went",
        abstract_rule="simple past for finished event",
        contrastive_explanation="Use simple past for completed events.",
        error_category=ErrorCategory.VERB_TENSE,
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        feedback_state=FeedbackState.PROMPTED_ATTEMPT_1,
        attempt_count=1,
        occurrence_count=4,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc + timedelta(days=1),
            stability=6.0,
            difficulty=7.0,
            reps=2,
            lapses=1,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=1),
            target_reached=False,
        ),
        embedding_text="[verb_tense] gap: yesterday i go | anchor: yesterday i went",
        embedding=make_unit_basis_vector(2),
        created_at=now_utc - timedelta(days=5),
        updated_at=now_utc - timedelta(days=1),
    )

    # 3. Stale ErrorNode older than 30d window -> excluded from recurring_gaps_30d
    old_article = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="a useful tool",
        original_span="an useful tool",
        target_correction="a useful tool",
        abstract_rule="use 'a' before consonant /juː/ sound",
        contrastive_explanation="Use 'a' before words starting with a /j/ glide sound.",
        error_category=ErrorCategory.ARTICLE_DETERMINER,
        salience_level=SalienceLevel.BOUND,
        noticed=True,
        feedback_state=FeedbackState.DETECTED,
        attempt_count=0,
        occurrence_count=9,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=40),
            stability=2.0,
            difficulty=5.0,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=45),
            target_reached=False,
        ),
        embedding_text="[article_determiner] an useful tool",
        embedding=make_unit_basis_vector(3),
        created_at=now_utc - timedelta(days=45),
        updated_at=now_utc - timedelta(days=45),
    )

    await rag_repo.upsert_learning_unit(proc_unit)
    await rag_repo.upsert_learning_unit(decl_verb)
    await rag_repo.upsert_learning_unit(old_article)

    # Seed gamification snapshot + two sessions (1 speaking today, 1 writing yesterday)
    snap = apply_consistency_xp(
        build_gamification_snapshot(
            None,
            now_utc=now_utc,
            user_timezone=test_settings.default_timezone,
        ),
        xp_delta=60,
        now_utc=now_utc,
        user_timezone=test_settings.default_timezone,
    )
    await rag_repo.upsert_gamification(user_id, snap.model_dump(mode="python"))

    speaking_sess_id = uuid4()
    writing_sess_id = uuid4()
    await rag_repo.save_session(
        {
            "session_id": str(speaking_sess_id),
            "user_id": str(user_id),
            "status": "completed",
            "active_block": "feedback",
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "speaking",
            "cefr_band": "B2",
            "time_allocation": {
                "duration_minutes": 15,
                "total_seconds": 900,
                "warmup_seconds": 180,
                "production_seconds": 540,
                "feedback_seconds": 180,
                "warmup_item_cap": 3,
            },
            "gamification": snap.model_dump(mode="json"),
            "production_scenario": {
                "scenario_id": str(uuid4()),
                "topic_category": "architecture",
                "topic_title": "Trade-offs",
                "context_brief": "Explain caching trade-offs.",
                "interviewer_persona": "Staff Engineer",
                "opening_prompt": "Walk me through the architecture.",
                "follow_up_prompts": [],
                "support_text": "",
                "tts_style": "professional",
                "cefr_target": "B2",
                "noticing_annotations": {
                    "allow_direct_translation": False,
                    "max_highlighted_token_pct": 15,
                    "spans": [],
                },
                "calibration_mode": "normal",
                "consolidated_count": 0,
                "target_count": 0,
                "consolidated_ratio_pct": 90,
                "target_ratio_pct": 10,
                "i_plus_1_target_ratio": 0.1,
                "target_structures": [],
            },
            "active_production_seconds": 360.0,
            "xp_earned": 55,
            "turn_count": 2,
            "completed_at": now_utc.isoformat(),
            "created_at": now_utc.isoformat(),
            "updated_at": now_utc.isoformat(),
        }
    )
    await rag_repo.save_session(
        {
            "session_id": str(writing_sess_id),
            "user_id": str(user_id),
            "status": "completed",
            "active_block": "feedback",
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
            "cefr_band": "B2",
            "time_allocation": {
                "duration_minutes": 10,
                "total_seconds": 600,
                "warmup_seconds": 120,
                "production_seconds": 360,
                "feedback_seconds": 120,
                "warmup_item_cap": 2,
            },
            "gamification": snap.model_dump(mode="json"),
            "production_scenario": {
                "scenario_id": str(uuid4()),
                "topic_category": "daily_reflection",
                "topic_title": "Remote Focus",
                "context_brief": "Reflect on deep work.",
                "interviewer_persona": "Coach",
                "opening_prompt": "How do you guard deep work hours?",
                "follow_up_prompts": [],
                "support_text": "",
                "tts_style": "neutral",
                "cefr_target": "B2",
                "noticing_annotations": {
                    "allow_direct_translation": False,
                    "max_highlighted_token_pct": 15,
                    "spans": [],
                },
                "calibration_mode": "normal",
                "consolidated_count": 0,
                "target_count": 0,
                "consolidated_ratio_pct": 90,
                "target_ratio_pct": 10,
                "i_plus_1_target_ratio": 0.1,
                "target_structures": [],
            },
            "active_production_seconds": 240.0,
            "xp_earned": 45,
            "turn_count": 1,
            "completed_at": (now_utc - timedelta(days=1)).isoformat(),
            "created_at": (now_utc - timedelta(days=1)).isoformat(),
            "updated_at": (now_utc - timedelta(days=1)).isoformat(),
        }
    )

    resp = await api_client.get("/api/v1/telemetry/overview?window_days=30")
    assert resp.status_code == 200
    body = resp.json()

    assert body["window_days"] == 30
    assert body["cefr_band"] == "B2"

    # Procedural migration over all 3 units (1 procedural / 3 total = 33%)
    migration = body["migration"]
    assert migration["total_units"] == 3
    assert migration["procedural_units_count"] == 1
    assert migration["declarative_units_count"] == 2
    assert migration["migration_rate_pct"] == 33
    assert migration["target_reached_count"] == 1

    # Recurring gaps 30d excludes the 45-day-old article gap and ranks verb_tense first
    gaps = body["recurring_gaps_30d"]
    gap_categories = [g["error_category"] for g in gaps]
    assert "article_determiner" not in gap_categories
    assert gap_categories == ["verb_tense", "preposition"]
    assert gaps[0]["occurrence_count"] == 4
    assert gaps[0]["active_count"] == 1
    assert gaps[0]["procedural_count"] == 0
    assert gaps[1]["occurrence_count"] == 2
    assert gaps[1]["active_count"] == 0
    assert gaps[1]["procedural_count"] == 1

    # Daily volume covers trailing 14 days and separates speaking vs writing minutes
    assert body["total_sessions_window"] == 2
    assert body["total_active_minutes_window"] == 10.0
    assert len(body["daily_active_minutes"]) == 14
    by_date = {d["local_date"]: d for d in body["daily_active_minutes"]}
    assert sum(d["speaking_minutes"] for d in by_date.values()) == 6.0
    assert sum(d["writing_minutes"] for d in by_date.values()) == 4.0
    assert sum(d["xp_earned"] for d in by_date.values()) == 100

    # Window validation bounds [7, 90]
    invalid_resp = await api_client.get("/api/v1/telemetry/overview?window_days=3")
    assert invalid_resp.status_code == 422
