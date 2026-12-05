"""TAB cognitive-adaptation pure rules, blocking, semantic clustering, and DTOs."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from core.gemini_client import TabPromptContext
from features.feedback_loop.hint_guard import (
    build_tab_feedback_note_pt,
    build_word_bank_cues,
)
from features.feedback_loop.schemas import ErrorCategory
from features.memory_rag.schemas import ContextPoolItem

EnergyMoodState = Literal["low_energy", "stable", "accelerated"]

TAB_COMPASSIONATE_GRACE_DAYS: int = 3
TAB_MAX_NEW_UNITS_PER_DAY: int = 4
TAB_PACING_GUARD_SESSIONS_THRESHOLD: int = 2
TAB_MAX_BLOCKED_TARGET_ITEMS: int = 2
TAB_MAX_CLUSTER_ITEMS: int = 4

_DEFAULT_CLUSTERS_BY_TRACK: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "hr_interview": (
        (
            "Context & Situation",
            ("In my previous role", "At that time", "The main challenge was", "With my team"),
        ),
        (
            "Action & Result",
            ("I took ownership of", "We decided to", "As a result"),
        ),
    ),
    "tech_interview": (
        (
            "Architecture Trade-offs",
            ("From a scalability standpoint", "Weigh the trade-offs", "In production"),
        ),
        (
            "Incident & Coordination",
            ("Narrow down the root cause", "Under heavy load", "Align stakeholders early"),
        ),
    ),
    "curated_topics": (
        (
            "Expressing Perspective",
            ("From my point of view", "In daily practice", "For example"),
        ),
        (
            "Connecting Ideas",
            ("On the other hand", "As a result", "At the same time"),
        ),
    ),
    "free_topic": (
        (
            "Opening & Framing",
            ("In my experience", "One example is", "What stands out is"),
        ),
        (
            "Explaining Simply",
            ("In other words", "Because of that", "Over time"),
        ),
    ),
}

_NOVICE_A1_CLUSTERS_BY_TRACK: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "hr_interview": (
        (
            "Apresentação Simples (A1)",
            ("My name is", "I work with", "I live in", "I want to learn"),
        ),
        (
            "Rotina e Dia a Dia",
            ("Every day", "Today", "Because", "In the morning"),
        ),
    ),
    "tech_interview": (
        (
            "Meu Trabalho (A1)",
            ("I work with", "I use", "We test", "We fix"),
        ),
        (
            "Ligando Ideias Simples",
            ("Today", "Because", "So", "Every day"),
        ),
    ),
    "curated_topics": (
        (
            "Para Começar a Frase (A1)",
            ("I am", "I work", "I like", "I need"),
        ),
        (
            "Palavras do Dia a Dia",
            ("Today", "Every day", "Because", "For example"),
        ),
    ),
    "free_topic": (
        (
            "Para Começar a Frase (A1)",
            ("I am", "I like", "I have", "I want"),
        ),
        (
            "Explicando com Calma",
            ("Today", "Because", "In my routine", "For example"),
        ),
    ),
}

_NOVICE_A2_CLUSTERS_BY_TRACK: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "hr_interview": (
        (
            "Minha Experiência (A2)",
            ("In my job", "I worked on", "I helped my team", "I learned"),
        ),
        (
            "Ligando Ideias (A2)",
            ("Because", "So", "First", "After that"),
        ),
    ),
    "tech_interview": (
        (
            "Ações Técnicas Simples (A2)",
            ("We used", "I checked", "The problem was", "We fixed"),
        ),
        (
            "Ordem e Motivo (A2)",
            ("First", "Then", "Because", "So"),
        ),
    ),
    "curated_topics": (
        (
            "Ações do Dia (A2)",
            ("Usually", "Yesterday", "I started", "I prefer"),
        ),
        (
            "Conectando Ideias (A2)",
            ("Because", "So", "For example", "After that"),
        ),
    ),
    "free_topic": (
        (
            "Abrindo a Ideia (A2)",
            ("I think that", "In my opinion", "One example is", "Yesterday"),
        ),
        (
            "Explicando Simples (A2)",
            ("Because", "So", "Usually", "After that"),
        ),
    ),
}

_NOVICE_A1_STARTERS_BY_TRACK: dict[str, tuple[str, ...]] = {
    "hr_interview": (
        "Hello, my name is ...",
        "I work with ... every day.",
        "My goal is to learn ...",
    ),
    "tech_interview": (
        "I use ... at work.",
        "My project helps people ...",
        "The problem was ..., so we fixed it.",
    ),
    "curated_topics": (
        "Today I feel good because ...",
        "In my day, I usually ...",
        "I like ... because it is ...",
    ),
    "free_topic": (
        "My name is ..., and I live in ...",
        "Today I want to talk about ...",
        "I like ... every day because ...",
    ),
}

_NOVICE_A2_STARTERS_BY_TRACK: dict[str, tuple[str, ...]] = {
    "hr_interview": (
        "In my current job, I work on...",
        "One task I finished was...",
        "I want this role because...",
    ),
    "tech_interview": (
        "First, I checked ... because...",
        "We had a problem with ..., so we...",
        "I chose this tool because...",
    ),
    "curated_topics": (
        "Yesterday I went to...",
        "In my daily routine, I usually...",
        "I really like ... because...",
    ),
    "free_topic": (
        "Today I want to talk about ... because...",
        "One simple example from my week is...",
        "In my daily life, I usually...",
    ),
}

_NOVICE_A1_STARTERS_BY_FOCUS: dict[str, tuple[str, ...]] = {
    "verb_tense": (
        "Yesterday I worked on...",
        "Last week I went to...",
        "Today I am learning...",
    ),
    "preposition": (
        "I work at...",
        "I live in...",
        "We talked about...",
    ),
    "lexical_collocation": (
        "I want to make a...",
        "Let's have a meeting at...",
        "I need to take a break.",
    ),
    "conditional_modality": (
        "I can help with...",
        "We should try to...",
        "If I have time, I will...",
    ),
    "syntax_order": (
        "I always study in the morning.",
        "She works at home today.",
        "We usually start at nine.",
    ),
    "subject_verb_agreement": (
        "I work every day.",
        "He works at home.",
        "She likes coffee.",
    ),
    "article_determiner": (
        "I have a simple plan.",
        "The book is on the table.",
        "This is an easy example.",
    ),
    "morphological_inflection": (
        "I finished my task today.",
        "We tested the new idea.",
        "They helped us a lot.",
    ),
    "pronunciation_intelligibility": (
        "Hello, my name is...",
        "Today I feel ready to...",
        "Please speak slowly, I am learning.",
    ),
}

_PHRASE_HINTS_PT: dict[str, str] = {
    # A1 starters
    "Hello, my name is ...": (
        'Significa: "Olá, meu nome é ..." · Ex.: "Hello, my name is Nicolas."'
    ),
    "I work with ... every day.": (
        'Significa: "Eu trabalho com ... todo dia." · Ex.: "I work with software every day."'
    ),
    "My goal is to learn ...": (
        'Significa: "Meu objetivo é aprender ..." · Ex.: "My goal is to learn English."'
    ),
    "I use ... at work.": ('Significa: "Eu uso ... no trabalho." · Ex.: "I use Python at work."'),
    "My project helps people ...": (
        'Significa: "Meu projeto ajuda as pessoas a ..."'
        ' · Ex.: "My project helps people save time."'
    ),
    "The problem was ..., so we fixed it.": (
        'Significa: "O problema era ..., então nós corrigimos."'
        ' · Ex.: "The problem was slow, so we fixed it."'
    ),
    "Today I feel good because ...": (
        'Significa: "Hoje eu me sinto bem porque ..."'
        ' · Ex.: "Today I feel good because I slept well."'
    ),
    "In my day, I usually ...": (
        'Significa: "No meu dia, eu normalmente ..."'
        ' · Ex.: "In my day, I usually study in the morning."'
    ),
    "I like ... because it is ...": (
        'Significa: "Eu gosto de ... porque é ..." · Ex.: "I like reading because it is calm."'
    ),
    "My name is ..., and I live in ...": (
        'Significa: "Meu nome é ..., e eu moro em ..."'
        ' · Ex.: "My name is Flávia, and I live in Brazil."'
    ),
    "Today I want to talk about ...": (
        'Significa: "Hoje eu quero falar sobre ..." · Ex.: "Today I want to talk about my routine."'
    ),
    "I like ... every day because ...": (
        'Significa: "Eu gosto de ... todo dia porque ..."'
        ' · Ex.: "I like music every day because it helps me relax."'
    ),
    # A1 clusters
    "My name is": 'Significa: "Meu nome é" · Ex.: "My name is Nicolas."',
    "I work with": 'Significa: "Eu trabalho com" · Ex.: "I work with technology."',
    "I live in": 'Significa: "Eu moro em" · Ex.: "I live in São Paulo."',
    "I want to learn": 'Significa: "Eu quero aprender" · Ex.: "I want to learn simple phrases."',
    "I am": 'Significa: "Eu sou / Eu estou" · Ex.: "I am calm today."',
    "I work": 'Significa: "Eu trabalho" · Ex.: "I work from home."',
    "I like": 'Significa: "Eu gosto" · Ex.: "I like coffee in the morning."',
    "I need": 'Significa: "Eu preciso" · Ex.: "I need a short break."',
    "I have": 'Significa: "Eu tenho" · Ex.: "I have a meeting today."',
    "I want": 'Significa: "Eu quero" · Ex.: "I want to practice English."',
    "I use": 'Significa: "Eu uso" · Ex.: "I use a notebook to study."',
    "We test": 'Significa: "Nós testamos" · Ex.: "We test the code today."',
    "We fix": 'Significa: "Nós corrigimos" · Ex.: "We fix small errors together."',
    "Today": 'Significa: "Hoje" · Ex.: "Today I have time to practice."',
    "Every day": 'Significa: "Todo dia" · Ex.: "I read a little every day."',
    "Because": 'Significa: "Porque (explicação)" · Ex.: "I like this because it is clear."',
    "For example": 'Significa: "Por exemplo" · Ex.: "For example, I walk after lunch."',
    "In the morning": 'Significa: "De manhã" · Ex.: "I drink water in the morning."',
    "In my routine": 'Significa: "Na minha rotina" · Ex.: "In my routine, I sleep early."',
    "So": 'Significa: "Então / Por isso" · Ex.: "I was tired, so I rested."',
    # A1 focus starters
    "Yesterday I worked on...": (
        'Significa: "Ontem eu trabalhei em..." · Ex.: "Yesterday I worked on my project."'
    ),
    "Last week I went to...": (
        'Significa: "Semana passada eu fui para..." · Ex.: "Last week I went to the office."'
    ),
    "Today I am learning...": (
        'Significa: "Hoje eu estou aprendendo..." · Ex.: "Today I am learning new verbs."'
    ),
    "I work at...": 'Significa: "Eu trabalho em/no..." · Ex.: "I work at a tech company."',
    "I live in...": 'Significa: "Eu moro em..." · Ex.: "I live in a quiet city."',
    "We talked about...": (
        'Significa: "Nós conversamos sobre..." · Ex.: "We talked about the plan."'
    ),
    "Hello, my name is...": 'Significa: "Olá, meu nome é..." · Ex.: "Hello, my name is Ana."',
    "Today I feel ready to...": (
        'Significa: "Hoje me sinto pronto(a) para..." · Ex.: "Today I feel ready to speak slowly."'
    ),
    "Please speak slowly, I am learning.": (
        'Significa: "Por favor fale devagar, estou aprendendo."'
        ' · Ex.: "Please speak slowly, I am learning."'
    ),
    # A2 extras
    "In my job": 'Significa: "No meu trabalho" · Ex.: "In my job, I talk to clients."',
    "I worked on": 'Significa: "Eu trabalhei em" · Ex.: "I worked on a new feature."',
    "I helped my team": (
        'Significa: "Eu ajudei minha equipe" · Ex.: "I helped my team finish early."'
    ),
    "I learned": 'Significa: "Eu aprendi" · Ex.: "I learned five new words."',
    "First": 'Significa: "Primeiro" · Ex.: "First, I organize my list."',
    "After that": 'Significa: "Depois disso" · Ex.: "After that, I take a break."',
    "Then": 'Significa: "Depois / Em seguida" · Ex.: "Then I write one sentence."',
    "Usually": 'Significa: "Normalmente" · Ex.: "Usually I wake up at seven."',
    "Yesterday": 'Significa: "Ontem" · Ex.: "Yesterday I studied for ten minutes."',
    "I started": 'Significa: "Eu comecei" · Ex.: "I started my English course this week."',
    "I prefer": 'Significa: "Eu prefiro" · Ex.: "I prefer short speaking turns."',
    "We used": 'Significa: "Nós usamos" · Ex.: "We used a simple tool."',
    "I checked": 'Significa: "Eu verifiquei" · Ex.: "I checked the schedule."',
    "The problem was": 'Significa: "O problema era" · Ex.: "The problem was clear."',
    "We fixed": 'Significa: "Nós corrigimos" · Ex.: "We fixed it quickly."',
    "I think that": 'Significa: "Eu acho que" · Ex.: "I think that practice helps."',
    "In my opinion": (
        'Significa: "Na minha opinião" · Ex.: "In my opinion, calm study works better."'
    ),
    "One example is": 'Significa: "Um exemplo é" · Ex.: "One example is my morning walk."',
    "Yesterday I went to...": (
        'Significa: "Ontem eu fui para..." · Ex.: "Yesterday I went to the park."'
    ),
    "In my daily routine, I usually...": (
        'Significa: "Na minha rotina diária, normalmente..."'
        ' · Ex.: "In my daily routine, I usually read at night."'
    ),
    "I really like ... because...": (
        'Significa: "Eu gosto muito de ... porque..."'
        ' · Ex.: "I really like music because it calms me down."'
    ),
    "Today I want to talk about ... because...": (
        'Significa: "Hoje quero falar sobre ... porque..."'
        ' · Ex.: "Today I want to talk about travel because I love beaches."'
    ),
    "One simple example from my week is...": (
        'Significa: "Um exemplo simples da minha semana é..."'
        ' · Ex.: "One simple example from my week is my Monday walk."'
    ),
    "In my daily life, I usually...": (
        'Significa: "No meu dia a dia, normalmente..."'
        ' · Ex.: "In my daily life, I usually cook dinner."'
    ),
    # Common B1+ clear usage examples (no abstract jargon!)
    "In my experience": 'Example: "In my experience, small habits work best."',
    "What stands out is": 'Example: "What stands out is how clear the plan is."',
    "In other words": 'Example: "In other words, we keep the task simple."',
    "Because of that": 'Example: "Because of that, we saved two hours."',
    "Over time": 'Example: "Over time, speaking feels easier."',
    "From my point of view": 'Example: "From my point of view, quality matters most."',
    "In daily practice": 'Example: "In daily practice, ten calm minutes are enough."',
    "On the other hand": 'Example: "On the other hand, rushing causes mistakes."',
    "As a result": 'Example: "As a result, the team delivered on time."',
    "At the same time": 'Example: "At the same time, we need rest."',
}

_STARTERS_BY_FOCUS: dict[str, tuple[str, ...]] = {
    "verb_tense": (
        "Yesterday, I started by...",
        "Last week, our team worked on...",
        "Since last year, I have noticed...",
    ),
    "preposition": (
        "I am responsible for...",
        "Our team focused on...",
        "When we arrived at...",
    ),
    "lexical_collocation": (
        "We decided to schedule...",
        "Our goal was to take ownership of...",
        "It helps us strike a balance between...",
    ),
    "conditional_modality": (
        "If we had more time, I would...",
        "If that happened again, we could...",
        "When that risk appears, we should...",
    ),
    "syntax_order": (
        "I usually start the day by...",
        "We always review the plan before...",
        "In that moment, I clearly explained...",
    ),
    "subject_verb_agreement": (
        "Each team member handles...",
        "Our systems process...",
        "My manager always checks...",
    ),
    "article_determiner": (
        "We built a simple plan for...",
        "The main priority was...",
        "That approach is an effective way to...",
    ),
    "morphological_inflection": (
        "After we tested the change...",
        "The team delivered...",
        "I carefully reviewed...",
    ),
    "pronunciation_intelligibility": (
        "Let me explain that simply: ...",
        "The key point is...",
        "In short, what happened was...",
    ),
}

_STARTERS_BY_TRACK: dict[str, tuple[str, ...]] = {
    "hr_interview": (
        "In that situation, my role was...",
        "The first step I took was...",
        "As a result, our team...",
    ),
    "tech_interview": (
        "The main constraint we faced was...",
        "We chose this option because...",
        "To keep it reliable, we...",
    ),
    "curated_topics": (
        "From my perspective, ...",
        "One real example from my week is...",
        "A simpler way to look at it is...",
    ),
    "free_topic": (
        "Something I notice about this is...",
        "In my own experience, ...",
        "What matters most to me here is...",
    ),
}


class TabSemanticClusterDTO(BaseModel):
    """Labeled group of 3-4 familiar expressions reducing working-memory switching."""

    model_config = ConfigDict(extra="forbid")

    category_label: str
    items: list[str]


class TabSessionAdaptationDTO(BaseModel):
    """Deterministic cognitive-accessibility parameters active for tab_support learners."""

    model_config = ConfigDict(extra="forbid")

    enabled: Literal[True] = True
    energy_mood_state: EnergyMoodState
    single_category_focus: str | None = None
    sentence_starters: list[str] = Field(default_factory=list)
    semantic_clusters: list[TabSemanticClusterDTO] = Field(default_factory=list)
    gentle_hint_support: bool = False
    hide_countdown_timer: bool = True
    enable_mindfulness_anchor: bool = True
    single_channel_recommended: bool = False
    break_checkpoint_after_sec: int | None = None
    pacing_guard_active: bool = False
    max_new_units_today: int = 4
    compassionate_streak_grace_days: int = TAB_COMPASSIONATE_GRACE_DAYS
    guidance_message_pt: str = ""
    cefr_band: str = "B2"
    show_l1_gloss: bool = False
    item_hints: dict[str, str] = Field(default_factory=dict)


def _resolve_item_category(item: ContextPoolItem) -> str:
    if item.unit.error_category is not None:
        return item.unit.error_category.value
    return "active_chunk"


def apply_single_category_blocking(
    target_items: Sequence[ContextPoolItem],
    *,
    pacing_guard_active: bool = False,
    max_items: int = TAB_MAX_BLOCKED_TARGET_ITEMS,
) -> list[ContextPoolItem]:
    """Filter target_items to <= 2 items of the same predominant category (0 if pacing guard)."""
    if pacing_guard_active or max_items <= 0 or not target_items:
        return []

    capped_limit = min(max_items, TAB_MAX_BLOCKED_TARGET_ITEMS)
    grouped: dict[str, list[ContextPoolItem]] = defaultdict(list)
    for item in target_items:
        grouped[_resolve_item_category(item)].append(item)

    predominant_category = min(
        grouped,
        key=lambda cat: (
            -len(grouped[cat]),
            -max(entry.rank_score for entry in grouped[cat]),
            cat,
        ),
    )
    chosen = sorted(
        grouped[predominant_category],
        key=lambda entry: (-entry.rank_score, str(entry.unit.unit_id)),
    )
    return chosen[:capped_limit]


def _chunk_items_bounded(
    items: list[str],
    max_size: int = TAB_MAX_CLUSTER_ITEMS,
) -> list[list[str]]:
    """Split a non-empty list into balanced chunks of at most `max_size` items."""
    if len(items) <= max_size:
        return [items]
    chunk_count = (len(items) + max_size - 1) // max_size
    base_size, remainder = divmod(len(items), chunk_count)
    chunks: list[list[str]] = []
    cursor = 0
    for idx in range(chunk_count):
        step = base_size + (1 if idx < remainder else 0)
        chunks.append(items[cursor : cursor + step])
        cursor += step
    return chunks


def build_semantic_clusters(
    consolidated_items: Sequence[ContextPoolItem],
    *,
    session_track: str,
    cefr_band: str = "B2",
    max_clusters: int = 3,
    max_items_per_cluster: int = TAB_MAX_CLUSTER_ITEMS,
) -> list[TabSemanticClusterDTO]:
    """Build labeled semantic clusters with at most 3-4 items per group calibrated by CEFR."""
    bounded_max = max(1, min(max_items_per_cluster, TAB_MAX_CLUSTER_ITEMS))
    normalized_cefr = cefr_band.strip().upper()
    if not consolidated_items:
        if normalized_cefr in {"PRE_A1", "A1"}:
            cluster_table = _NOVICE_A1_CLUSTERS_BY_TRACK
        elif normalized_cefr == "A2":
            cluster_table = _NOVICE_A2_CLUSTERS_BY_TRACK
        else:
            cluster_table = _DEFAULT_CLUSTERS_BY_TRACK
        defaults = cluster_table.get(session_track, cluster_table["curated_topics"])
        return [
            TabSemanticClusterDTO(category_label=label, items=list(phrases[:bounded_max]))
            for label, phrases in defaults[:max_clusters]
        ]

    grouped_texts: dict[str, list[str]] = defaultdict(list)
    seen_texts: set[str] = set()
    for item in consolidated_items:
        text = item.unit.canonical_text.strip()
        if not text:
            continue
        norm = text.casefold()
        if norm in seen_texts:
            continue
        seen_texts.add(norm)
        label = (
            item.unit.error_category.value.replace("_", " ").title()
            if item.unit.error_category is not None
            else "Active Expressions"
        )
        grouped_texts[label].append(text)

    clusters: list[TabSemanticClusterDTO] = []
    for label, texts in grouped_texts.items():
        chunks = _chunk_items_bounded(texts, max_size=bounded_max)
        for idx, chunk in enumerate(chunks, start=1):
            chunk_label = label if len(chunks) == 1 else f"{label} ({idx})"
            clusters.append(TabSemanticClusterDTO(category_label=chunk_label, items=chunk))
            if len(clusters) >= max_clusters:
                return clusters
    return clusters


def build_sentence_starters(
    *,
    session_track: str,
    single_category_focus: str | None = None,
    cefr_band: str = "B2",
    limit: int = 3,
) -> list[str]:
    """Build 2-3 concrete English sentence starters calibrated to CEFR, track, and active focus."""
    bounded_limit = max(2, min(limit, 3))
    normalized_cefr = cefr_band.strip().upper()
    if normalized_cefr in {"PRE_A1", "A1"}:
        if single_category_focus and single_category_focus in _NOVICE_A1_STARTERS_BY_FOCUS:
            candidates = _NOVICE_A1_STARTERS_BY_FOCUS[single_category_focus]
        else:
            candidates = _NOVICE_A1_STARTERS_BY_TRACK.get(
                session_track,
                _NOVICE_A1_STARTERS_BY_TRACK["curated_topics"],
            )
        return list(candidates[:bounded_limit])

    if normalized_cefr == "A2":
        candidates = _NOVICE_A2_STARTERS_BY_TRACK.get(
            session_track,
            _NOVICE_A2_STARTERS_BY_TRACK["curated_topics"],
        )
        return list(candidates[:bounded_limit])

    if single_category_focus and single_category_focus in _STARTERS_BY_FOCUS:
        candidates = _STARTERS_BY_FOCUS[single_category_focus]
    else:
        candidates = _STARTERS_BY_TRACK.get(
            session_track,
            _STARTERS_BY_TRACK["curated_topics"],
        )
    return list(candidates[:bounded_limit])


def _build_item_hints(
    *,
    cefr_band: str,
    sentence_starters: Sequence[str],
    semantic_clusters: Sequence[TabSemanticClusterDTO],
    consolidated_items: Sequence[ContextPoolItem],
) -> dict[str, str]:
    """Build inline contextual explanations (PT-BR for A1/A2 novices per Sweller CLT)."""
    normalized_cefr = cefr_band.strip().upper()
    is_novice = normalized_cefr in {"PRE_A1", "A1", "A2"}
    unit_examples: dict[str, str] = {}
    for entry in consolidated_items:
        text = entry.unit.canonical_text.strip()
        anchor = entry.unit.user_anchor_sentence.strip()
        if text and anchor:
            unit_examples[text] = anchor

    hints: dict[str, str] = {}
    all_terms = list(sentence_starters)
    for cluster in semantic_clusters:
        all_terms.extend(cluster.items)

    for term in all_terms:
        if term in hints:
            continue
        if term in _PHRASE_HINTS_PT:
            hints[term] = _PHRASE_HINTS_PT[term]
        elif term in unit_examples:
            anchor = unit_examples[term]
            if is_novice:
                hints[term] = f'Exemplo curto com "{term}": "{anchor}"'
            else:
                hints[term] = f'Your anchor example: "{anchor}"'
        elif is_novice:
            hints[term] = (
                f'Use "{term}" em uma frase curta e direta. Ex.: "{term} ..." (sem pressa).'
            )
        else:
            hints[term] = f'Try building one clear sentence with "{term}".'
    return hints


def build_tab_feedback_scaffolds(
    *,
    error_category: ErrorCategory,
    energy_mood_state: EnergyMoodState,
    cefr_band: str = "B2",
) -> tuple[bool, str, list[str]]:
    """Return (gentle_support, supportive_note_pt, word_bank_cues) for TAB feedback.

    v2 (p16): low-energy days keep the hint first; `gentle_support` only makes it lighter
    (most explicit hint first, with supportive note and word bank). It never reveals the answer.
    """
    gentle_support = energy_mood_state == "low_energy"
    cues = build_word_bank_cues(error_category, cefr_band=cefr_band)
    note_pt = build_tab_feedback_note_pt(
        energy_mood_state=energy_mood_state,
        cefr_band=cefr_band,
        stage="stage_1_prompt",
    )
    return gentle_support, note_pt, cues


def _build_guidance_message_pt(
    *,
    energy_mood_state: EnergyMoodState,
    pacing_guard_active: bool,
) -> str:
    if pacing_guard_active and energy_mood_state == "accelerated":
        return (
            "Ritmo protegido: hoje focamos só em consolidar o que você já domina, "
            "com 0 novos cartões e um bloco calmo de cada vez."
        )
    if pacing_guard_active:
        return (
            "Você já concluiu bastante prática hoje: mantemos apenas consolidação leve, "
            "sem adicionar novos cartões para respeitar seu ritmo."
        )
    if energy_mood_state == "low_energy":
        return (
            "Modo acolhedor ativo: recomendamos um canal por vez, sem contagem regressiva, "
            "com metas reduzidas e pistas com mais apoio quando travar."
        )
    return (
        "Foco único ativo: blocos claros sem cronômetro regressivo, com agrupamentos "
        "semânticos e iniciadores de frase para reduzir sobrecarga."
    )


def build_tab_session_adaptation(
    *,
    energy_mood_state: EnergyMoodState = "stable",
    duration_minutes: int = 15,
    sessions_today: int = 0,
    session_track: str = "curated_topics",
    cefr_band: str = "B2",
    consolidated_items: Sequence[ContextPoolItem] = (),
    target_items: Sequence[ContextPoolItem] = (),
    explicit_intensity_choice: bool = False,
) -> tuple[TabSessionAdaptationDTO, list[ContextPoolItem]]:
    """Build complete TabSessionAdaptationDTO and return (dto, blocked_target_items).

    v2 (p12): the anti-hypomania pacing guard is a default, not a lock. With
    `explicit_intensity_choice` the guard is suspended for this session (the caller
    records the choice and returns a warning).
    """
    normalized_cefr = cefr_band.strip().upper() or "B2"
    show_l1_gloss = normalized_cefr in {"PRE_A1", "A1", "A2"}
    default_guard = (
        energy_mood_state == "accelerated" or sessions_today >= TAB_PACING_GUARD_SESSIONS_THRESHOLD
    )
    pacing_guard_active = default_guard and not explicit_intensity_choice
    gentle_hint_support = energy_mood_state == "low_energy"
    single_channel_recommended = energy_mood_state == "low_energy"
    max_new_units_today = 0 if pacing_guard_active else TAB_MAX_NEW_UNITS_PER_DAY
    total_seconds = duration_minutes * 60
    break_checkpoint_after_sec = (total_seconds // 2) if duration_minutes >= 20 else None

    blocked_targets = apply_single_category_blocking(
        target_items,
        pacing_guard_active=pacing_guard_active,
    )
    single_category_focus = _resolve_item_category(blocked_targets[0]) if blocked_targets else None
    sentence_starters = build_sentence_starters(
        session_track=session_track,
        single_category_focus=single_category_focus,
        cefr_band=normalized_cefr,
    )
    semantic_clusters = build_semantic_clusters(
        consolidated_items,
        session_track=session_track,
        cefr_band=normalized_cefr,
    )
    item_hints = _build_item_hints(
        cefr_band=normalized_cefr,
        sentence_starters=sentence_starters,
        semantic_clusters=semantic_clusters,
        consolidated_items=consolidated_items,
    )
    guidance_message_pt = _build_guidance_message_pt(
        energy_mood_state=energy_mood_state,
        pacing_guard_active=pacing_guard_active,
    )

    adaptation = TabSessionAdaptationDTO(
        enabled=True,
        energy_mood_state=energy_mood_state,
        single_category_focus=single_category_focus,
        sentence_starters=sentence_starters,
        semantic_clusters=semantic_clusters,
        gentle_hint_support=gentle_hint_support,
        hide_countdown_timer=True,
        enable_mindfulness_anchor=True,
        single_channel_recommended=single_channel_recommended,
        break_checkpoint_after_sec=break_checkpoint_after_sec,
        pacing_guard_active=pacing_guard_active,
        max_new_units_today=max_new_units_today,
        compassionate_streak_grace_days=TAB_COMPASSIONATE_GRACE_DAYS,
        guidance_message_pt=guidance_message_pt,
        cefr_band=normalized_cefr,
        show_l1_gloss=show_l1_gloss,
        item_hints=item_hints,
    )
    return adaptation, blocked_targets


def build_tab_prompt_context(
    adaptation: TabSessionAdaptationDTO | None,
) -> TabPromptContext | None:
    """Project TabSessionAdaptationDTO into an optional Gemini TabPromptContext."""
    if adaptation is None or not adaptation.enabled:
        return None
    return TabPromptContext(
        enabled=True,
        energy_mood_state=adaptation.energy_mood_state,
        single_category_focus=adaptation.single_category_focus,
        sentence_starters=list(adaptation.sentence_starters),
        cefr_band=adaptation.cefr_band,
    )


__all__ = [
    "EnergyMoodState",
    "TAB_COMPASSIONATE_GRACE_DAYS",
    "TAB_MAX_BLOCKED_TARGET_ITEMS",
    "TAB_MAX_CLUSTER_ITEMS",
    "TAB_MAX_NEW_UNITS_PER_DAY",
    "TAB_PACING_GUARD_SESSIONS_THRESHOLD",
    "TabSemanticClusterDTO",
    "TabSessionAdaptationDTO",
    "apply_single_category_blocking",
    "build_semantic_clusters",
    "build_sentence_starters",
    "build_tab_feedback_scaffolds",
    "build_tab_prompt_context",
    "build_tab_session_adaptation",
]
