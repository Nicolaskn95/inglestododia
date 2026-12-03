"""Deterministic Stage 1 HintLeakGuard, fallback templates, and Stage 2 anti-copy metrics."""

from __future__ import annotations

import re
from collections.abc import Mapping

from core.exceptions import SecurityInvariantError
from features.feedback_loop.schemas import ErrorCategory

_TOKEN_RE = re.compile(r"[a-zA-Z0-9']+")

METALINGUISTIC_ALLOWLIST: frozenset[str] = frozenset(
    {
        "past",
        "present",
        "future",
        "tense",
        "verb",
        "preposition",
        "article",
        "plural",
        "singular",
        "noun",
        "subject",
        "clause",
        "modal",
        "auxiliary",
        "conditional",
        "order",
        "word",
        "form",
        "pronoun",
        "adverb",
        "adjective",
        "infinitive",
        "participle",
        "gerund",
        "time",
        "frame",
        "action",
        "event",
        "sentence",
        "phrase",
        "english",
        "irregular",
        "ending",
        "agreement",
        "determiner",
        "number",
        "person",
        "structure",
        "natural",
    }
)

# Functional articles/conjunctions excluded from lexical novelty comparison
# so trivial article swaps cannot bypass the Stage 2 anti-copy guard.
_ANTI_COPY_STOPWORDS: frozenset[str] = frozenset(
    {"a", "an", "the", "and", "or", "but", "of", "this", "that", "these", "those"}
)

FALLBACK_HINT_TEMPLATES: dict[ErrorCategory, str] = {
    ErrorCategory.VERB_TENSE: (
        "Check the verb tense in the highlighted span—does it match the exact time "
        "frame of the event?"
    ),
    ErrorCategory.PREPOSITION: (
        "Check the preposition linking these two words; try a more natural pairing in English."
    ),
    ErrorCategory.LEXICAL_COLLOCATION: (
        "One word in the highlighted expression does not pair naturally in English—"
        "try rephrasing that combination."
    ),
    ErrorCategory.SYNTAX_ORDER: (
        "Check the word order in the highlighted clause and rearrange it into "
        "standard English structure."
    ),
    ErrorCategory.SUBJECT_VERB_AGREEMENT: (
        "Check whether the verb form agrees in number and person with its subject."
    ),
    ErrorCategory.ARTICLE_DETERMINER: (
        "Check the article or determiner before the noun in the highlighted span."
    ),
    ErrorCategory.CONDITIONAL_MODALITY: (
        "Check the auxiliary or verb form required by this conditional/modal structure."
    ),
    ErrorCategory.MORPHOLOGICAL_INFLECTION: (
        "Check the word ending or irregular form used in the highlighted span."
    ),
    ErrorCategory.PRONUNCIATION_INTELLIGIBILITY: (
        "One key word in that phrase wasn't clear enough to distinguish the meaning—"
        "could you say that sentence again?"
    ),
}


def tokenize_normalized(text: str) -> list[str]:
    """Extract lowercase alphanumeric/apostrophe word tokens."""
    return [tok.lower() for tok in _TOKEN_RE.findall(text)]


def normalize_text(text: str) -> str:
    """Normalize text to single-spaced lowercase tokens without punctuation."""
    return " ".join(tokenize_normalized(text))


def _contains_contiguous_subsequence(haystack: list[str], needle: list[str]) -> bool:
    if not needle or len(needle) > len(haystack):
        return False
    span = len(needle)
    return any(haystack[idx : idx + span] == needle for idx in range(len(haystack) - span + 1))


def leaks_target(hint_prompt: str, original_span: str, target_correction: str) -> bool:
    """Return True if hint_prompt leaks target_correction or its corrective token diff."""
    norm_hint = normalize_text(hint_prompt)
    norm_target = normalize_text(target_correction)
    if norm_target and norm_target in norm_hint:
        return True

    hint_tokens = tokenize_normalized(hint_prompt)
    orig_token_set = set(tokenize_normalized(original_span))
    target_tokens = tokenize_normalized(target_correction)

    delta_tokens = [tok for tok in target_tokens if tok not in orig_token_set]
    if not delta_tokens:
        return False

    # Allow if every delta token is purely a generic metalinguistic label.
    if all(tok in METALINGUISTIC_ALLOWLIST for tok in delta_tokens):
        return False

    return _contains_contiguous_subsequence(hint_tokens, delta_tokens)


def assert_hint_does_not_leak(
    hint_prompt: str,
    original_span: str,
    target_correction: str,
) -> None:
    """Raise SecurityInvariantError if hint_prompt leaks target_correction."""
    if leaks_target(hint_prompt, original_span, target_correction):
        raise SecurityInvariantError(
            "Stage 1 hint_prompt leaked target_correction tokens.",
            code="STAGE1_HINT_LEAK_DETECTED",
        )


def sanitize_hint_prompt_with_audit(
    hint_prompt: str,
    original_span: str,
    target_correction: str,
    error_category: ErrorCategory | str,
) -> tuple[str, bool]:
    """Return (safe_hint, was_intercepted), substituting the fallback template on leak."""
    if not hint_prompt.strip() or leaks_target(hint_prompt, original_span, target_correction):
        category = (
            error_category
            if isinstance(error_category, ErrorCategory)
            else ErrorCategory(error_category)
        )
        return FALLBACK_HINT_TEMPLATES[category], True
    return hint_prompt.strip(), False


def sanitize_hint_prompt(
    hint_prompt: str,
    original_span: str,
    target_correction: str,
    error_category: ErrorCategory | str,
) -> str:
    """Return a guaranteed leak-free Stage 1 hint_prompt."""
    safe_hint, _ = sanitize_hint_prompt_with_audit(
        hint_prompt=hint_prompt,
        original_span=original_span,
        target_correction=target_correction,
        error_category=error_category,
    )
    return safe_hint


def _anti_copy_token_set(text: str) -> set[str]:
    tokens = tokenize_normalized(text)
    filtered = {tok for tok in tokens if tok not in _ANTI_COPY_STOPWORDS}
    return filtered if filtered else set(tokens)


def compute_lexical_novelty_ratio(submission: str, target_correction: str) -> float:
    """Compute |T_sub - T_rec| / max(|T_sub|, 1) for Stage 2 anti-copy enforcement."""
    sub_set = _anti_copy_token_set(submission)
    rec_set = _anti_copy_token_set(target_correction)
    if not sub_set:
        return 0.0
    novel_count = len(sub_set - rec_set)
    return novel_count / max(len(sub_set), 1)


def compute_jaccard_token_overlap(submission: str, target_correction: str) -> float:
    """Compute |T_sub ∩ T_rec| / max(|T_sub ∪ T_rec|, 1) for Stage 2 anti-copy enforcement."""
    sub_set = _anti_copy_token_set(submission)
    rec_set = _anti_copy_token_set(target_correction)
    union = sub_set | rec_set
    if not union:
        return 0.0
    return len(sub_set & rec_set) / max(len(union), 1)


def assert_no_target_leak_in_payload(
    attempt_count: int,
    payload: Mapping[str, object],
) -> None:
    """Layer-4 serializer invariant: forbid target_correction while attempt_count <= 1."""
    if attempt_count <= 1 and (
        "target_correction" in payload or "contrastive_explanation" in payload
    ):
        raise SecurityInvariantError(
            "Security invariant violated: target_correction present while attempt_count <= 1.",
            code="STAGE1_PAYLOAD_LEAK_BLOCKED",
        )
