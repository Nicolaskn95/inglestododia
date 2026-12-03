"""Deterministic tests for atomic ingestion anti-pollution and vector deduplication (Caso 6)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from core.embeddings import cosine_similarity
from core.exceptions import VectorPollutionError
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.memory_rag.ingestion import AtomicIngestionPipeline, is_mechanical_qwerty_typo
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import (
    IngestionCandidateError,
    SessionEndPayload,
    UnitType,
)
from tests.conftest import DeterministicEmbeddingStub, FrozenClock


async def test_atomic_ingestion_anti_pollution_and_vector_deduplication(
    rag_repo: InMemoryMemoryRAGRepository,
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 6 — Anti-pollution reject, noise filter + 3/session cap, 0.95 dedup, abandonment."""
    clock = FrozenClock(datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC))
    embedding_stub = DeterministicEmbeddingStub()
    pipeline = AtomicIngestionPipeline(
        repository=rag_repo,
        embedding_provider=embedding_stub,
        clock=clock,
        scheduler=fsrs_adapter,
    )
    user_id = uuid4()

    # 1. Anti-pollution reject: raw_transcript or >150-token payload raises VectorPollutionError
    with pytest.raises(VectorPollutionError):
        await rag_repo.upsert(
            {
                "unit_type": "raw_transcript",
                "user_id": str(user_id),
                "canonical_text": "Full unsegmented transcript text",
            }
        )

    bloated_payload = " ".join(f"word{i}" for i in range(400))
    with pytest.raises(VectorPollutionError):
        await rag_repo.upsert(
            {
                "unit_type": "error_node",
                "user_id": str(user_id),
                "canonical_text": bloated_payload,
                "original_span": "Yesterday I go",
                "target_correction": "Yesterday I went",
                "error_category": ErrorCategory.VERB_TENSE.value,
            }
        )

    # 2. Submit 3 noise items + 5 real morphosyntactic/global errors -> only top 3 persisted
    assert is_mechanical_qwerty_typo("teh", "the") is True

    # Register orthogonal unit vectors for the 5 real candidate errors
    vec_err_1 = embedding_stub.register_orthogonal_pattern("yesterday i go")
    embedding_stub.register_orthogonal_pattern("responsible of the database")
    embedding_stub.register_orthogonal_pattern("make a meeting with infra")
    embedding_stub.register_orthogonal_pattern("if i would know the root cause")
    embedding_stub.register_orthogonal_pattern("she deploy every friday")

    session_1_id = uuid4()
    payload_1 = SessionEndPayload(
        session_id=session_1_id,
        user_id=user_id,
        modality="speaking",
        session_mode="interview_prep",
        session_track="tech_interview",
        topic_tags=["architecture", "microservices"],
        audio_duration_sec=120.0,
        word_count=180,
        raw_transcript="Raw speaking session transcript kept strictly outside vector index.",
        user_cefr_band="B2",
        candidate_errors=[
            # Noise 1: mechanical QWERTY typo
            IngestionCandidateError(
                original_span="teh",
                target_correction="the",
                error_category=ErrorCategory.ARTICLE_DETERMINER,
                severity="morphosyntactic",
            ),
            # Noise 2: online self-correction (competence present)
            IngestionCandidateError(
                original_span="Yesterday I go— I went home",
                target_correction="Yesterday I went home",
                error_category=ErrorCategory.VERB_TENSE,
                online_self_corrected=True,
                severity="global",
            ),
            # Noise 3: low ASR confidence (< 0.70)
            IngestionCandidateError(
                original_span="we scales the cluster",
                target_correction="we scaled the cluster",
                error_category=ErrorCategory.VERB_TENSE,
                asr_confidence=0.55,
                severity="global",
            ),
            # Real Error 1 (global, highest priority)
            IngestionCandidateError(
                original_span="Yesterday I go to the deployment review",
                target_correction="Yesterday I went to the deployment review",
                error_category=ErrorCategory.VERB_TENSE,
                normalized_pattern="yesterday i go",
                abstract_rule="simple past for completed past event",
                severity="global",
                is_recurring=True,
                context_example="Yesterday I go to the deployment review with the SRE team.",
            ),
            # Real Error 2 (global, high priority)
            IngestionCandidateError(
                original_span="I am responsible of the database migration",
                target_correction="I am responsible for the database migration",
                error_category=ErrorCategory.PREPOSITION,
                normalized_pattern="responsible of the database",
                abstract_rule="adjective responsible + for",
                severity="global",
                is_recurring=False,
                context_example="I am responsible of the database migration this quarter.",
            ),
            # Real Error 3 (morphosyntactic + recurring -> 3rd slot)
            IngestionCandidateError(
                original_span="We decided to make a meeting with infra",
                target_correction="We decided to schedule a meeting with infra",
                error_category=ErrorCategory.LEXICAL_COLLOCATION,
                normalized_pattern="make a meeting with infra",
                abstract_rule="schedule/hold a meeting",
                severity="morphosyntactic",
                is_recurring=True,
                context_example="We decided to make a meeting with infra before launch.",
            ),
            # Real Error 4 (morphosyntactic, non-recurring -> exceeds 3/session cap)
            IngestionCandidateError(
                original_span="If I would know the root cause, I would fix it",
                target_correction="If I knew the root cause, I would fix it",
                error_category=ErrorCategory.CONDITIONAL_MODALITY,
                normalized_pattern="if i would know the root cause",
                abstract_rule="second conditional past simple in if-clause",
                severity="morphosyntactic",
                is_recurring=False,
            ),
            # Real Error 5 (morphosyntactic, non-recurring -> exceeds 3/session cap)
            IngestionCandidateError(
                original_span="She deploy every Friday afternoon",
                target_correction="She deploys every Friday afternoon",
                error_category=ErrorCategory.SUBJECT_VERB_AGREEMENT,
                normalized_pattern="she deploy every friday",
                abstract_rule="third-person singular -s",
                severity="morphosyntactic",
                is_recurring=False,
            ),
        ],
    )

    report_1 = await pipeline.ingest_session(payload_1)
    assert report_1.abandoned is False
    assert report_1.error_nodes_created == 3
    assert report_1.error_nodes_merged == 0
    assert report_1.online_self_repairs_counted == 1
    assert report_1.episodic_summary_saved is True
    assert "mechanical_qwerty_typo" in report_1.discard_reasons
    assert "online_self_corrected" in report_1.discard_reasons
    assert "low_asr_confidence" in report_1.discard_reasons

    persisted_errors = await rag_repo.list_learning_units(user_id, unit_type=UnitType.ERROR_NODE)
    assert len(persisted_errors) == 3
    persisted_categories = {u.error_category for u in persisted_errors}
    assert persisted_categories == {
        ErrorCategory.VERB_TENSE,
        ErrorCategory.PREPOSITION,
        ErrorCategory.LEXICAL_COLLOCATION,
    }
    # Raw transcript is segregated outside learning_units
    assert len(rag_repo.raw_transcripts) == 1

    # 3. Re-ingest semantically equivalent error (exact cosine == 0.95, same error_category)
    verb_tense_node = next(
        u for u in persisted_errors if u.error_category == ErrorCategory.VERB_TENSE
    )
    assert verb_tense_node.occurrence_count == 1
    # Move existing unit away from DETECTED to prove merge reopens feedback_state -> detected
    await rag_repo.update_learning_unit(
        verb_tense_node.model_copy(
            update={
                "feedback_state": FeedbackState.REFORMULATION_VERIFIED,
                "attempt_count": 2,
                "recast_shown": True,
            }
        )
    )

    vec_equiv = embedding_stub.register_with_cosine_pattern(
        "last week i go",
        reference_vec=vec_err_1,
        target_cosine=0.95,
    )
    assert cosine_similarity(vec_err_1, vec_equiv) == pytest.approx(0.95, abs=1e-6)

    session_2_id = uuid4()
    payload_2 = SessionEndPayload(
        session_id=session_2_id,
        user_id=user_id,
        modality="speaking",
        session_mode="daily_learning",
        session_track="free_topic",
        topic_tags=["travel"],
        audio_duration_sec=95.0,
        word_count=140,
        user_cefr_band="B2",
        candidate_errors=[
            IngestionCandidateError(
                original_span="Last week I go to the conference",
                target_correction="Last week I went to the conference",
                error_category=ErrorCategory.VERB_TENSE,
                normalized_pattern="last week i go",
                abstract_rule="simple past for completed past event",
                severity="global",
                context_example="Last week I go to the conference in Lisbon.",
            )
        ],
    )

    report_2 = await pipeline.ingest_session(payload_2)
    assert report_2.error_nodes_merged == 1
    assert report_2.error_nodes_created == 0

    after_dedup = await rag_repo.list_learning_units(user_id, unit_type=UnitType.ERROR_NODE)
    assert len(after_dedup) == 3  # Document count remained constant
    merged_node = await rag_repo.get_learning_unit(user_id, verb_tense_node.unit_id)
    assert merged_node is not None
    assert merged_node.occurrence_count == 2
    assert merged_node.feedback_state == FeedbackState.DETECTED
    assert merged_node.attempt_count == 0
    assert merged_node.recast_shown is False
    assert len(merged_node.context_examples) == 2

    # 4. Abandoned session (< 60s speaking) -> 0 EpisodicSummary inserted, 1 friction event created
    summaries_before = await rag_repo.list_recent_episodic_summaries(user_id=user_id, limit=20)
    abandoned_session_id = uuid4()
    abandoned_payload = SessionEndPayload(
        session_id=abandoned_session_id,
        user_id=user_id,
        modality="speaking",
        session_mode="daily_learning",
        session_track="curated_topics",
        audio_duration_sec=35.0,
        word_count=0,
    )

    report_abandoned = await pipeline.ingest_session(abandoned_payload)
    assert report_abandoned.abandoned is True
    assert report_abandoned.episodic_summary_saved is False
    assert report_abandoned.friction_event_recorded is True

    summaries_after = await rag_repo.list_recent_episodic_summaries(user_id=user_id, limit=20)
    assert len(summaries_after) == len(summaries_before)
    assert all(s.session_id != abandoned_session_id for s in summaries_after)
    assert len(rag_repo.friction_events) == 1
    assert rag_repo.friction_events[0].session_id == abandoned_session_id
    assert rag_repo.friction_events[0].reason == "abandoned_below_threshold"
