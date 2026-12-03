"""HTTP contract tests for Schmidt Noticing 120-second confirmation window (§3.3)."""

from __future__ import annotations

from datetime import timedelta
from uuid import uuid4

from httpx import AsyncClient

from core.config import Settings
from features.fsrs_scheduler.schemas import FSRSCardState
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import (
    LearningUnitDocument,
    NoticingSpanRecord,
    SalienceLevel,
    UnitType,
)
from tests.conftest import FrozenClock, make_unit_basis_vector


async def test_noticing_confirm_within_120s_enables_fsrs_and_rejects_expired(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """Confirming within 120s enables FSRS eligibility; confirming at +121s fails with 422."""
    user_id = test_settings.default_user_id
    t0 = frozen_clock.now_utc()

    # 1. Persist an unnoticed unit linked to a presented NoticingSpanRecord
    unit_1 = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ACTIVE_CHUNK,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="who'd planned ahead",
        syntactic_frame="who'd + past participle",
        salience_level=SalienceLevel.CONTRACTED,
        noticed=False,
        fsrs=FSRSCardState(due_at=t0),
        embedding_text="[contraction] who'd planned ahead -> who had planned ahead",
        embedding=make_unit_basis_vector(21),
        created_at=t0,
        updated_at=t0,
    )
    await rag_repo.upsert_learning_unit(unit_1)

    span_1 = NoticingSpanRecord(
        span_id=uuid4(),
        user_id=user_id,
        unit_id=unit_1.unit_id,
        session_id=uuid4(),
        surface_text="who'd",
        structural_tag="[contraction: who'd]",
        presented_at=t0,
    )
    await rag_repo.save_noticing_span(span_1)

    # Confirm inside the 120s window (+60s)
    frozen_clock.advance(timedelta(seconds=60))
    resp_ok = await api_client.post(
        f"/api/v1/noticing/{span_1.span_id}/confirm",
        json={"user_response": "who'd stands for who had before the past participle."},
    )
    assert resp_ok.status_code == 200
    body_ok = resp_ok.json()
    assert body_ok["span_id"] == str(span_1.span_id)
    assert body_ok["unit_id"] == str(unit_1.unit_id)
    assert body_ok["noticed"] is True
    assert body_ok["fsrs_eligible"] is True

    persisted_unit_1 = await rag_repo.get_learning_unit(user_id, unit_1.unit_id)
    assert persisted_unit_1 is not None
    assert persisted_unit_1.noticed is True

    persisted_span_1 = await rag_repo.get_noticing_span(user_id, span_1.span_id)
    assert persisted_span_1 is not None
    assert persisted_span_1.confirmed is True
    assert persisted_span_1.confirmed_at == frozen_clock.now_utc()

    # 2. Create a 2nd span, advance clock beyond 120s (+121s), and verify HTTP 422 rejection
    t1 = frozen_clock.now_utc()
    unit_2 = LearningUnitDocument(
        user_id=user_id,
        unit_type=UnitType.ACTIVE_CHUNK,
        cefr_band="B2",
        origin_mode="daily_learning",
        canonical_text="you've built reliable habits",
        syntactic_frame="you've + past participle",
        salience_level=SalienceLevel.CONTRACTED,
        noticed=False,
        fsrs=FSRSCardState(due_at=t1),
        embedding_text="[contraction] you've built -> present perfect contraction",
        embedding=make_unit_basis_vector(22),
        created_at=t1,
        updated_at=t1,
    )
    await rag_repo.upsert_learning_unit(unit_2)

    span_2 = NoticingSpanRecord(
        span_id=uuid4(),
        user_id=user_id,
        unit_id=unit_2.unit_id,
        session_id=uuid4(),
        surface_text="you've",
        structural_tag="[have + past participle]",
        presented_at=t1,
    )
    await rag_repo.save_noticing_span(span_2)

    frozen_clock.advance(timedelta(seconds=121))
    resp_expired = await api_client.post(
        f"/api/v1/noticing/{span_2.span_id}/confirm",
        json={"user_response": "you've is a present perfect contraction."},
    )
    assert resp_expired.status_code == 422
    assert resp_expired.json()["error"]["code"] == "NOTICING_WINDOW_EXPIRED"

    persisted_unit_2 = await rag_repo.get_learning_unit(user_id, unit_2.unit_id)
    assert persisted_unit_2 is not None
    assert persisted_unit_2.noticed is False


async def test_scenario_noticing_activates_on_block2_entry_idempotently(
    api_client: AsyncClient,
    frozen_clock: FrozenClock,
) -> None:
    """Scenario spans stay unstarted during Block 1, start 120s clock once on /activate."""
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
    sess_body = session_resp.json()
    session_id = sess_body["session_id"]
    spans = sess_body["production_scenario"]["noticing_annotations"]["spans"]
    assert len(spans) >= 1
    first_span_id = spans[0]["span_id"]

    # Simulate spending 5 minutes in Block 1 (300s) before ever seeing Block 2
    frozen_clock.advance(timedelta(seconds=300))

    # Entering Block 2 calls POST /noticing/session/{id}/activate -> starts 120s window ONCE
    act_1 = await api_client.post(f"/api/v1/noticing/session/{session_id}/activate")
    assert act_1.status_code == 200
    assert act_1.json()["remaining_seconds_by_span"][first_span_id] == 120

    # Advance 60s inside Block 2; calling /activate again does NOT reset the clock
    frozen_clock.advance(timedelta(seconds=60))
    act_2 = await api_client.post(f"/api/v1/noticing/session/{session_id}/activate")
    assert act_2.status_code == 200
    assert act_2.json()["remaining_seconds_by_span"][first_span_id] == 60

    # Confirming within the synchronized 120s window succeeds cleanly (200)
    confirm_ok = await api_client.post(
        f"/api/v1/noticing/{first_span_id}/confirm",
        json={"user_response": "responsible for planning deliverables cleanly"},
    )
    assert confirm_ok.status_code == 200
    assert confirm_ok.json()["noticed"] is True

    # Verify strict 120s expiration still holds if a second span waits >120s after activation
    if len(spans) >= 2:
        second_span_id = spans[1]["span_id"]
        frozen_clock.advance(timedelta(seconds=65))
        confirm_late = await api_client.post(
            f"/api/v1/noticing/{second_span_id}/confirm",
            json={"user_response": "schedule a meeting ahead of launch"},
        )
        assert confirm_late.status_code == 422
        assert confirm_late.json()["error"]["code"] == "NOTICING_WINDOW_EXPIRED"
