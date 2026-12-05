"""Acceptance tests for the v2 rules of the Conceptual Domain Model (pedagogy-engine §7.5).

Casos 11–15 plus the Pressure Rehearsal, daily state and tolerant streak rules.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from httpx import AsyncClient

from core.config import Settings
from core.gemini_client import (
    AttemptVerificationResult,
    GeminiDetectedErrorItem,
    GeminiProductionAnalysis,
)
from features.feedback_loop.schemas import AllowedHintType, ErrorCategory, FeedbackState
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.session_orch.gamification import apply_consistency_xp, build_gamification_snapshot
from tests.conftest import FrozenClock, LeakingGeminiStub

SESSION_BODY: dict[str, object] = {
    "duration_minutes": 10,
    "session_mode": "daily_learning",
    "session_track": "curated_topics",
    "modality": "writing",
}


def _analysis_with_error(transcript: str, span: str, target: str) -> GeminiProductionAnalysis:
    return GeminiProductionAnalysis(
        transcript=transcript,
        asr_confidence=1.0,
        hesitation_ratio=0.0,
        fluency_summary="ok",
        interlocutor_followup="Tell me more.",
        detected_errors=[
            GeminiDetectedErrorItem(
                original_span=span,
                target_correction=target,
                error_category=ErrorCategory.VERB_TENSE,
                hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                hint_prompt="Check the verb tense.",
                contrastive_explanation="Use simple past with 'yesterday'.",
                normalized_pattern=span.lower(),
                severity="global",
            )
        ],
        detected_chunks=[],
    )


async def _start_session(client: AsyncClient, **extra: object) -> dict[str, object]:
    resp = await client.post("/api/v1/sessions", json={**SESSION_BODY, **extra})
    assert resp.status_code == 201, resp.text
    body: dict[str, object] = resp.json()
    return body


async def _turn(client: AsyncClient, session_id: object, text: str) -> dict[str, object]:
    resp = await client.post(
        f"/api/v1/sessions/{session_id}/production/turn",
        json={"submission_text": text, "response_latency_ms": 1500, "edit_backtrack_count": 0},
    )
    assert resp.status_code == 200, resp.text
    body: dict[str, object] = resp.json()
    return body


async def test_graduated_hints_and_pending_cycle(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    gemini_stub: LeakingGeminiStub,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    """Caso 11 — two hint rounds before the recast; an unfinished cycle is kept and resumed."""
    session = await _start_session(api_client)
    text = "Yesterday I go to the office and talked with my manager."
    gemini_stub.enqueue_production_analysis(
        _analysis_with_error(text, "Yesterday I go to the office", "Yesterday I went to the office")
    )
    turn = await _turn(api_client, session["session_id"], text)
    node = turn["pending_error_nodes"][0]  # type: ignore[index]
    assert node["stage"] == "stage_1_prompt"
    assert node["hint_round"] == 1
    error_id = node["error_node_id"]

    for _ in range(2):
        gemini_stub.enqueue_verification(
            AttemptVerificationResult(
                target_structure_fixed=False, meaning_coherent=True, feedback_note="Not yet."
            )
        )
    round2 = await api_client.post(
        f"/api/v1/feedback/{error_id}/attempt",
        json={"submission": "Yesterday I goes to the office.", "modality": "writing"},
    )
    assert round2.json()["stage"] == "stage_1_prompt"
    assert round2.json()["hint_round"] == 2
    assert "target_correction" not in round2.json()

    recast = await api_client.post(
        f"/api/v1/feedback/{error_id}/attempt",
        json={"submission": "Yesterday I going to the office.", "modality": "writing"},
    )
    assert recast.json()["stage"] == "stage_2_recast"

    # Leave without the original sentence: state preserved, no rating, no friction.
    done = await api_client.post(f"/api/v1/sessions/{session['session_id']}/complete", json={})
    assert done.status_code == 200
    unit = await rag_repo.get_learning_unit(test_settings.default_user_id, UUID(error_id))
    assert unit is not None
    assert unit.feedback_state == FeedbackState.RECAST_SHOWN
    assert unit.fsrs.reps == 0
    assert rag_repo.friction_events == []

    # Next session resumes the cycle first.
    frozen_clock.advance(timedelta(days=1))
    next_session = await _start_session(api_client)
    resumed = next_session["pending_error_nodes"]
    assert [n["error_node_id"] for n in resumed] == [error_id]  # type: ignore[union-attr]
    assert resumed[0]["stage"] == "stage_2_recast"  # type: ignore[index]


async def test_daily_summary_one_per_day_and_short_sessions_count(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """Caso 14 — two sessions the same day (one very short) share a single daily summary."""
    first = await _start_session(api_client)
    await _turn(api_client, first["session_id"], "I like coffee.")
    await api_client.post(f"/api/v1/sessions/{first['session_id']}/complete", json={})

    second = await _start_session(api_client)
    await _turn(api_client, second["session_id"], "Today I study English with music.")
    await api_client.post(
        f"/api/v1/sessions/{second['session_id']}/complete", json={"force_early_exit": True}
    )

    summaries = await rag_repo.list_recent_episodic_summaries(
        user_id=test_settings.default_user_id, limit=10
    )
    assert len(summaries) == 1
    assert {UUID(str(first["session_id"])), UUID(str(second["session_id"]))} == set(
        summaries[0].session_ids
    )
    assert summaries[0].tomorrow_review_plan
    assert rag_repo.friction_events == []


async def test_pacing_guard_overridden_by_explicit_choice(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    test_settings: Settings,
) -> None:
    """Caso 15 — accelerated day: guard by default; explicit choice suspends it with warning."""
    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})

    guarded = await _start_session(api_client, energy_mood_state="accelerated")
    assert guarded["tab_adaptations"]["pacing_guard_active"] is True  # type: ignore[index]
    assert guarded["explicit_choice_warning"] is None

    chosen = await _start_session(api_client, explicit_intensity_choice=True)
    # The day's state is reused (asked once per day): still "accelerated".
    assert chosen["energy_mood_state"] == "accelerated"
    assert chosen["tab_adaptations"]["pacing_guard_active"] is False  # type: ignore[index]
    assert chosen["explicit_choice_warning"]
    choices = await rag_repo.list_explicit_choices(
        user_id=test_settings.default_user_id, kind="intensity_on_accelerated"
    )
    assert len(choices) == 1


async def test_pressure_rehearsal_defers_correction_until_the_end(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    """§7.1 — no correction during the rehearsal; hints start when it ends."""
    session = await _start_session(
        api_client,
        session_mode="interview_prep",
        session_track="hr_interview",
        session_type="pressure_rehearsal",
        rehearsal_spec={"context": "Acme Bank", "role": "Backend Developer"},
    )
    assert session["session_type"] == "pressure_rehearsal"
    assert "Backend Developer" in session["production_scenario"]["topic_title"]  # type: ignore[index]

    text = "Yesterday I go to the client meeting and presented the roadmap."
    gemini_stub.enqueue_production_analysis(
        _analysis_with_error(text, "Yesterday I go to the client", "Yesterday I went to the client")
    )
    turn = await _turn(api_client, session["session_id"], text)
    assert turn["pending_error_nodes"] == []
    units = await rag_repo.list_learning_units(test_settings.default_user_id)
    assert [u.feedback_state for u in units] == [FeedbackState.DETECTED]

    finished = await api_client.post(f"/api/v1/sessions/{session['session_id']}/rehearsal/finish")
    assert finished.status_code == 200
    nodes = finished.json()["pending_error_nodes"]
    assert len(nodes) == 1
    assert nodes[0]["stage"] == "stage_1_prompt"
    assert "target_correction" not in nodes[0]


async def test_pressure_rehearsal_tab_unstable_day_warns_and_records_choice(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    test_settings: Settings,
) -> None:
    """p12 — rehearsal on a non-stable TAB day is respected with a warning."""
    await api_client.patch("/api/v1/auth/preferences", json={"cognitive_profile": "tab_support"})
    session = await _start_session(
        api_client,
        energy_mood_state="low_energy",
        session_type="pressure_rehearsal",
        rehearsal_spec={"context": "Startup", "role": "QA Analyst"},
    )
    assert session["explicit_choice_warning"]
    choices = await rag_repo.list_explicit_choices(
        user_id=test_settings.default_user_id, kind="pressure_rehearsal_tab"
    )
    assert len(choices) == 1


def test_tolerant_streak_for_every_profile_and_total_practice_days() -> None:
    """p6 — margin for all profiles; total_practice_days never decreases."""
    tz = "America/Sao_Paulo"
    day1 = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    snap = build_gamification_snapshot(None, now_utc=day1, user_timezone=tz, streak_grace_days=3)
    snap = apply_consistency_xp(
        snap, xp_delta=10, now_utc=day1, user_timezone=tz, streak_grace_days=3
    )
    snap = apply_consistency_xp(
        snap, xp_delta=10, now_utc=day1, user_timezone=tz, streak_grace_days=3
    )
    assert snap.total_practice_days == 1

    # 3-day gap inside the margin keeps the streak (standard profile too).
    day4 = day1 + timedelta(days=3)
    within = build_gamification_snapshot(
        snap.model_dump(), now_utc=day4, user_timezone=tz, streak_grace_days=3
    )
    assert within.current_streak_days == 1
    assert within.streak_protected_by_grace is True
    within = apply_consistency_xp(
        within, xp_delta=10, now_utc=day4, user_timezone=tz, streak_grace_days=3
    )
    assert within.current_streak_days == 2
    assert within.total_practice_days == 2

    # Beyond the margin: the streak restarts silently, total days are highlighted and kept.
    day10 = day4 + timedelta(days=6)
    beyond = build_gamification_snapshot(
        within.model_dump(), now_utc=day10, user_timezone=tz, streak_grace_days=3
    )
    assert beyond.current_streak_days == 0
    assert beyond.highlight_total_days is True
    assert beyond.total_practice_days == 2
    beyond = apply_consistency_xp(
        beyond, xp_delta=10, now_utc=day10, user_timezone=tz, streak_grace_days=3
    )
    assert beyond.current_streak_days == 1
    assert beyond.total_practice_days == 3
