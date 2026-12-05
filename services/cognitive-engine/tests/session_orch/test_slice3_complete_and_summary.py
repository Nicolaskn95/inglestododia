"""Offline FastAPI contract tests for Slice 3: Interactive 2-step Feedback, Complete & Summary."""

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
from features.feedback_loop.schemas import AllowedHintType, ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from tests.conftest import (
    FrozenClock,
    LeakingGeminiStub,
    build_valid_wav_bytes,
    make_unit_basis_vector,
)


async def test_feedback_attempt_json_and_audio_flow(
    api_client: AsyncClient,
    gemini_stub: LeakingGeminiStub,
) -> None:
    """POST /api/v1/feedback/{id}/attempt handles Stage 1->2->Verified JSON + multipart audio."""
    gemini_stub._production_analysis_queue.extend(
        [
            GeminiProductionAnalysis(
                transcript="Yesterday I go to the deployment review with my squad.",
                asr_confidence=0.95,
                hesitation_ratio=0.04,
                fluency_summary="Clear articulation.",
                interlocutor_followup="What changed after the review?",
                detected_errors=[
                    GeminiDetectedErrorItem(
                        original_span="Yesterday I go to the deployment review",
                        target_correction="Yesterday I went to the deployment review",
                        error_category=ErrorCategory.VERB_TENSE,
                        salience_level=SalienceLevel.SALIENT,
                        hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                        hint_prompt="Check the tense marker before the verb in your sentence.",
                        contrastive_explanation=(
                            "Completed past events anchored by 'yesterday' require "
                            "past simple 'went'."
                        ),
                        normalized_pattern="yesterday i go",
                        abstract_rule="simple past for completed past event",
                        severity="global",
                    )
                ],
                detected_chunks=[],
            ),
            # Second production turn call is ignored unless needed; multipart audio attempt uses it!
            GeminiProductionAnalysis(
                transcript="Yesterday she bought fresh coffee before our standup.",
                asr_confidence=0.96,
                hesitation_ratio=0.02,
                fluency_summary="Natural rhythm.",
                interlocutor_followup="Good flow.",
                detected_errors=[],
                detected_chunks=[],
            ),
        ]
    )

    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "writing",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    turn_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        json={
            "submission_text": "Yesterday I go to the deployment review with my squad.",
            "response_latency_ms": 900,
            "edit_backtrack_count": 0,
        },
    )
    assert turn_resp.status_code == 200
    pending = turn_resp.json()["pending_error_nodes"]
    assert len(pending) == 1
    error_node_id = pending[0]["error_node_id"]
    assert "target_correction" not in pending[0]

    # GET /sessions/{id} also hydrates pending Stage 1 ErrorNodes safely without Stage 1 leak
    hydrated_resp = await api_client.get(f"/api/v1/sessions/{session_id}")
    assert hydrated_resp.status_code == 200
    hydrated_nodes = hydrated_resp.json()["pending_error_nodes"]
    assert len(hydrated_nodes) == 1
    assert hydrated_nodes[0]["error_node_id"] == error_node_id
    assert "target_correction" not in hydrated_nodes[0]

    # Queue verification outcomes (v2 graduated hints, max_hint_rounds=2):
    # Attempt 1 fails -> hint round 2 (still no target_correction)
    # Attempt 2 fails on the last hint round -> unlocks Stage 2 recast_shown
    # Attempt 2 uses verbatim recast copy -> rejected with HTTP 422
    # Attempt 3 multipart audio passes with novel sentence -> reformulation_verified
    gemini_stub._verification_queue.extend(
        [
            AttemptVerificationResult(
                target_structure_fixed=False,
                meaning_coherent=True,
                feedback_note="Still base present.",
            ),
            AttemptVerificationResult(
                target_structure_fixed=False,
                meaning_coherent=True,
                feedback_note="Still base present after the second hint.",
            ),
            AttemptVerificationResult(
                target_structure_fixed=True,
                meaning_coherent=True,
                feedback_note="Novel original sentence verified.",
            ),
        ]
    )

    round1_resp = await api_client.post(
        f"/api/v1/feedback/{error_node_id}/attempt",
        json={
            "submission": "Yesterday I goes to the deployment review with my squad.",
            "modality": "writing",
            "response_latency_ms": 1200,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 1,
        },
    )
    assert round1_resp.status_code == 200
    round2 = round1_resp.json()
    assert round2["stage"] == "stage_1_prompt"
    assert round2["hint_round"] == 2
    assert "target_correction" not in round2

    attempt1_resp = await api_client.post(
        f"/api/v1/feedback/{error_node_id}/attempt",
        json={
            "submission": "Yesterday I going to the deployment review with my squad.",
            "modality": "writing",
            "response_latency_ms": 1200,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 1,
        },
    )
    assert attempt1_resp.status_code == 200
    stage2 = attempt1_resp.json()
    assert stage2["stage"] == "stage_2_recast"
    assert stage2["feedback_state"] == "recast_shown"
    assert stage2["attempt_count"] == 2
    assert stage2["target_correction"] == "Yesterday I went to the deployment review"
    assert stage2["requires_original_sentence"] is True

    # Copying target_correction verbatim keeps recast_shown active without resolving
    copy_resp = await api_client.post(
        f"/api/v1/feedback/{error_node_id}/attempt",
        json={
            "submission": "Yesterday I went to the deployment review",
            "modality": "writing",
            "response_latency_ms": 700,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 0,
        },
    )
    assert copy_resp.status_code == 200
    copy_body = copy_resp.json()
    assert copy_body["stage"] == "stage_2_recast"
    assert copy_body["feedback_state"] == "recast_shown"
    assert copy_body["attempt_count"] == 3
    assert copy_body["requires_original_sentence"] is True

    # Empty multipart audio upload must be rejected with 422
    empty_audio_resp = await api_client.post(
        f"/api/v1/feedback/{error_node_id}/attempt",
        files={"audio": ("empty.wav", b"", "audio/wav")},
        data={"response_latency_ms": "800"},
    )
    assert empty_audio_resp.status_code == 422

    # Valid multipart audio upload transcribes via GeminiPort & verifies Stage 2 reformulation
    wav_bytes = build_valid_wav_bytes()
    audio_resp = await api_client.post(
        f"/api/v1/feedback/{error_node_id}/attempt",
        files={"audio": ("reformulation.wav", wav_bytes, "audio/wav")},
        data={"response_latency_ms": "850"},
    )
    assert audio_resp.status_code == 200
    verified = audio_resp.json()
    assert verified["stage"] == "verified"
    assert verified["feedback_state"] == "reformulation_verified"
    assert verified["self_repaired"] is False
    assert verified["fsrs_rating_applied"] == 1


async def test_complete_session_runs_ingestion_migrates_unit_and_is_idempotent_on_summary(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """POST /complete builds (a)/(b)/(c) diagnostic summary and persists idempotent GET /summary."""
    user_id = test_settings.default_user_id
    now_utc = frozen_clock.now_utc()

    # Seed a due declarative lexical chunk near the threshold (stability 20.5, 0 lapses)
    # plus another future item due tomorrow so tomorrows_fsrs_plan is populated.
    near_proc_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ACTIVE_CHUNK,
        cefr_band="B2",
        origin_mode="interview_prep",
        canonical_text="benchmark latency bottlenecks",
        syntactic_frame="benchmark + noun phrase",
        user_anchor_sentence="We should benchmark latency bottlenecks before scaling horizontally.",
        salience_level=SalienceLevel.SALIENT,
        noticed=True,
        spontaneous_fr_successes=1,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc - timedelta(days=5),
            stability=20.5,
            difficulty=4.0,
            reps=3,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=20),
            target_reached=False,
        ),
        embedding_text="chunk: benchmark latency bottlenecks",
        embedding=make_unit_basis_vector(7),
        created_at=now_utc - timedelta(days=25),
        updated_at=now_utc - timedelta(days=20),
    )
    tomorrow_unit = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ERROR_NODE,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="arrive at the office",
        original_span="arrive to the office",
        target_correction="arrive at the office",
        abstract_rule="arrive at + small place",
        contrastive_explanation="Use 'arrive at' rather than 'arrive to'.",
        error_category=ErrorCategory.PREPOSITION,
        salience_level=SalienceLevel.BOUND,
        noticed=True,
        feedback_state=FeedbackState.REFORMULATION_VERIFIED,
        attempt_count=2,
        memory_stage=MemoryStage.DECLARATIVE,
        fsrs=FSRSCardState(
            due_at=now_utc + timedelta(hours=18),
            stability=3.0,
            difficulty=5.5,
            reps=1,
            lapses=0,
            fsrs_state=2,
            last_review_at=now_utc - timedelta(days=1),
            target_reached=False,
        ),
        embedding_text="[preposition] arrive at the office",
        embedding=make_unit_basis_vector(8),
        created_at=now_utc - timedelta(days=2),
        updated_at=now_utc - timedelta(days=1),
    )
    await rag_repo.upsert_learning_unit(near_proc_unit)
    await rag_repo.upsert_learning_unit(tomorrow_unit)

    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 15,
            "session_mode": "interview_prep",
            "session_track": "tech_interview",
            "modality": "writing",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    # Calling GET /summary before completion returns 422 InvalidStateTransition
    premature_summary = await api_client.get(f"/api/v1/sessions/{session_id}/summary")
    assert premature_summary.status_code == 422

    # Block 1 warmup submission crosses stability >= 21.0 with 0 lapses -> procedural!
    gemini_stub._verification_queue.append(
        AttemptVerificationResult(
            target_structure_fixed=True,
            meaning_coherent=True,
            feedback_note="Clean retrieval of chunk.",
        )
    )
    warmup_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/warmup/{near_proc_unit.unit_id}/submit",
        json={
            "submission_text": (
                "Before changing instance tiers we must benchmark latency bottlenecks carefully."
            ),
            "modality": "writing",
            "response_latency_ms": 950,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 0,
            "hint_used": False,
        },
    )
    assert warmup_resp.status_code == 200
    assert warmup_resp.json()["new_memory_stage"] == "procedural"
    assert warmup_resp.json()["new_stability_days"] >= 21.0

    # Block 2 production turn (>100 words, 1 detected collocation chunk + 1 error)
    long_writing = (
        "When we redesigned our distributed payment gateway last quarter, we had to weigh the "
        "trade-offs between strict synchronous serialization and eventual consistency across "
        "regional clusters. Yesterday I go through our incident postmortem logs with the "
        "reliability team to audit tail latency during peak checkout bursts. Because read-through "
        "caching reduced database lock contention by over forty percent, the engineering directors "
        "approved the phased multi-region rollout immediately after reviewing our capacity "
        "benchmarks and automated rollback thresholds across every replica shard."
    )
    gemini_stub._production_analysis_queue.append(
        GeminiProductionAnalysis(
            transcript=long_writing,
            asr_confidence=1.0,
            hesitation_ratio=0.01,
            fluency_summary="Strong written coherence.",
            interlocutor_followup="How did you validate rollback safety under write contention?",
            detected_errors=[
                GeminiDetectedErrorItem(
                    original_span="Yesterday I go through our incident postmortem",
                    target_correction="Yesterday I went through our incident postmortem",
                    error_category=ErrorCategory.VERB_TENSE,
                    salience_level=SalienceLevel.SALIENT,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt="Review the verb tense paired with 'Yesterday' in sentence two.",
                    contrastive_explanation="Past marker 'yesterday' calls for past simple 'went'.",
                    normalized_pattern="yesterday i go",
                    abstract_rule="simple past with yesterday",
                    severity="global",
                )
            ],
            detected_chunks=[
                GeminiDetectedChunkItem(
                    canonical_text="phased multi-region rollout",
                    syntactic_frame="phased + multi-region + rollout",
                    user_anchor_sentence=(
                        "The engineering directors approved the phased multi-region rollout "
                        "immediately."
                    ),
                    cefr_band="C1",
                )
            ],
        )
    )
    prod_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        json={
            "submission_text": long_writing,
            "response_latency_ms": 1100,
            "edit_backtrack_count": 1,
        },
    )
    assert prod_resp.status_code == 200
    err_id = prod_resp.json()["pending_error_nodes"][0]["error_node_id"]

    # Resolve ErrorNode in Stage 1 via self-repair
    gemini_stub._verification_queue.append(
        AttemptVerificationResult(
            target_structure_fixed=True,
            meaning_coherent=True,
            feedback_note="Self-repaired!",
        )
    )
    fb_resp = await api_client.post(
        f"/api/v1/feedback/{err_id}/attempt",
        json={
            "submission": (
                "Yesterday I went through our incident postmortem logs with the reliability team."
            ),
            "modality": "writing",
            "response_latency_ms": 800,
            "hesitation_ratio": 0.0,
            "edit_backtrack_count": 0,
        },
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["stage"] == "verified"

    # Complete session normally
    complete_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/complete",
        json={"force_early_exit": False},
    )
    assert complete_resp.status_code == 200
    summary = complete_resp.json()

    assert summary["status"] == "completed"
    assert summary["word_count"] >= 70
    assert summary["xp_earned_session"] > 0
    assert summary["gamification"]["completed_today"] is True
    assert summary["gamification"]["current_streak_days"] == 1

    # (a) Procedural migration
    migrated_ids = [UUID(item["unit_id"]) for item in summary["migrated_to_procedural"]]
    assert near_proc_unit.unit_id in migrated_ids
    for item in summary["migrated_to_procedural"]:
        assert item["stability_days"] >= 21.0
        assert item["lapses"] == 0

    # (b) 1..3 improvement points
    points = summary["top_improvement_points"]
    assert 1 <= len(points) <= 3
    for pt in points:
        assert pt["dimension"] in {"grammar", "collocation", "fluency_hesitation"}

    # (c) Tomorrow's FSRS review plan
    plan = summary["tomorrows_fsrs_plan"]
    assert plan["due_tomorrow_count"] >= 1
    assert any(item["unit_id"] == str(tomorrow_unit.unit_id) for item in plan["priority_items"])

    # Ingestion report persisted episodic summary & active chunk
    assert summary["ingestion_report"]["abandoned"] is False
    assert summary["ingestion_report"]["episodic_summary_saved"] is True
    assert summary["ingestion_report"]["active_chunks_created"] >= 1

    # Calling /summary and re-calling /complete must be strictly idempotent on XP
    summary_get_resp = await api_client.get(f"/api/v1/sessions/{session_id}/summary")
    assert summary_get_resp.status_code == 200
    assert summary_get_resp.json()["xp_earned_session"] == summary["xp_earned_session"]

    second_complete_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/complete",
        json={"force_early_exit": False},
    )
    assert second_complete_resp.status_code == 200
    second_total_xp = second_complete_resp.json()["gamification"]["total_xp"]
    assert second_total_xp == summary["gamification"]["total_xp"]


async def test_early_exit_counts_without_friction_and_never_leaks_stage1_target(
    api_client: AsyncClient,
    gemini_stub: LeakingGeminiStub,
) -> None:
    """v2 (p11): leaving early is not abandonment — practice counts, no friction, no leak."""
    session_resp = await api_client.post(
        "/api/v1/sessions",
        json={
            "duration_minutes": 10,
            "session_mode": "daily_learning",
            "session_track": "free_topic",
            "custom_topic": "Asynchronous worker queues",
            "modality": "writing",
        },
    )
    assert session_resp.status_code == 201
    session_id = session_resp.json()["session_id"]

    # Short turn creates a Stage 1 ErrorNode, but user abandons before solving Block 3
    gemini_stub._production_analysis_queue.append(
        GeminiProductionAnalysis(
            transcript="We discuss about queue retries today.",
            asr_confidence=1.0,
            hesitation_ratio=0.1,
            fluency_summary="Short fragment.",
            interlocutor_followup="Can you elaborate?",
            detected_errors=[
                GeminiDetectedErrorItem(
                    original_span="discuss about queue",
                    target_correction="FORBIDDEN_SECRET_TARGET_DISCUSS_QUEUE",
                    error_category=ErrorCategory.PREPOSITION,
                    salience_level=SalienceLevel.BOUND,
                    hint_type=AllowedHintType.ELICITATION,
                    hint_prompt="Does 'discuss' require a preposition before its direct object?",
                    contrastive_explanation="'Discuss' takes a direct object without 'about'.",
                    normalized_pattern="discuss about",
                    abstract_rule="discuss + direct object",
                    severity="morphosyntactic",
                )
            ],
            detected_chunks=[],
        )
    )
    await api_client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        json={
            "submission_text": "We discuss about queue retries today.",
            "response_latency_ms": 2000,
            "edit_backtrack_count": 0,
        },
    )

    abort_resp = await api_client.post(
        f"/api/v1/sessions/{session_id}/complete",
        json={"force_early_exit": True},
    )
    assert abort_resp.status_code == 200
    summary = abort_resp.json()

    assert summary["status"] == "completed"
    assert summary["ingestion_report"]["abandoned"] is False
    assert summary["ingestion_report"]["friction_event_recorded"] is False
    assert summary["ingestion_report"]["episodic_summary_saved"] is True

    # Stage 1 target_correction must NEVER leak in top_improvement_points if not resolved/recast!
    for point in summary["top_improvement_points"]:
        assert point.get("target_form") is None
        assert "FORBIDDEN_SECRET_TARGET_DISCUSS_QUEUE" not in point["detail"]
