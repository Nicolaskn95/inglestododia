"""Anti-repetition topic curator and interview track framing (prompts-spec §3)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from features.session_orch.schemas import SessionMode, SessionTrack


class CuratedTopic(BaseModel):
    """Selected topic brief with persona and TTS style metadata."""

    model_config = ConfigDict(extra="forbid")

    topic_id: str
    category: str
    title: str
    description: str
    tags: list[str] = Field(default_factory=list)
    persona_hint: str
    tts_style: str


DAILY_CURATED_CATALOG: tuple[CuratedTopic, ...] = (
    CuratedTopic(
        topic_id="curated-remote-routines",
        category="everyday_life",
        title="Designing High-Focus Work Routines in a Remote World",
        description=(
            "Discuss how you structure deep work, handle unexpected interruptions, "
            "and protect personal energy across busy weeks."
        ),
        tags=["everyday_life", "routines", "focus"],
        persona_hint="Engaging international conversation partner",
        tts_style="friendly, curious native speaker, expressive and clear",
    ),
    CuratedTopic(
        topic_id="curated-urban-mobility",
        category="current_affairs",
        title="How Cities Are Rethinking Public Mobility and Remote Commutes",
        description=(
            "Share your perspective on urban transport changes, remote-first hubs, "
            "and the real trade-offs citizens face today."
        ),
        tags=["current_affairs", "urban_mobility", "society"],
        persona_hint="Engaging international conversation partner",
        tts_style="friendly, curious native speaker, expressive and clear",
    ),
    CuratedTopic(
        topic_id="curated-ai-copilots",
        category="technology",
        title="AI Copilots in Daily Engineering: Productivity Boost or Skill Atrophy?",
        description=(
            "Explain how developers balance AI-assisted coding with deep architectural "
            "understanding and long-term code ownership."
        ),
        tags=["technology", "ai_workflows", "engineering"],
        persona_hint="Engaging international conversation partner",
        tts_style="friendly, curious native speaker, expressive and clear",
    ),
    CuratedTopic(
        topic_id="curated-async-writing",
        category="opinion_debates",
        title="Should Technical Teams Default to Async Writing Over Live Meetings?",
        description=(
            "Defend a clear stance on asynchronous documentation versus live syncs, "
            "addressing counter-arguments with concrete examples."
        ),
        tags=["opinion_debates", "async_work", "collaboration"],
        persona_hint="Engaging international conversation partner",
        tts_style="friendly, curious native speaker, expressive and clear",
    ),
    CuratedTopic(
        topic_id="curated-client-scope",
        category="real_world_scenarios",
        title="Negotiating Scope and Deadlines With a Demanding International Client",
        description=(
            "Role-play explaining a realistic delivery timeline, clarifying scope boundaries, "
            "and proposing a phased rollout calmly."
        ),
        tags=["real_world_scenarios", "negotiation", "client_communication"],
        persona_hint="Engaging international conversation partner",
        tts_style="friendly, curious native speaker, expressive and clear",
    ),
)

HR_INTERVIEW_CATALOG: tuple[CuratedTopic, ...] = (
    CuratedTopic(
        topic_id="hr-star-conflict",
        category="hr_interview",
        title="STAR Behavioral Deep Dive: Leading Through Ambiguity and Conflict",
        description=(
            "Present your 90-second elevator pitch followed by a STAR story about resolving "
            "a cross-team disagreement under a tight delivery deadline."
        ),
        tags=["hr_interview", "star_method", "conflict_resolution"],
        persona_hint="Senior Technical Recruiter (STAR & cultural alignment)",
        tts_style=(
            "warm, professional recruiter, clear American English, natural conversational pace"
        ),
    ),
    CuratedTopic(
        topic_id="hr-screening-ownership",
        category="hr_interview",
        title="Recruiter Screening: Career Trajectory, Ownership, and Role Alignment",
        description=(
            "Walk a global recruiter through your core impact over the past two years, "
            "why this international role excites you, and a lesson from a tough setback."
        ),
        tags=["hr_interview", "elevator_pitch", "ownership"],
        persona_hint="Senior Technical Recruiter (screening & ownership)",
        tts_style=(
            "warm, professional recruiter, clear American English, natural conversational pace"
        ),
    ),
)

TECH_INTERVIEW_CATALOG: tuple[CuratedTopic, ...] = (
    CuratedTopic(
        topic_id="tech-event-pipeline",
        category="tech_interview",
        title="System Design Walkthrough: High-Throughput Event Pipeline Trade-Offs",
        description=(
            "Think aloud as you justify storage choices, backpressure handling, and "
            "consistency versus latency trade-offs for a multi-region service."
        ),
        tags=["tech_interview", "architecture", "trade_offs"],
        persona_hint="Staff Software Engineer (architecture & trade-offs)",
        tts_style="calm, analytical senior engineer, crisp articulation, collaborative tone",
    ),
    CuratedTopic(
        topic_id="tech-postmortem-defense",
        category="tech_interview",
        title="Production Post-Mortem & Project Defense Under Deep Follow-Ups",
        description=(
            "Defend an engineering project you shipped, explain how you diagnosed a real "
            "production incident, and articulate the safeguards you introduced afterward."
        ),
        tags=["tech_interview", "post_mortem", "project_defense"],
        persona_hint="Staff Software Engineer (incident analysis & system defense)",
        tts_style="calm, analytical senior engineer, crisp articulation, collaborative tone",
    ),
)


def list_suggested_curated_topics(
    *,
    now_utc: datetime,
    recent_topic_tags: Sequence[str] = (),
    limit: int = 3,
) -> list[CuratedTopic]:
    """Return up to `limit` non-repeating curated daily topics rotated deterministically."""
    recent_set = {tag.strip().lower() for tag in recent_topic_tags if tag.strip()}
    day_index = now_utc.timetuple().tm_yday
    rotated = [
        DAILY_CURATED_CATALOG[(day_index + offset) % len(DAILY_CURATED_CATALOG)]
        for offset in range(len(DAILY_CURATED_CATALOG))
    ]
    fresh = [
        topic
        for topic in rotated
        if {topic.category.lower(), *(t.lower() for t in topic.tags)}.isdisjoint(recent_set)
    ]
    ordered = fresh + [topic for topic in rotated if topic not in fresh]
    return ordered[:limit]


def _pick_non_repeating(
    catalog: tuple[CuratedTopic, ...],
    now_utc: datetime,
    recent_topic_tags: Sequence[str],
) -> CuratedTopic:
    recent_set = {tag.strip().lower() for tag in recent_topic_tags if tag.strip()}
    day_index = now_utc.timetuple().tm_yday
    rotated = [catalog[(day_index + offset) % len(catalog)] for offset in range(len(catalog))]
    for candidate in rotated:
        candidate_keys = {candidate.category.lower(), *(t.lower() for t in candidate.tags)}
        if candidate_keys.isdisjoint(recent_set):
            return candidate
    return rotated[0]


def curate_session_topic(
    *,
    session_mode: SessionMode,
    session_track: SessionTrack,
    now_utc: datetime,
    recent_topic_tags: Sequence[str] = (),
    custom_topic: str | None = None,
    selected_curated_topic_id: str | None = None,
) -> CuratedTopic:
    """Select an anti-repetition curated topic or interview/free-topic framing."""
    if session_mode == SessionMode.INTERVIEW_PREP:
        if session_track == SessionTrack.HR_INTERVIEW:
            return _pick_non_repeating(HR_INTERVIEW_CATALOG, now_utc, recent_topic_tags)
        return _pick_non_repeating(TECH_INTERVIEW_CATALOG, now_utc, recent_topic_tags)

    if session_track == SessionTrack.FREE_TOPIC:
        cleaned = (custom_topic or "").strip()
        return CuratedTopic(
            topic_id="free-topic-custom",
            category="free_topic",
            title=cleaned,
            description=(
                f"Explore '{cleaned}' progressively: start by describing your core context, "
                "articulate a clear opinion, and address one realistic counter-argument."
            ),
            tags=["free_topic", cleaned.lower()[:40]],
            persona_hint="Adaptive subject-matter conversation partner",
            tts_style="friendly, engaging conversational partner, clear articulation",
        )

    if selected_curated_topic_id:
        for candidate in DAILY_CURATED_CATALOG:
            if candidate.topic_id == selected_curated_topic_id:
                return candidate

    return _pick_non_repeating(DAILY_CURATED_CATALOG, now_utc, recent_topic_tags)
