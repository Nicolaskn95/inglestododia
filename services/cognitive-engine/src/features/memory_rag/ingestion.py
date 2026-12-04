"""Atomic Ingestion Pipeline: anti-pollution filtering, QWERTY typo rejection, and dedup (§4)."""

from __future__ import annotations

import re
from datetime import UTC
from zoneinfo import ZoneInfo

from core.clock import ClockPort
from core.embeddings import EmbeddingPort
from features.feedback_loop.schemas import FeedbackState
from features.fsrs_scheduler.scheduler_port import (
    DEFAULT_FSRS_DECAY,
    DEFAULT_FSRS_FACTOR,
    FSRSSchedulerPort,
)
from features.fsrs_scheduler.schemas import FSRSCardState, MemoryStage
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.memory_rag.schemas import (
    AffectiveFrictionEvent,
    EpisodicSummaryDocument,
    IngestionCandidateChunk,
    IngestionCandidateError,
    IngestionReport,
    LearningUnitDocument,
    SessionEndPayload,
    UnitType,
)

MAX_ERROR_NODES_PER_SESSION: int = 3
MAX_ACTIVE_CHUNKS_PER_SESSION: int = 3
MAX_NEW_UNITS_PER_DAY: int = 6
DEBT_FREEZE_THRESHOLD_SEC: float = 480.0
ERROR_DEDUP_MIN_COSINE: float = 0.92
CHUNK_DEDUP_MIN_COSINE: float = 0.90
MIN_ASR_CONFIDENCE: float = 0.70
MIN_SPEAKING_DURATION_SEC: float = 60.0
MIN_WRITING_WORD_COUNT: int = 50
MAX_CONTEXT_EXAMPLES_FIFO: int = 5

_TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")

CEFR_ORDER: dict[str, int] = {
    "A1": 1,
    "A2": 2,
    "B1": 3,
    "B2": 4,
    "C1": 5,
    "C2": 6,
}

FILLER_ONLY_TOKENS: frozenset[str] = frozenset({"uh", "um", "erm", "er", "ah", "hm", "hmm", "like"})

# Morphosyntactic irregular pairs that are 1 char apart but are grammar errors, not typos.
IRREGULAR_MORPHOLOGY_PAIRS: frozenset[frozenset[str]] = frozenset(
    {
        frozenset({"run", "ran"}),
        frozenset({"sit", "sat"}),
        frozenset({"sing", "sang"}),
        frozenset({"ring", "rang"}),
        frozenset({"sink", "sank"}),
        frozenset({"swim", "swam"}),
        frozenset({"drink", "drank"}),
        frozenset({"begin", "began"}),
        frozenset({"come", "came"}),
        frozenset({"give", "gave"}),
        frozenset({"win", "won"}),
        frozenset({"get", "got"}),
        frozenset({"hold", "held"}),
        frozenset({"fall", "fell"}),
        frozenset({"know", "knew"}),
        frozenset({"grow", "grew"}),
        frozenset({"throw", "threw"}),
        frozenset({"blow", "blew"}),
        frozenset({"draw", "drew"}),
        frozenset({"wake", "woke"}),
        frozenset({"ride", "rode"}),
        frozenset({"rise", "rose"}),
        frozenset({"drive", "drove"}),
        frozenset({"write", "wrote"}),
    }
)

QWERTY_ADJACENT: dict[str, frozenset[str]] = {
    "q": frozenset({"w", "a", "s"}),
    "w": frozenset({"q", "e", "a", "s", "d"}),
    "e": frozenset({"w", "r", "s", "d", "f"}),
    "r": frozenset({"e", "t", "d", "f", "g"}),
    "t": frozenset({"r", "y", "f", "g", "h"}),
    "y": frozenset({"t", "u", "g", "h", "j"}),
    "u": frozenset({"y", "i", "h", "j", "k"}),
    "i": frozenset({"u", "o", "j", "k", "l"}),
    "o": frozenset({"i", "p", "k", "l"}),
    "p": frozenset({"o", "l"}),
    "a": frozenset({"q", "w", "s", "z", "x"}),
    "s": frozenset({"q", "w", "e", "a", "d", "z", "x", "c"}),
    "d": frozenset({"w", "e", "r", "s", "f", "x", "c", "v"}),
    "f": frozenset({"e", "r", "t", "d", "g", "c", "v", "b"}),
    "g": frozenset({"r", "t", "y", "f", "h", "v", "b", "n"}),
    "h": frozenset({"t", "y", "u", "g", "j", "b", "n", "m"}),
    "j": frozenset({"y", "u", "i", "h", "k", "n", "m"}),
    "k": frozenset({"u", "i", "o", "j", "l", "m"}),
    "l": frozenset({"i", "o", "p", "k"}),
    "z": frozenset({"a", "s", "x"}),
    "x": frozenset({"z", "a", "s", "d", "c"}),
    "c": frozenset({"x", "s", "d", "f", "v"}),
    "v": frozenset({"c", "d", "f", "g", "b"}),
    "b": frozenset({"v", "f", "g", "h", "n"}),
    "n": frozenset({"b", "g", "h", "j", "m"}),
    "m": frozenset({"n", "h", "j", "k"}),
}


def _tokenize(text: str) -> list[str]:
    return [tok.lower() for tok in _TOKEN_RE.findall(text)]


def damerau_levenshtein_distance(source: str, target: str) -> int:
    """Compute Optimal String Alignment (Damerau-Levenshtein) edit distance."""
    s = source.lower()
    t = target.lower()
    len_s = len(s)
    len_t = len(t)
    if len_s == 0:
        return len_t
    if len_t == 0:
        return len_s

    dp = [[0] * (len_t + 1) for _ in range(len_s + 1)]
    for i in range(len_s + 1):
        dp[i][0] = i
    for j in range(len_t + 1):
        dp[0][j] = j

    for i in range(1, len_s + 1):
        for j in range(1, len_t + 1):
            cost = 0 if s[i - 1] == t[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,  # deletion
                dp[i][j - 1] + 1,  # insertion
                dp[i - 1][j - 1] + cost,  # substitution
            )
            if i > 1 and j > 1 and s[i - 1] == t[j - 2] and s[i - 2] == t[j - 1]:
                dp[i][j] = min(dp[i][j], dp[i - 2][j - 2] + 1)  # transposition

    return dp[len_s][len_t]


def is_mechanical_qwerty_typo(original_span: str, target_correction: str) -> bool:
    """Return True when original_span -> target_correction is a 1-edit QWERTY typo.

    Matches Damerau-Levenshtein == 1 via adjacent character transposition (e.g., teh->the,
    becuase->because) or adjacent QWERTY key substitution on words of length >= 3,
    excluding morphosyntactic inflections and irregular verb pairs.
    """
    s1 = original_span.strip().lower()
    s2 = target_correction.strip().lower()
    if not s1 or not s2 or s1 == s2:
        return False
    if " " in s1 or " " in s2:
        return False
    if len(s1) < 3 or len(s2) < 3 or len(s1) != len(s2):
        return False
    if frozenset({s1, s2}) in IRREGULAR_MORPHOLOGY_PAIRS:
        return False
    if damerau_levenshtein_distance(s1, s2) != 1:
        return False

    diffs = [idx for idx, (c1, c2) in enumerate(zip(s1, s2, strict=True)) if c1 != c2]
    if len(diffs) == 2:
        first, second = diffs
        return second == first + 1 and s1[first] == s2[second] and s1[second] == s2[first]
    if len(diffs) == 1:
        idx = diffs[0]
        return s2[idx] in QWERTY_ADJACENT.get(s1[idx], frozenset())
    return False


def _is_filler_only(text: str) -> bool:
    tokens = _tokenize(text)
    return bool(tokens) and all(tok in FILLER_ONLY_TOKENS for tok in tokens)


def _truncate_tokens(text: str, max_tokens: int) -> str:
    words = text.split()
    if len(words) <= max_tokens:
        return text
    return " ".join(words[:max_tokens])


def _error_priority_key(candidate: IngestionCandidateError) -> tuple[int, int, int, str, str]:
    severity_global_rank = 0 if candidate.severity == "global" else 1
    recurring_rank = 0 if candidate.is_recurring else 1
    morpho_rank = 0 if candidate.severity == "morphosyntactic" else 1
    return (
        severity_global_rank,
        recurring_rank,
        morpho_rank,
        candidate.error_category.value,
        candidate.original_span.lower(),
    )


class AtomicIngestionPipeline:
    """Enforces anti-pollution, typo/ASR filtering, session/daily caps, and vector dedup."""

    def __init__(
        self,
        repository: MemoryRAGRepositoryPort,
        embedding_provider: EmbeddingPort,
        clock: ClockPort,
        scheduler: FSRSSchedulerPort | None = None,
    ) -> None:
        self._repository: MemoryRAGRepositoryPort = repository
        self._embedding_provider: EmbeddingPort = embedding_provider
        self._clock: ClockPort = clock
        self._fsrs_factor: float = (
            scheduler.fsrs_factor if scheduler is not None else DEFAULT_FSRS_FACTOR
        )
        self._fsrs_decay: float = (
            scheduler.fsrs_decay if scheduler is not None else DEFAULT_FSRS_DECAY
        )

    def _build_error_embedding_text(self, candidate: IngestionCandidateError) -> str:
        pattern = candidate.normalized_pattern.strip() or candidate.original_span.strip()
        rule = candidate.abstract_rule.strip() or candidate.error_category.value
        raw = (
            f"[{candidate.error_category.value}] gap: {pattern} "
            f"| target: {rule} | anchor: {candidate.target_correction.strip()}"
        )
        return _truncate_tokens(raw, 120)

    def _build_chunk_embedding_text(self, candidate: IngestionCandidateChunk) -> str:
        frame = candidate.syntactic_frame.strip() or candidate.canonical_text.strip()
        raw = (
            f"[chunk:{candidate.cefr_band}] {candidate.canonical_text.strip()} "
            f"| frame: {frame} | anchor: {candidate.user_anchor_sentence.strip()}"
        )
        return _truncate_tokens(raw, 100)

    def _build_episodic_embedding_text(
        self,
        payload: SessionEndPayload,
        top_categories: list[str],
        friction_flag: bool,
    ) -> str:
        genre_pair = f"{payload.session_mode}:{payload.session_track}"
        topics_str = ", ".join(payload.topic_tags) if payload.topic_tags else "general"
        gaps_str = ", ".join(top_categories) if top_categories else "none"
        raw = (
            f"[session:{payload.modality}:{genre_pair}] topics: {topics_str} "
            f"| gaps: {gaps_str} | friction: {str(friction_flag).lower()}"
        )
        return _truncate_tokens(raw, 150)

    async def ingest_session(self, payload: SessionEndPayload) -> IngestionReport:
        """Process a completed or abandoned session into atomic memory units."""
        now_utc = self._clock.now_utc()
        if now_utc.tzinfo is None:
            now_utc = now_utc.replace(tzinfo=UTC)

        if payload.raw_transcript.strip():
            # Raw transcript is strictly segregated outside vector collections.
            await self._repository.save_raw_transcript(
                user_id=payload.user_id,
                session_id=payload.session_id,
                raw_transcript=payload.raw_transcript,
                created_at=now_utc,
            )

        min_speaking_sec = (
            payload.min_speaking_duration_sec
            if payload.min_speaking_duration_sec is not None
            else MIN_SPEAKING_DURATION_SEC
        )
        min_writing_words = (
            payload.min_writing_word_count
            if payload.min_writing_word_count is not None
            else MIN_WRITING_WORD_COUNT
        )
        is_abandoned = (
            payload.modality == "speaking" and payload.audio_duration_sec < min_speaking_sec
        ) or (payload.modality == "writing" and payload.word_count < min_writing_words)
        if is_abandoned:
            await self._repository.record_friction_event(
                AffectiveFrictionEvent(
                    user_id=payload.user_id,
                    session_id=payload.session_id,
                    reason="abandoned_below_threshold",
                    modality=payload.modality,
                    created_at=now_utc,
                )
            )
            return IngestionReport(
                session_id=payload.session_id,
                abandoned=True,
                episodic_summary_saved=False,
                friction_event_recorded=True,
                discard_reasons=["abandoned_below_threshold"],
            )

        report = IngestionReport(session_id=payload.session_id)

        # Daily new-unit budget guard (6/day standard, 4/day TAB, 0 if pacing guard or due >= 480s)
        daily_cap = (
            payload.max_new_units_per_day
            if payload.max_new_units_per_day is not None
            else MAX_NEW_UNITS_PER_DAY
        )
        due_cost_sec = await self._repository.estimate_due_review_cost_seconds(
            user_id=payload.user_id,
            now_utc=now_utc,
            fsrs_factor=self._fsrs_factor,
            fsrs_decay=self._fsrs_decay,
        )
        if due_cost_sec >= DEBT_FREEZE_THRESHOLD_SEC or daily_cap <= 0:
            remaining_daily_budget = 0
        else:
            local_date = now_utc.astimezone(ZoneInfo(payload.user_timezone)).date().isoformat()
            created_today = await self._repository.count_new_units_created_on_local_date(
                user_id=payload.user_id,
                local_date=local_date,
                user_timezone=payload.user_timezone,
            )
            remaining_daily_budget = max(0, daily_cap - created_today)

        # 1. Filter candidate ErrorNodes
        valid_errors: list[IngestionCandidateError] = []
        for candidate in payload.candidate_errors:
            if not candidate.noticed:
                report.error_nodes_discarded += 1
                report.discard_reasons.append("unnoticed_error")
                continue
            if candidate.online_self_corrected:
                report.online_self_repairs_counted += 1
                report.error_nodes_discarded += 1
                report.discard_reasons.append("online_self_corrected")
                continue
            if candidate.asr_confidence < MIN_ASR_CONFIDENCE:
                report.error_nodes_discarded += 1
                report.discard_reasons.append("low_asr_confidence")
                continue
            if _is_filler_only(candidate.original_span):
                report.error_nodes_discarded += 1
                report.discard_reasons.append("filler_only_noise")
                continue
            if candidate.is_stylistic_only or candidate.severity == "stylistic":
                report.error_nodes_discarded += 1
                report.discard_reasons.append("stylistic_preference_only")
                continue
            if is_mechanical_qwerty_typo(candidate.original_span, candidate.target_correction):
                report.error_nodes_discarded += 1
                report.discard_reasons.append("mechanical_qwerty_typo")
                continue
            valid_errors.append(candidate)

        valid_errors.sort(key=_error_priority_key)
        top_categories_seen: list[str] = []

        for candidate in valid_errors:
            if candidate.error_category.value not in top_categories_seen:
                top_categories_seen.append(candidate.error_category.value)

            emb_text = self._build_error_embedding_text(candidate)
            embedding = (await self._embedding_provider.embed_texts([emb_text]))[0]
            duplicate = await self._repository.find_similar_learning_unit(
                user_id=payload.user_id,
                unit_type=UnitType.ERROR_NODE,
                query_embedding=embedding,
                min_cosine=ERROR_DEDUP_MIN_COSINE,
                error_category=candidate.error_category,
            )
            if duplicate is not None:
                existing_unit, _sim = duplicate
                new_example = candidate.context_example.strip() or candidate.original_span.strip()
                examples = [*existing_unit.context_examples, new_example][
                    -MAX_CONTEXT_EXAMPLES_FIFO:
                ]
                merged_stage = (
                    MemoryStage.DECLARATIVE
                    if existing_unit.memory_stage == MemoryStage.PROCEDURAL
                    else existing_unit.memory_stage
                )
                merged = existing_unit.model_copy(
                    update={
                        "occurrence_count": existing_unit.occurrence_count + 1,
                        "context_examples": examples,
                        "feedback_state": FeedbackState.DETECTED,
                        "attempt_count": 0,
                        "recast_shown": False,
                        "memory_stage": merged_stage,
                        "updated_at": now_utc,
                    }
                )
                await self._repository.update_learning_unit(merged)
                report.error_nodes_merged += 1
                continue

            if (
                report.error_nodes_created >= MAX_ERROR_NODES_PER_SESSION
                or remaining_daily_budget <= 0
            ):
                report.error_nodes_discarded += 1
                report.discard_reasons.append("session_or_daily_error_cap")
                continue

            initial_d0 = FSRSSchedulerService.compute_initial_difficulty(
                salience_level=candidate.salience_level.value
            )
            example_text = candidate.context_example.strip() or candidate.original_span.strip()
            new_error = LearningUnitDocument(
                user_id=payload.user_id,
                unit_type=UnitType.ERROR_NODE,
                cefr_band=payload.user_cefr_band,
                origin_mode=payload.session_mode,
                canonical_text=candidate.normalized_pattern.strip() or candidate.original_span,
                original_span=candidate.original_span.strip(),
                target_correction=candidate.target_correction.strip(),
                abstract_rule=candidate.abstract_rule.strip() or candidate.error_category.value,
                contrastive_explanation=(
                    candidate.contrastive_explanation.strip()
                    or f"Adjust the {candidate.error_category.value.replace('_', ' ')} structure."
                ),
                error_category=candidate.error_category,
                salience_level=candidate.salience_level,
                noticed=True,
                feedback_state=FeedbackState.DETECTED,
                attempt_count=0,
                occurrence_count=1,
                context_examples=[example_text],
                memory_stage=MemoryStage.DECLARATIVE,
                fsrs=FSRSCardState(
                    due_at=now_utc,
                    stability=0.0,
                    difficulty=initial_d0,
                    fsrs_state=0,
                ),
                embedding_text=emb_text,
                embedding=embedding,
                created_at=now_utc,
                updated_at=now_utc,
            )
            await self._repository.upsert_learning_unit(new_error)
            report.error_nodes_created += 1
            remaining_daily_budget -= 1

        # 2. Filter candidate ActiveChunks
        user_rank = CEFR_ORDER.get(payload.user_cefr_band.upper(), 4)
        for chunk in payload.candidate_chunks:
            chunk_tokens = len(_tokenize(chunk.canonical_text))
            anchor_tokens = len(_tokenize(chunk.user_anchor_sentence))
            chunk_rank = CEFR_ORDER.get(chunk.cefr_band.upper(), user_rank)

            if not chunk.noticed or not chunk.used_without_recast:
                report.active_chunks_discarded += 1
                report.discard_reasons.append("chunk_unnoticed_or_recast")
                continue
            if chunk_tokens < 2 or chunk_tokens > 12:
                report.active_chunks_discarded += 1
                report.discard_reasons.append("chunk_token_bounds")
                continue
            if anchor_tokens < 6:
                report.active_chunks_discarded += 1
                report.discard_reasons.append("chunk_anchor_too_short")
                continue
            if chunk_rank < user_rank - 1:
                report.active_chunks_discarded += 1
                report.discard_reasons.append("chunk_trivial_cefr")
                continue

            emb_text = self._build_chunk_embedding_text(chunk)
            embedding = (await self._embedding_provider.embed_texts([emb_text]))[0]
            duplicate = await self._repository.find_similar_learning_unit(
                user_id=payload.user_id,
                unit_type=UnitType.ACTIVE_CHUNK,
                query_embedding=embedding,
                min_cosine=CHUNK_DEDUP_MIN_COSINE,
            )
            if duplicate is not None:
                existing_chunk, _sim = duplicate
                merged_chunk = existing_chunk.model_copy(
                    update={
                        "last_used_at": now_utc,
                        "updated_at": now_utc,
                        "user_anchor_sentence": (
                            existing_chunk.user_anchor_sentence or chunk.user_anchor_sentence
                        ),
                    }
                )
                await self._repository.update_learning_unit(merged_chunk)
                report.active_chunks_merged += 1
                continue

            if (
                report.active_chunks_created >= MAX_ACTIVE_CHUNKS_PER_SESSION
                or remaining_daily_budget <= 0
            ):
                report.active_chunks_discarded += 1
                report.discard_reasons.append("session_or_daily_chunk_cap")
                continue

            initial_d0 = FSRSSchedulerService.compute_initial_difficulty(
                salience_level=chunk.salience_level.value
            )
            new_chunk = LearningUnitDocument(
                user_id=payload.user_id,
                unit_type=UnitType.ACTIVE_CHUNK,
                cefr_band=chunk.cefr_band,
                origin_mode=payload.session_mode,
                canonical_text=chunk.canonical_text.strip(),
                syntactic_frame=chunk.syntactic_frame.strip(),
                user_anchor_sentence=chunk.user_anchor_sentence.strip(),
                salience_level=chunk.salience_level,
                noticed=True,
                feedback_state=None,
                memory_stage=MemoryStage.DECLARATIVE,
                fsrs=FSRSCardState(
                    due_at=now_utc,
                    stability=0.0,
                    difficulty=initial_d0,
                    fsrs_state=0,
                ),
                embedding_text=emb_text,
                embedding=embedding,
                created_at=now_utc,
                updated_at=now_utc,
                last_used_at=now_utc,
            )
            await self._repository.upsert_learning_unit(new_chunk)
            report.active_chunks_created += 1
            remaining_daily_budget -= 1

        # 3. Persist exactly 1 structured EpisodicSummary
        merged_categories: list[str] = list(top_categories_seen)
        for pre_cat in payload.pre_recorded_error_categories:
            if pre_cat not in merged_categories:
                merged_categories.append(pre_cat)
        top_categories = merged_categories[:3]
        friction_flag = report.error_nodes_created >= 3 or len(merged_categories) >= 3
        summary_emb_text = self._build_episodic_embedding_text(
            payload=payload,
            top_categories=top_categories,
            friction_flag=friction_flag,
        )
        summary_embedding = (await self._embedding_provider.embed_texts([summary_emb_text]))[0]
        summary = EpisodicSummaryDocument(
            user_id=payload.user_id,
            session_id=payload.session_id,
            modality=payload.modality,
            genre_pair=f"{payload.session_mode}:{payload.session_track}",
            topic_tags=list(payload.topic_tags),
            top_error_categories=top_categories,
            fluency_metrics=dict(payload.fluency_metrics),
            friction_flag=friction_flag,
            is_archived=False,
            embedding_text=summary_emb_text,
            embedding=summary_embedding,
            created_at=now_utc,
        )
        await self._repository.upsert_episodic_summary(summary)
        report.episodic_summary_saved = True
        return report
