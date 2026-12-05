"""Deterministic Stage 1 HintLeakGuard, fallback templates, and Stage 2 anti-copy metrics."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Literal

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

# Real, grammatically insertable sentence starters per category (never meta-labels).
_CATEGORY_WORD_BANK_NOVICE: dict[ErrorCategory, tuple[str, ...]] = {
    ErrorCategory.VERB_TENSE: ("Yesterday I", "Last week I", "Every day I"),
    ErrorCategory.PREPOSITION: ("Today I", "At home, I", "With my team, I"),
    ErrorCategory.LEXICAL_COLLOCATION: ("Every day I", "Today we", "In my job, I"),
    ErrorCategory.SYNTAX_ORDER: ("I usually", "I always", "Today I"),
    ErrorCategory.SUBJECT_VERB_AGREEMENT: ("My friend", "My family", "Every day she"),
    ErrorCategory.ARTICLE_DETERMINER: ("I have a", "Today I need a", "I saw the"),
    ErrorCategory.CONDITIONAL_MODALITY: (
        "If I have time, I",
        "Today I can",
        "Tomorrow I will",
    ),
    ErrorCategory.MORPHOLOGICAL_INFLECTION: (
        "Every day I",
        "On weekends I",
        "In the morning, I",
    ),
    ErrorCategory.PRONUNCIATION_INTELLIGIBILITY: ("Today I", "I think that", "For example, I"),
}

_CATEGORY_WORD_BANK_INTERMEDIATE: dict[ErrorCategory, tuple[str, ...]] = {
    ErrorCategory.VERB_TENSE: ("Yesterday,", "Since last year,", "Recently,"),
    ErrorCategory.PREPOSITION: ("With my team,", "During the project,", "In my view,"),
    ErrorCategory.LEXICAL_COLLOCATION: ("In practice,", "Our team", "As a result,"),
    ErrorCategory.SYNTAX_ORDER: ("I usually", "In that moment,", "Before the meeting,"),
    ErrorCategory.SUBJECT_VERB_AGREEMENT: ("Each person", "My team", "Our system"),
    ErrorCategory.ARTICLE_DETERMINER: ("We built a", "The main goal is", "That approach"),
    ErrorCategory.CONDITIONAL_MODALITY: ("If we had time, we", "We could", "I would"),
    ErrorCategory.MORPHOLOGICAL_INFLECTION: (
        "After we finished,",
        "Every week I",
        "At work, I",
    ),
    ErrorCategory.PRONUNCIATION_INTELLIGIBILITY: (
        "The key point is",
        "In short,",
        "For example,",
    ),
}


def build_word_bank_cues(
    error_category: ErrorCategory,
    *,
    cefr_band: str = "B2",
) -> list[str]:
    """Return real, click-to-insert English sentence starters calibrated to CEFR band."""
    band = cefr_band.strip().upper()
    bank = (
        _CATEGORY_WORD_BANK_NOVICE
        if band in {"PRE_A1", "A1", "A2"}
        else _CATEGORY_WORD_BANK_INTERMEDIATE
    )
    return list(bank.get(error_category, ("Today I", "Every day I", "In my routine, I")))


def build_tab_feedback_note_pt(
    *,
    energy_mood_state: str = "stable",
    cefr_band: str = "B2",
    stage: Literal["stage_1_prompt", "stage_2_recast"] = "stage_1_prompt",
    is_retry: bool = False,
) -> str:
    """Return calm PT-BR guidance tailored to TAB energy mood, CEFR band, and feedback stage."""
    band = cefr_band.strip().upper()
    is_novice = band in {"PRE_A1", "A1", "A2"}
    if stage == "stage_1_prompt":
        if energy_mood_state == "low_energy":
            return (
                "Tudo bem ir devagar hoje. A pista acima já vem com mais ajuda: use um "
                "início abaixo e tente ajustar só a parte destacada. Se preferir, você "
                "pode pedir para ver a resposta."
            )
        return (
            "Sem pressa nem cronômetro: observe a pista acima, use um início abaixo se "
            "ajudar e tente ajustar a frase do seu jeito."
        )
    if is_novice:
        if is_retry:
            return (
                "Sem pressão: clique em um início abaixo para começar a frase e complete "
                "aplicando o mesmo padrão da Forma Natural (mínimo 5 palavras no total)."
            )
        return (
            "Tudo bem travar nessa estrutura: veja a Forma Natural acima, clique em um "
            "início abaixo se quiser e complete uma frase curta sua (mínimo 5 palavras)."
        )
    if energy_mood_state == "low_energy":
        return (
            "Tudo bem travar nessa estrutura. Use a Forma Natural acima como apoio e, "
            "quando puder, crie uma frase sua com calma."
        )
    return (
        "Sem pressa: use a Forma Natural acima como referência e escreva uma frase "
        "original nova (>= 5 palavras) aplicando a mesma estrutura em outro contexto."
    )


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


def filter_safe_word_bank_cues(
    cues: Sequence[str] | None,
    original_span: str,
    target_correction: str,
) -> list[str]:
    """Filter Stage 1 word-bank cues so none leak target_correction tokens."""
    if not cues:
        return []
    orig_tokens = set(tokenize_normalized(original_span))
    target_tokens = tokenize_normalized(target_correction)
    sensitive_tokens = {
        tok
        for tok in target_tokens
        if tok not in orig_tokens and tok not in METALINGUISTIC_ALLOWLIST
    }
    safe_cues: list[str] = []
    for raw_cue in cues:
        cleaned = raw_cue.strip()
        if not cleaned:
            continue
        if leaks_target(cleaned, original_span, target_correction):
            continue
        cue_tokens = set(tokenize_normalized(cleaned))
        if sensitive_tokens and not cue_tokens.isdisjoint(sensitive_tokens):
            continue
        safe_cues.append(cleaned)
    return safe_cues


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
