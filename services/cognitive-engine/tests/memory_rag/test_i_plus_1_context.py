"""Deterministic tests for i+1 RAG hybrid ratio, Noticing without translation, and cosine parity."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pydantic
import pytest

from core.indexes import vector_score_to_cosine
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.memory_rag.noticing_engine import NoticingEngine, count_tokens
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import (
    HighlightStyle,
    LearningUnitDocument,
    NoticingAnnotationBatch,
    NoticingSpan,
    SalienceLevel,
    UnitType,
)
from tests.conftest import make_unit_basis_vector


async def test_rag_i_plus_1_hybrid_ratio_and_noticing_without_translation(
    rag_repo: InMemoryMemoryRAGRepository,
    fsrs_adapter: PyFSRSSchedulerAdapter,
) -> None:
    """Caso 5 — Exact 17:3 (normal) & 18:2 (downshift) i+1 ratio + zero-L1 Noticing guardrails."""
    user_id = uuid4()
    now_utc = datetime(2026, 12, 2, 12, 0, 0, tzinfo=UTC)
    topic_embedding = make_unit_basis_vector(0)

    # 1. Populate 25 consolidated units (retrievability >= 0.90, noticed=True)
    for idx in range(25):
        unit = LearningUnitDocument(
            user_id=user_id,
            unit_type=UnitType.ACTIVE_CHUNK,
            cefr_band="B2",
            origin_mode="daily_learning",
            canonical_text=f"consolidated chunk {idx}",
            syntactic_frame=f"[frame {idx}]",
            user_anchor_sentence=(
                f"I reliably use consolidated chunk {idx} during daily engineering reviews."
            ),
            salience_level=SalienceLevel.SALIENT,
            noticed=True,
            memory_stage=MemoryStage.PROCEDURAL,
            fsrs=FSRSCardState(
                due_at=now_utc + timedelta(days=25),
                stability=30.0 + idx,
                difficulty=4.0,
                reps=4,
                lapses=0,
                fsrs_state=2,
                last_review_at=now_utc - timedelta(hours=2),
                target_reached=False,
            ),
            embedding_text=f"[chunk:B2] consolidated chunk {idx}",
            embedding=make_unit_basis_vector(idx + 1),
            created_at=now_utc - timedelta(days=30),
            updated_at=now_utc - timedelta(hours=2),
        )
        await rag_repo.upsert_learning_unit(unit)

    # 2. Populate 6 active ErrorNodes (R < 0.90, noticed=True) across 4 distinct categories
    active_categories = [
        ErrorCategory.VERB_TENSE,
        ErrorCategory.PREPOSITION,
        ErrorCategory.LEXICAL_COLLOCATION,
        ErrorCategory.CONDITIONAL_MODALITY,
        ErrorCategory.VERB_TENSE,
        ErrorCategory.PREPOSITION,
    ]
    for idx, category in enumerate(active_categories):
        error_node = LearningUnitDocument(
            user_id=user_id,
            unit_type=UnitType.ERROR_NODE,
            cefr_band="B2",
            origin_mode="daily_learning",
            canonical_text=f"active gap {idx}",
            original_span=f"erroneous span {idx}",
            target_correction=f"corrected span {idx}",
            abstract_rule=f"rule {category.value}",
            contrastive_explanation="Apply the accurate English morphosyntactic form.",
            error_category=category,
            salience_level=SalienceLevel.SALIENT,
            noticed=True,
            feedback_state=FeedbackState.DETECTED,
            memory_stage=MemoryStage.DECLARATIVE,
            fsrs=FSRSCardState(
                due_at=now_utc - timedelta(days=5),
                stability=3.0,
                difficulty=6.5 + (idx * 0.2),
                reps=1,
                lapses=0,
                fsrs_state=2,
                last_review_at=now_utc - timedelta(days=10),
                target_reached=False,
            ),
            embedding_text=f"[{category.value}] gap: active gap {idx}",
            embedding=make_unit_basis_vector(100 + idx),
            created_at=now_utc - timedelta(days=12),
            updated_at=now_utc - timedelta(days=10),
        )
        await rag_repo.upsert_learning_unit(error_node)

    # 3. Populate 2 unnoticed ErrorNodes (noticed=False) with max topic match to test filtering
    unnoticed_ids = set()
    for idx in range(2):
        unnoticed_node = LearningUnitDocument(
            user_id=user_id,
            unit_type=UnitType.ERROR_NODE,
            cefr_band="B2",
            origin_mode="daily_learning",
            canonical_text=f"unnoticed gap {idx}",
            original_span=f"unnoticed span {idx}",
            target_correction=f"unnoticed target {idx}",
            error_category=ErrorCategory.SYNTAX_ORDER,
            salience_level=SalienceLevel.SALIENT,
            noticed=False,
            feedback_state=FeedbackState.DETECTED,
            memory_stage=MemoryStage.DECLARATIVE,
            fsrs=FSRSCardState(
                due_at=now_utc - timedelta(days=20),
                stability=0.5,
                difficulty=10.0,
                reps=0,
                lapses=0,
                fsrs_state=0,
                last_review_at=None,
                target_reached=False,
            ),
            embedding_text=f"[syntax_order] gap: unnoticed gap {idx}",
            embedding=topic_embedding,
            created_at=now_utc - timedelta(days=1),
            updated_at=now_utc - timedelta(days=1),
        )
        unnoticed_ids.add(unnoticed_node.unit_id)
        await rag_repo.upsert_learning_unit(unnoticed_node)

    # Action A: Normal mode (85% consolidated = 17, 15% target = 3, 3 distinct categories)
    normal_bundle = await rag_repo.build_session_context(
        user_id=user_id,
        topic_embedding=topic_embedding,
        now_utc=now_utc,
        fsrs_factor=fsrs_adapter.fsrs_factor,
        fsrs_decay=fsrs_adapter.fsrs_decay,
        cefr_band="B2",
        last_session_error_rate=0.05,
        friction_events_7d=0,
    )
    assert normal_bundle.calibration_mode == "normal"
    assert len(normal_bundle.all_i_plus_1_items) == 20
    assert len(normal_bundle.consolidated_items) == 17
    assert len(normal_bundle.target_items) == 3

    for item in normal_bundle.consolidated_items:
        assert item.pool_role == "consolidated_i"
        assert item.retrievability >= 0.90
        assert item.unit.noticed is True
        assert item.unit.unit_id not in unnoticed_ids

    target_categories = set()
    for item in normal_bundle.target_items:
        assert item.pool_role == "target_i_plus_1"
        assert item.unit.unit_type == UnitType.ERROR_NODE
        assert item.retrievability < 0.90
        assert item.unit.noticed is True
        assert item.unit.unit_id not in unnoticed_ids
        assert item.unit.error_category is not None
        target_categories.add(item.unit.error_category)

    assert len(target_categories) == 3
    assert all(w.unit.unit_id not in unnoticed_ids for w in normal_bundle.watchlist_error_nodes)

    # Action B: Downshift mode (friction_events_7d=1 -> 90% consolidated = 18, 10% target = 2)
    downshift_bundle = await rag_repo.build_session_context(
        user_id=user_id,
        topic_embedding=topic_embedding,
        now_utc=now_utc,
        fsrs_factor=fsrs_adapter.fsrs_factor,
        fsrs_decay=fsrs_adapter.fsrs_decay,
        cefr_band="B2",
        last_session_error_rate=0.05,
        friction_events_7d=1,
    )
    assert downshift_bundle.calibration_mode == "downshift"
    assert len(downshift_bundle.all_i_plus_1_items) == 20
    assert len(downshift_bundle.consolidated_items) == 18
    assert len(downshift_bundle.target_items) == 2
    assert len({item.unit.error_category for item in downshift_bundle.target_items}) == 2

    # Action C: NoticingAnnotationBatch guardrails (no translation, <=15% tokens, contracted)
    with pytest.raises(pydantic.ValidationError):
        NoticingSpan.model_validate(
            {
                "start_char": 0,
                "end_char": 5,
                "surface_text": "who'd",
                "salience_level": SalienceLevel.CONTRACTED,
                "highlight_style": HighlightStyle.UNDERLINE_DOTTED_BOLD,
                "structural_tag": "[contraction]",
                "translation_pt": "quem teria",
            }
        )

    with pytest.raises(pydantic.ValidationError):
        NoticingAnnotationBatch.model_validate(
            {
                "allow_direct_translation": True,
                "max_highlighted_token_pct": 15,
                "spans": [],
            }
        )

    with pytest.raises(pydantic.ValidationError):
        NoticingAnnotationBatch.model_validate(
            {
                "allow_direct_translation": False,
                "max_highlighted_token_pct": 15,
                "spans": [],
                "translation_pt": "tradução proibida",
            }
        )

    # Build deterministic 100-token English block and test 15% highlight cap + contracted style
    full_text_100 = " ".join(f"token{i}" for i in range(100))
    assert count_tokens(full_text_100) == 100

    # 4 candidate spans: 1 contracted (5 tokens) + 3 salient (5 tokens each) = 20 tokens > 15% cap
    candidate_spans = [
        NoticingSpan(
            start_char=0,
            end_char=35,
            surface_text="who'd planned ahead before release",
            salience_level=SalienceLevel.CONTRACTED,
            # Deliberately wrong style to verify NoticingEngine forces UNDERLINE_DOTTED_BOLD
            highlight_style=HighlightStyle.PILL_OUTLINE_STRUCTURAL,
            structural_tag="[contraction: who + had/would]",
            contrastive_l2_pair="who'd -> who had vs. who would",
        ),
        NoticingSpan(
            start_char=40,
            end_char=75,
            surface_text="alpha beta gamma delta epsilon",
            salience_level=SalienceLevel.SALIENT,
            highlight_style=HighlightStyle.PILL_OUTLINE_STRUCTURAL,
            structural_tag="[chunk: sequence one]",
        ),
        NoticingSpan(
            start_char=80,
            end_char=115,
            surface_text="zeta eta theta iota kappa",
            salience_level=SalienceLevel.SALIENT,
            highlight_style=HighlightStyle.PILL_OUTLINE_STRUCTURAL,
            structural_tag="[chunk: sequence two]",
        ),
        NoticingSpan(
            start_char=120,
            end_char=155,
            surface_text="lambda mu nu xi omicron",
            salience_level=SalienceLevel.SALIENT,
            highlight_style=HighlightStyle.PILL_OUTLINE_STRUCTURAL,
            structural_tag="[chunk: sequence three]",
        ),
    ]

    noticing_engine = NoticingEngine()
    batch = noticing_engine.build_annotation_batch(full_text_100, candidate_spans)

    assert batch.allow_direct_translation is False
    assert batch.max_highlighted_token_pct == 15
    total_highlighted = sum(count_tokens(span.surface_text) for span in batch.spans)
    assert total_highlighted <= 15
    assert len(batch.spans) == 3  # 4th span (would reach 20 tokens > 15%) is dropped

    contracted_spans = [s for s in batch.spans if s.salience_level == SalienceLevel.CONTRACTED]
    assert len(contracted_spans) == 1
    assert contracted_spans[0].highlight_style == HighlightStyle.UNDERLINE_DOTTED_BOLD


@pytest.mark.parametrize(
    ("vector_search_score", "expected_cosine"),
    [
        (0.96, 0.92),  # ErrorNode dedup threshold
        (0.95, 0.90),  # ActiveChunk dedup threshold
        (0.50, 0.00),  # Orthogonal unit vectors
        (1.00, 1.00),  # Identical unit vectors
        (0.00, -1.00),  # Opposite unit vectors
    ],
)
def test_mongodb_vector_search_cosine_score_parity(
    vector_search_score: float,
    expected_cosine: float,
) -> None:
    """Verify exact inverse normalization cos(u, v) = 2.0 * vectorSearchScore - 1.0."""
    assert vector_score_to_cosine(vector_search_score) == pytest.approx(expected_cosine, abs=1e-9)
