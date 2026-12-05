"""Acceptance tests for the remaining v2 rules (pedagogy-engine §7.2-§7.4, p6, p7, p12).

Speech nudge, motivations and goal, level proposal, permanent preferences, the lighter
return after a long absence and the absolute-beginner (pre_A1) level.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

from httpx import AsyncClient

from core.cefr import adjacent_level, level_rank, normalize_level
from core.config import Settings
from core.gemini_client import GeminiProductionAnalysis
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.schemas import FSRSCardState
from features.learner_profile.policy import (
    apply_speech_nudge_answer,
    compute_level_signal,
    compute_speech_share,
    decide_speech_nudge,
    is_returning_after_absence,
    propose_level_change,
)
from features.learner_profile.schemas import SpeechNudgeState
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import LearningUnitDocument, UnitType
from features.session_orch.gamification import local_date_str
from tests.conftest import FrozenClock, LeakingGeminiStub

SESSION_BODY: dict[str, object] = {
    "duration_minutes": 10,
    "session_mode": "daily_learning",
    "session_track": "curated_topics",
    "modality": "writing",
}


async def _seed_user(
    rag_repo: InMemoryMemoryRAGRepository, settings: Settings, **extra: object
) -> None:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    await rag_repo.upsert_user_profile(
        settings.default_user_id,
        {
            "user_id": str(settings.default_user_id),
            "username": "testuser",
            "username_normalized": "testuser",
            "display_name": "Test User",
            "password_hash": "test",
            "onboarding_completed": True,
            "cefr_band": "B1",
            "timezone": "America/Sao_Paulo",
            "cognitive_profile": "standard",
            "created_at": now,
            "updated_at": now,
            **extra,
        },
    )


async def _start_session(client: AsyncClient, **extra: object) -> dict[str, object]:
    resp = await client.post("/api/v1/sessions", json={**SESSION_BODY, **extra})
    assert resp.status_code == 201, resp.text
    body: dict[str, object] = resp.json()
    return body


def _unit(
    *,
    user_id: object,
    unit_type: UnitType,
    cefr_band: str,
    created_at: datetime,
    feedback_state: FeedbackState | None = None,
) -> LearningUnitDocument:
    return LearningUnitDocument(
        user_id=user_id,  # type: ignore[arg-type]
        unit_type=unit_type,
        cefr_band=cefr_band,
        canonical_text=f"unit {uuid4()}",
        error_category=ErrorCategory.VERB_TENSE if unit_type == UnitType.ERROR_NODE else None,
        feedback_state=feedback_state,
        fsrs=FSRSCardState(due_at=created_at),
        created_at=created_at,
        updated_at=created_at,
    )


# ---------------------------------------------------------------------------
# pre_A1 (p7, p25)
# ---------------------------------------------------------------------------


def test_level_scale_starts_at_absolute_beginner() -> None:
    assert normalize_level("pre-a1") == "pre_A1"
    assert normalize_level("PRE_A1") == "pre_A1"
    assert level_rank("pre_A1") < level_rank("A1")
    assert adjacent_level("pre_A1", 1) == "A1"
    assert adjacent_level("pre_A1", -1) is None
    assert adjacent_level("C2", 1) is None


async def test_skip_onboarding_as_absolute_beginner(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings, onboarding_completed=False)
    resp = await api_client.post("/api/v1/onboarding/cefr/skip", json={"cefr_band": "pre_A1"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["cefr_band"] == "pre_A1"


# ---------------------------------------------------------------------------
# Lighter return after a long absence (p6) and "more new units" (p12)
# ---------------------------------------------------------------------------


def test_returning_after_absence_uses_the_margin() -> None:
    today = date(2026, 3, 10)
    assert not is_returning_after_absence(
        last_active_local_date=today - timedelta(days=3), today_local=today, streak_grace_days=3
    )
    assert is_returning_after_absence(
        last_active_local_date=today - timedelta(days=4), today_local=today, streak_grace_days=3
    )
    assert not is_returning_after_absence(
        last_active_local_date=None, today_local=today, streak_grace_days=3
    )


async def test_return_after_absence_is_lighter_unless_more_new_units_chosen(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    first = await _start_session(api_client)
    assert first["returning_after_absence"] is False

    frozen_clock.advance(timedelta(days=10))
    back = await _start_session(api_client)
    assert back["returning_after_absence"] is True
    assert back["welcome_back_message_pt"]
    assert back["production_scenario"]["target_count"] == 0  # type: ignore[index]
    assert back["explicit_choice_warning"] is None

    frozen_clock.advance(timedelta(days=10))
    chosen = await _start_session(api_client, explicit_more_new_units=True)
    assert chosen["returning_after_absence"] is True
    assert chosen["explicit_choice_warning"]
    choices = await rag_repo.list_explicit_choices(
        user_id=test_settings.default_user_id, kind="more_new_units"
    )
    assert len(choices) == 1


# ---------------------------------------------------------------------------
# Speech nudge (§7.2)
# ---------------------------------------------------------------------------


def test_speech_share_and_nudge_rules() -> None:
    now = datetime(2026, 3, 10, 12, tzinfo=UTC)
    sessions = [
        {"created_at": now - timedelta(days=1), "modality": "writing", "turn_count": 9},
        {"created_at": now - timedelta(days=2), "modality": "speaking", "turn_count": 1},
        {"created_at": now - timedelta(days=30), "modality": "speaking", "turn_count": 50},
    ]
    share = compute_speech_share(sessions, now_utc=now)
    assert share == 0.1

    state = SpeechNudgeState()
    invite = decide_speech_nudge(
        speech_share=share,
        threshold=0.2,
        modality="writing",
        is_tab=False,
        energy_mood_state="stable",
        nudge_state=state,
        motivations=[],
        now_utc=now,
    )
    assert invite is not None and invite.kind == "invite"
    assert "conversa" in invite.message_pt

    # TAB on a difficult day: no invitation at all.
    for mood in ("low_energy", "accelerated"):
        assert (
            decide_speech_nudge(
                speech_share=share,
                threshold=0.2,
                modality="writing",
                is_tab=True,
                energy_mood_state=mood,
                nudge_state=state,
                motivations=[],
                now_utc=now,
            )
            is None
        )

    # Repeated TAB refusals pause invites; a reconnection message uses the motivations.
    for _ in range(5):
        state = apply_speech_nudge_answer(
            state, accepted=False, is_tab=True, refusal_limit=5, cooldown_days=14, now_utc=now
        )
    assert state.cooldown_until == now + timedelta(days=14)
    reconnection = decide_speech_nudge(
        speech_share=share,
        threshold=0.2,
        modality="writing",
        is_tab=True,
        energy_mood_state="stable",
        nudge_state=state,
        motivations=["conversar com meus colegas"],
        now_utc=now + timedelta(days=1),
    )
    assert reconnection is not None and reconnection.kind == "reconnection"
    assert "conversar com meus colegas" in reconnection.message_pt

    # Standard profile: refusals never trigger a cooldown.
    standard = SpeechNudgeState()
    for _ in range(10):
        standard = apply_speech_nudge_answer(
            standard, accepted=False, is_tab=False, refusal_limit=5, cooldown_days=14, now_utc=now
        )
    assert standard.cooldown_until is None


async def test_writing_session_offers_speech_invitation_and_refusal_is_harmless(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    test_settings: Settings,
) -> None:
    session = await _start_session(api_client)
    nudge = session["speech_nudge"]
    assert nudge is not None and nudge["kind"] == "invite"  # type: ignore[index]

    gamification_before = await rag_repo.get_gamification(test_settings.default_user_id)
    resp = await api_client.post("/api/v1/profile/speech-nudge", json={"accepted": False})
    assert resp.status_code == 200, resp.text
    assert resp.json()["consecutive_refusals"] == 1
    assert await rag_repo.get_gamification(test_settings.default_user_id) == gamification_before

    speaking = await _start_session(api_client, modality="speaking")
    assert speaking["speech_nudge"] is None


# ---------------------------------------------------------------------------
# Motivations and personal goal (§7.3)
# ---------------------------------------------------------------------------


async def test_motivations_are_optional_and_asked_again_later(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings)
    profile = (await api_client.get("/api/v1/profile")).json()
    assert profile["motivation_prompt_due"] is True

    skipped = (await api_client.post("/api/v1/profile/motivations/skip")).json()
    assert skipped["motivation_prompt_due"] is False

    frozen_clock.advance(timedelta(days=8))
    assert (await api_client.get("/api/v1/profile")).json()["motivation_prompt_due"] is True

    saved = await api_client.put(
        "/api/v1/profile/motivations", json={"motivations": ["trabalhar fora", "viajar"]}
    )
    assert saved.json()["motivations"] == ["trabalhar fora", "viajar"]
    assert saved.json()["motivation_prompt_due"] is False


async def test_goal_check_asks_before_changing_status(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings)
    tomorrow = (frozen_clock.now_utc() + timedelta(days=1)).date().isoformat()
    set_goal = await api_client.put(
        "/api/v1/profile/goal",
        json={"description": "Passar na entrevista da vaga", "target_date": tomorrow},
    )
    assert set_goal.status_code == 200, set_goal.text
    assert set_goal.json()["goal_check"] is None

    frozen_clock.advance(timedelta(days=3))
    view = (await api_client.get("/api/v1/profile")).json()
    assert view["goal_check"]["reason"] == "target_date_passed"
    assert view["personal_goal"]["status"] == "active"  # never changed without an answer

    still = (await api_client.post("/api/v1/profile/goal/check", json={"status": "active"})).json()
    assert still["goal_check"] is None
    assert still["personal_goal"]["target_date"] is None

    done = (await api_client.post("/api/v1/profile/goal/check", json={"status": "achieved"})).json()
    assert done["personal_goal"] is None
    assert done["goal_history"][-1]["status"] == "achieved"


async def test_goal_achievement_mention_only_raises_a_question(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    gemini_stub: LeakingGeminiStub,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings)
    await api_client.put("/api/v1/profile/goal", json={"description": "Get a job abroad"})
    session = await _start_session(api_client)
    gemini_stub.enqueue_production_analysis(
        GeminiProductionAnalysis(
            transcript="I got the job abroad last week.",
            fluency_summary="ok",
            interlocutor_followup="Congratulations!",
            goal_achievement_mention=True,
        )
    )
    turn = await api_client.post(
        f"/api/v1/sessions/{session['session_id']}/production/turn",
        json={"submission_text": "I got the job abroad last week.", "response_latency_ms": 900},
    )
    assert turn.status_code == 200, turn.text
    assert gemini_stub.production_analysis_calls[-1]["personal_goal"] == "Get a job abroad"

    view = (await api_client.get("/api/v1/profile")).json()
    assert view["goal_check"]["reason"] == "achievement_mention"
    assert view["personal_goal"]["status"] == "active"


# ---------------------------------------------------------------------------
# Level signal and proposal (§7.3)
# ---------------------------------------------------------------------------


def test_level_signal_excludes_unstable_tab_days() -> None:
    now = datetime(2026, 3, 10, 15, tzinfo=UTC)
    user_id = uuid4()
    chunks = [
        _unit(
            user_id=user_id,
            unit_type=UnitType.ACTIVE_CHUNK,
            cefr_band="B2",
            created_at=now - timedelta(days=d),
        )
        for d in range(1, 9)
    ]
    signal = compute_level_signal(
        chunks,
        current_level="B1",
        now_utc=now,
        window_days=28,
        excluded_local_dates=set(),
        user_timezone="America/Sao_Paulo",
    )
    assert signal.evidence_count == 8
    assert propose_level_change(signal, current_level="B1") == ("up", "B2")

    excluded = {local_date_str(c.created_at, "America/Sao_Paulo") for c in chunks}
    filtered = compute_level_signal(
        chunks,
        current_level="B1",
        now_utc=now,
        window_days=28,
        excluded_local_dates=excluded,
        user_timezone="America/Sao_Paulo",
    )
    assert filtered.evidence_count == 0
    assert propose_level_change(filtered, current_level="B1") is None


async def test_level_changes_only_after_the_learner_confirms(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings)
    now = frozen_clock.now_utc()
    for d in range(1, 10):
        await rag_repo.upsert_learning_unit(
            _unit(
                user_id=test_settings.default_user_id,
                unit_type=UnitType.ACTIVE_CHUNK,
                cefr_band="B2",
                created_at=now - timedelta(days=d),
            )
        )
    view = (await api_client.get("/api/v1/profile")).json()
    proposal = view["level_change_proposal"]
    assert proposal["direction"] == "up"
    assert proposal["to_level"] == "B2"
    user = await rag_repo.get_user_profile(test_settings.default_user_id)
    assert user is not None and user["cefr_band"] == "B1"  # unchanged until confirmed

    accepted = (
        await api_client.post("/api/v1/profile/level-proposal", json={"accept": True})
    ).json()
    assert accepted["cefr_band"] == "B2"
    assert accepted["level_change_proposal"] is None

    manual = (await api_client.put("/api/v1/profile/level", json={"cefr_band": "pre_A1"})).json()
    assert manual["cefr_band"] == "pre_A1"


# ---------------------------------------------------------------------------
# Permanent preferences (§7.4)
# ---------------------------------------------------------------------------


async def test_preferences_are_explicit_choices_recalled_lightly(
    api_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    test_settings: Settings,
) -> None:
    await _seed_user(rag_repo, test_settings, cognitive_profile="tab_support")
    resp = await api_client.patch(
        "/api/v1/profile/preferences",
        json={"multiple_choice_only": True, "adaptations_disabled": True},
    )
    body = resp.json()
    assert body["preferences"]["multiple_choice_only"] is True
    assert body["explicit_choice_warning"]
    assert body["preference_reminder_pt"] is None  # just chosen: no reminder now
    for kind in ("multiple_choice_only", "disable_adaptations"):
        assert (
            len(
                await rag_repo.list_explicit_choices(
                    user_id=test_settings.default_user_id, kind=kind
                )
            )
            == 1
        )

    # Adaptations off: a TAB learner's session runs without TAB adaptations.
    session = await _start_session(api_client)
    assert session["tab_adaptations"] is None
    assert session["cognitive_profile"] == "standard"

    # Light reminder: at most once per reminder window.
    assert (await api_client.get("/api/v1/profile")).json()["preference_reminder_pt"] is None
    frozen_clock.advance(timedelta(days=8))
    reminded = (await api_client.get("/api/v1/profile")).json()["preference_reminder_pt"]
    assert reminded and "Lembrete leve" in reminded
    assert (await api_client.get("/api/v1/profile")).json()["preference_reminder_pt"] is None
