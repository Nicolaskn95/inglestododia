"""Schmidt Noticing Engine: zero-L1 gloss sanitizer, highlight mapping, and 120s window (§3.3)."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

from core.clock import ClockPort
from core.exceptions import NoticingWindowExpiredError, ResourceNotFoundError
from features.memory_rag.schemas import (
    HighlightStyle,
    NoticingActivateResponse,
    NoticingAnnotationBatch,
    NoticingConfirmRequest,
    NoticingConfirmResponse,
    NoticingSpan,
    SalienceLevel,
)

if TYPE_CHECKING:
    from features.memory_rag.repository import MemoryRAGRepositoryPort

NOTICING_CONFIRM_WINDOW_SECONDS: float = 120.0
MAX_NOTICING_SPANS: int = 5
MAX_HIGHLIGHTED_TOKEN_RATIO: float = 0.15

_TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")
_PT_EXPLICIT_PATTERN = re.compile(
    r"(?i)(em\s+portugu[eê]s|significa|tradu[cç][aã]o|equivale\s+a|quer\s+dizer|=)"
)
_PT_DIACRITIC_PATTERN = re.compile(r"[áàâãéêíóôõúçÁÀÂÃÉÊÍÓÔÕÚÇ]")
_PT_STOPWORD_PATTERN = re.compile(
    r"(?i)\b(voc[eê]|porque|tamb[eé]m|ent[aã]o|n[aã]o|s[aã]o|est[aá]|est[aã]o|para|isto|isso)\b"
)

LOW_SALIENCE_SET: frozenset[SalienceLevel] = frozenset(
    {
        SalienceLevel.BOUND,
        SalienceLevel.CONTRACTED,
        SalienceLevel.HOMOPHONOUS,
    }
)


def count_tokens(text: str) -> int:
    """Count normalized word tokens in text."""
    return len(_TOKEN_RE.findall(text))


def contains_direct_translation_pt(text: str | None) -> bool:
    """Detect Portuguese direct translations, glosses, or '=' equivalences in L2-only fields."""
    if not text:
        return False
    return bool(
        _PT_EXPLICIT_PATTERN.search(text)
        or _PT_DIACRITIC_PATTERN.search(text)
        or _PT_STOPWORD_PATTERN.search(text)
    )


def resolve_highlight_style(
    salience_level: SalienceLevel,
    *,
    is_error_gap: bool = False,
) -> HighlightStyle:
    """Deterministically map salience_level and gap status to visual HighlightStyle."""
    if is_error_gap:
        return HighlightStyle.HIGHLIGHT_AMBER_GAP
    if salience_level in LOW_SALIENCE_SET:
        return HighlightStyle.UNDERLINE_DOTTED_BOLD
    return HighlightStyle.PILL_OUTLINE_STRUCTURAL


def _priority_key(span: NoticingSpan, is_error_gap: bool) -> tuple[int, int]:
    if is_error_gap:
        rank = 0
    elif span.salience_level in LOW_SALIENCE_SET:
        rank = 1
    else:
        rank = 2
    return (rank, span.start_char)


class NoticingEngine:
    """Enforces Schmidt Noticing guardrails: zero L1 translation, <=15% budget, 120s window."""

    def sanitize_span(
        self,
        span: NoticingSpan,
        *,
        is_error_gap: bool = False,
        fallback_tag: str = "[structural_focus]",
    ) -> NoticingSpan:
        """Sanitize a single NoticingSpan to enforce visual style and zero-L1 gloss."""
        enforced_style = resolve_highlight_style(span.salience_level, is_error_gap=is_error_gap)
        structural_tag = span.structural_tag
        contrastive_l2_pair = span.contrastive_l2_pair

        if contains_direct_translation_pt(structural_tag):
            structural_tag = fallback_tag
        if contains_direct_translation_pt(contrastive_l2_pair):
            contrastive_l2_pair = None

        return span.model_copy(
            update={
                "highlight_style": enforced_style,
                "structural_tag": structural_tag,
                "contrastive_l2_pair": contrastive_l2_pair,
            }
        )

    def build_annotation_batch(
        self,
        full_text: str,
        candidate_spans: Sequence[NoticingSpan],
        *,
        error_gap_span_ids: set[UUID] | None = None,
    ) -> NoticingAnnotationBatch:
        """Build a validated NoticingAnnotationBatch enforcing <=15% token budget and <=5 spans."""
        gap_ids = error_gap_span_ids or set()
        total_tokens = max(count_tokens(full_text), 1)
        max_highlighted_tokens = math.floor(total_tokens * MAX_HIGHLIGHTED_TOKEN_RATIO)

        sanitized = [
            self.sanitize_span(span, is_error_gap=(span.span_id in gap_ids))
            for span in candidate_spans
        ]
        prioritized = sorted(
            sanitized,
            key=lambda s: _priority_key(s, s.span_id in gap_ids),
        )

        selected: list[NoticingSpan] = []
        used_tokens = 0
        for span in prioritized:
            if len(selected) >= MAX_NOTICING_SPANS:
                break
            span_tokens = max(count_tokens(span.surface_text), 1)
            if used_tokens + span_tokens <= max_highlighted_tokens:
                selected.append(span)
                used_tokens += span_tokens

        selected.sort(key=lambda s: s.start_char)
        return NoticingAnnotationBatch(
            allow_direct_translation=False,
            max_highlighted_token_pct=15,
            spans=selected,
        )

    def extract_default_noticing_spans(
        self,
        support_text: str,
    ) -> NoticingAnnotationBatch:
        """Extract deterministic structural noticing spans from support_text without L1 gloss."""
        candidates: list[NoticingSpan] = []
        patterns: list[tuple[str, SalienceLevel, str, str | None]] = [
            (
                r"\bwho'd\b",
                SalienceLevel.CONTRACTED,
                "[contraction: who'd]",
                "who'd -> who had vs. who would",
            ),
            (
                r"\byou've\b",
                SalienceLevel.CONTRACTED,
                "[have + past participle]",
                "you've -> you have (present perfect)",
            ),
            (
                r"\bresponsible for\b",
                SalienceLevel.SALIENT,
                "[adjective + preposition]",
                "responsible for + noun/gerund",
            ),
            (
                r"\bschedule a meeting\b",
                SalienceLevel.SALIENT,
                "[verb + noun collocation]",
                "schedule/hold a meeting (not make a meeting)",
            ),
        ]
        for pattern, salience, tag, contrastive in patterns:
            match = re.search(pattern, support_text, flags=re.IGNORECASE)
            if match is not None:
                candidates.append(
                    NoticingSpan(
                        start_char=match.start(),
                        end_char=match.end(),
                        surface_text=match.group(0),
                        salience_level=salience,
                        highlight_style=resolve_highlight_style(salience),
                        structural_tag=tag,
                        contrastive_l2_pair=contrastive,
                        requires_noticing_check=True,
                    )
                )
        return self.build_annotation_batch(support_text, candidates)

    async def confirm_noticing(
        self,
        *,
        user_id: UUID,
        span_id: UUID,
        request: NoticingConfirmRequest,
        repository: MemoryRAGRepositoryPort,
        clock: ClockPort,
    ) -> NoticingConfirmResponse:
        """Confirm active Noticing within the 120s window and unlock FSRS eligibility."""
        _ = request.user_response
        span_record = await repository.get_noticing_span(user_id=user_id, span_id=span_id)
        if span_record is None:
            raise ResourceNotFoundError(
                f"Noticing span '{span_id}' was not found.",
                details={"span_id": str(span_id)},
            )

        now_utc = clock.now_utc()
        elapsed_seconds = (now_utc - span_record.presented_at).total_seconds()
        if elapsed_seconds > NOTICING_CONFIRM_WINDOW_SECONDS:
            raise NoticingWindowExpiredError(
                "Noticing confirmation window (120s) has expired.",
                details={"elapsed_seconds": round(elapsed_seconds, 2), "window_seconds": 120},
            )

        updated_span = await repository.mark_noticing_confirmed(
            user_id=user_id,
            span_id=span_id,
            confirmed_at=now_utc,
        )
        assert updated_span is not None

        fsrs_eligible = False
        if updated_span.unit_id is not None:
            unit = await repository.get_learning_unit(user_id=user_id, unit_id=updated_span.unit_id)
            if unit is not None:
                updated_unit = unit.model_copy(update={"noticed": True, "updated_at": now_utc})
                await repository.update_learning_unit(updated_unit)
                fsrs_eligible = True

        return NoticingConfirmResponse(
            span_id=span_id,
            unit_id=updated_span.unit_id,
            noticed=True,
            confirmed_at=now_utc,
            fsrs_eligible=fsrs_eligible,
        )

    async def activate_session_spans(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        repository: MemoryRAGRepositoryPort,
        clock: ClockPort,
    ) -> NoticingActivateResponse:
        """Start the 120s timer once for unactivated scenario spans and report remaining secs."""
        now_utc = clock.now_utc()
        spans = await repository.activate_session_noticing_spans(
            user_id=user_id,
            session_id=session_id,
            now_utc=now_utc,
        )
        remaining_by_span: dict[str, int] = {}
        for span in spans:
            if span.confirmed:
                remaining_by_span[str(span.span_id)] = 0
                continue
            elapsed = max(0.0, (now_utc - span.presented_at).total_seconds())
            remaining_by_span[str(span.span_id)] = max(
                0,
                math.floor(NOTICING_CONFIRM_WINDOW_SECONDS - elapsed),
            )
        return NoticingActivateResponse(
            session_id=session_id,
            remaining_seconds_by_span=remaining_by_span,
        )
