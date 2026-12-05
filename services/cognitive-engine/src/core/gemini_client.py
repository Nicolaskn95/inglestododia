"""Gemini API Interactions v1 client, typed contracts, and deterministic local stub."""

from __future__ import annotations

import asyncio
import base64
import io
import re
import wave
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from features.cefr_assessment.prompts import CEFR_ASSESSMENT_SYSTEM_PROMPT
from features.cefr_assessment.schemas import (
    CefrCriteriaBreakdown,
    CefrCriterionScore,
    CefrDetectedErrorItem,
    CefrErrorCategory,
    CefrEvaluationOutput,
    CefrLevel,
)
from features.feedback_loop.schemas import AllowedHintType, ErrorCategory
from features.memory_rag.schemas import SalienceLevel
from features.music_immersion.prompts import (
    MUSIC_EXCERPT_CURATOR_PROMPT,
    CuratedMusicExcerptDTO,
    DetectiveChallengeDTO,
    LrcLineDTO,
    MusicCurationOutput,
    MusicTargetDTO,
    SpokenToStandardDTO,
    build_music_curator_level_note,
)

_ModelT = TypeVar("_ModelT", bound=BaseModel)
_WORD_RE = re.compile(r"[a-zA-Z0-9']+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_STUB_TTS_SAMPLE_RATE: int = 24000
_STUB_TTS_DURATION_SEC: float = 0.25
_STUB_TTS_NUM_FRAMES: int = int(_STUB_TTS_SAMPLE_RATE * _STUB_TTS_DURATION_SEC)

_FILLER_WORDS: frozenset[str] = frozenset({"uh", "um", "erm", "er", "hmm", "hm"})
_NO_TEMPERATURE_MODEL_PREFIXES: tuple[str, ...] = (
    "gemini-4",
    "gemini-3.6",
    "gemini-3.7",
    "gemini-3.8",
)
_CEFR_SUBORDINATION_MARKERS: frozenset[str] = frozenset(
    {
        "although",
        "whereas",
        "while",
        "however",
        "moreover",
        "nevertheless",
        "furthermore",
        "despite",
        "which",
        "unless",
        "though",
        "since",
        "because",
        "consequently",
        "therefore",
    }
)
_CEFR_C1_LEXICAL_MARKERS: frozenset[str] = frozenset(
    {
        "trade-offs",
        "standpoint",
        "stakeholders",
        "nevertheless",
        "consequently",
        "moreover",
        "furthermore",
        "nuance",
        "scalable",
        "resilient",
        "comprehensive",
        "mitigate",
        "streamline",
        "prioritize",
    }
)
_CEFR_SPELLING_TYPOS: dict[str, tuple[str, str]] = {
    "recieve": (
        "receive",
        "Em inglês, segue-se a regra 'i before e, except after c': escreve-se 'receive'.",
    ),
    "definately": (
        "definitely",
        "A grafia correta é 'definitely' (derivado de 'finite', com 'i' em vez de 'a').",
    ),
    "enviroment": (
        "environment",
        "A palavra 'environment' mantém o 'n' após o 'o' ('environ-ment').",
    ),
    "becuase": (
        "because",
        "A grafia correta da conjunção causal é 'because'.",
    ),
    "seperate": (
        "separate",
        "A grafia correta é 'separate' (com 'a' na segunda sílaba).",
    ),
}
_SVA_THIRD_SINGULAR: dict[str, str] = {
    "have": "has",
    "go": "goes",
    "do": "does",
    "work": "works",
    "need": "needs",
    "want": "wants",
    "like": "likes",
    "say": "says",
    "make": "makes",
}
_SVA_PLURAL_BE_HAVE: dict[str, str] = {
    "is": "are",
    "was": "were",
    "has": "have",
}
_CEFR_PROFESSIONS: frozenset[str] = frozenset(
    {"engineer", "developer", "teacher", "student", "doctor", "manager", "designer"}
)
_AN_INITIAL_EXCEPTIONS: frozenset[str] = frozenset({"hour", "honest"})
_A_INITIAL_EXCEPTIONS: frozenset[str] = frozenset({"university", "user", "useful", "european"})

_CONDITIONAL_PAST_MAP: dict[str, str] = {
    "have": "had",
    "know": "knew",
    "be": "were",
    "go": "went",
    "do": "did",
    "see": "saw",
    "get": "got",
    "make": "made",
    "take": "took",
    "work": "worked",
    "need": "needed",
}

_DETECTABLE_CHUNKS: tuple[tuple[str, str, str], ...] = (
    ("weigh the trade-offs", "weigh + the trade-offs + between X and Y", "C1"),
    ("narrow down the root cause", "narrow down + the root cause + of + incident", "B2"),
    ("align stakeholders early", "align + stakeholders + around/on + goal", "C1"),
    ("take ownership of", "take ownership of + deliverable/problem", "B2"),
    ("walk you through", "walk + person + through + system/process", "B2"),
    ("roll out in phases", "roll out + feature + in phases", "B2"),
    ("bridge the gap between", "bridge the gap between + A + and + B", "B2"),
    ("strike a balance between", "strike a balance between + X + and + Y", "C1"),
    ("from a scalability standpoint", "from a + noun + standpoint", "C1"),
    ("on the other hand", "on the other hand + contrasting clause", "B2"),
)

_EVALUATOR_SYSTEM_PROMPT_V1: str = (
    "You are a strict SLA multimodal production evaluator. Return ONLY valid JSON matching "
    "GeminiProductionAnalysis. Transcribe audio faithfully preserving relevant hesitations "
    "('uh', 'um', long pauses) and estimate hesitation_ratio (0.0-1.0) and asr_confidence "
    "(0.0-1.0). Report at most 3 high-leverage errors prioritized as global > recurring > "
    "morphosyntactic, ignoring 1-character QWERTY typos, online self-corrections, and purely "
    "stylistic rewrites. For each error: hint_type MUST be one of metalinguistic_clue, "
    "clarification_request, or elicitation; hint_prompt is STRICTLY FORBIDDEN from containing "
    "target_correction or Portuguese translation; contrastive_explanation MUST be one concise "
    "English sentence (<= 25 words, <= 220 chars) with zero literal Portuguese gloss. Also "
    "provide a natural interlocutor_followup matching the session track without correcting "
    "grammar directly in the conversational reply."
)


class TabPromptContext(BaseModel):
    """Optional TAB cognitive-adaptation context for plain-language, single-focus Gemini prompts."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    energy_mood_state: Literal["low_energy", "stable", "accelerated"] = "stable"
    single_category_focus: str | None = None
    sentence_starters: list[str] = Field(default_factory=list)
    cefr_band: str = "B2"


def _append_tab_system_instruction(
    base_instruction: str,
    tab_context: TabPromptContext | None,
) -> str:
    """Append plain-language, single-clause, supportive TAB instructions when enabled."""
    if tab_context is None or not tab_context.enabled:
        return base_instruction
    starters_text = (
        ", ".join(tab_context.sentence_starters) if tab_context.sentence_starters else "none"
    )
    focus_text = tab_context.single_category_focus or "single calm conversational focus"
    beginner_note = ""
    if tab_context.cefr_band.strip().upper() in {"PRE_A1", "A1", "A2"}:
        beginner_note = (
            f"- Learner level is {tab_context.cefr_band.strip().upper()} (beginner): use short, "
            "everyday 5-12 word questions (I, work, home, today, like), zero abstract idioms, "
            "offer one ultra-simple model sentence, and keep any contrastive_explanation or "
            "abstract_rule in plain everyday wording without linguistics jargon (avoid words "
            "like 'gerund', 'participle', or 'morphological inflection'; show simple concrete "
            "patterns such as \"after 'like', use '-ing' or 'to + verb'\").\n"
        )
    return (
        f"{base_instruction}\n\n"
        "### COGNITIVE ACCESSIBILITY (TAB SUPPORT)\n"
        f"- Energy/mood state: {tab_context.energy_mood_state}.\n"
        f"- Single focus for this block: {focus_text}.\n"
        f"- Optional sentence starters: {starters_text}.\n"
        f"{beginner_note}"
        "- Use plain language and short single-clause questions (one question per turn).\n"
        "- Keep strictly 1 focus per block; avoid multi-part nested questions.\n"
        "- Maintain a warm, welcoming tone that normalizes lexical blocking or pauses "
        "and encourages paraphrasing or circumlocution with simpler words."
    )


class AttemptVerificationResult(BaseModel):
    """Structured output verifying whether a learner attempt fixed the target structure."""

    model_config = ConfigDict(extra="forbid")

    target_structure_fixed: bool
    meaning_coherent: bool
    feedback_note: str = ""


class GeneratedScenarioPayload(BaseModel):
    """Structured output representing a generated i+1 production scenario."""

    model_config = ConfigDict(extra="forbid")

    scenario_title: str
    interviewer_persona: str
    opening_prompt: str
    follow_up_prompts: list[str] = Field(default_factory=list)
    tts_style: str = ""
    support_text: str = ""
    target_structures_embedded: list[str] = Field(default_factory=list)


class _Stage1HintOutput(BaseModel):
    """Internal structured output schema for Stage 1 pedagogical hint generation."""

    model_config = ConfigDict(extra="forbid")

    hint_prompt: str = Field(min_length=8, max_length=320)


class GeminiDetectedErrorItem(BaseModel):
    """Structured error gap detected during Block 2 active speaking or writing."""

    model_config = ConfigDict(extra="forbid")

    original_span: str
    target_correction: str
    error_category: ErrorCategory
    hint_type: AllowedHintType
    hint_prompt: str
    contrastive_explanation: str = Field(max_length=220)
    normalized_pattern: str = ""
    abstract_rule: str = ""
    severity: Literal["global", "morphosyntactic", "stylistic"] = "morphosyntactic"
    asr_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    online_self_corrected: bool = False
    salience_level: SalienceLevel = SalienceLevel.SALIENT


class GeminiDetectedChunkItem(BaseModel):
    """Structured reusable chunk produced naturally during Block 2."""

    model_config = ConfigDict(extra="forbid")

    canonical_text: str
    syntactic_frame: str = ""
    user_anchor_sentence: str
    cefr_band: str = "B2"


class GeminiProductionAnalysis(BaseModel):
    """Structured multimodal evaluation returned by Gemini Interactions API v1."""

    model_config = ConfigDict(extra="forbid")

    transcript: str
    asr_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    hesitation_ratio: float = Field(default=0.0, ge=0.0, le=1.0)
    speech_rate_wpm: float | None = Field(default=None, ge=0.0)
    fluency_summary: str
    interlocutor_followup: str
    detected_errors: list[GeminiDetectedErrorItem] = Field(default_factory=list)
    detected_chunks: list[GeminiDetectedChunkItem] = Field(default_factory=list)
    # v2 (p24): True only when the learner explicitly says their personal goal was reached.
    goal_achievement_mention: bool = False


class GeminiPort(Protocol):
    """Injectable protocol abstracting Gemini Interactions API v1 calls."""

    async def generate_stage1_hint(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        hint_type: str,
        context_sentence: str = "",
        tab_context: TabPromptContext | None = None,
        cefr_band: str = "B2",
    ) -> str:
        """Generate a Stage 1 non-leaking pedagogical prompt for self-repair."""
        ...

    async def verify_feedback_attempt(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        user_attempt: str,
        stage: Literal["stage_1_prompt", "stage_2_recast"],
        contrastive_explanation: str = "",
        cefr_band: str = "B2",
        tab_context: TabPromptContext | None = None,
    ) -> AttemptVerificationResult:
        """Evaluate whether a learner attempt repaired or applied the target structure."""
        ...

    async def generate_production_scenario(
        self,
        *,
        session_mode: str,
        session_track: str,
        modality: str,
        topic_title: str,
        topic_description: str,
        cefr_band: str,
        consolidated_items: list[str],
        target_items: list[str],
        episodic_notes: list[str],
        tab_context: TabPromptContext | None = None,
    ) -> GeneratedScenarioPayload:
        """Generate an i+1 production scenario embedding target FSRS items."""
        ...

    async def analyze_production(
        self,
        *,
        modality: str,
        session_mode: str,
        session_track: str,
        topic_title: str,
        cefr_band: str,
        watchlist_errors: list[str],
        text_input: str | None = None,
        audio_bytes: bytes | None = None,
        audio_mime_type: str | None = None,
        tab_context: TabPromptContext | None = None,
        personal_goal: str | None = None,
    ) -> GeminiProductionAnalysis:
        """Analyze learner speaking audio or writing text into structured SLA diagnostics."""
        ...

    async def synthesize_tts(
        self,
        *,
        text: str,
        style: str,
        voice: str = "Kore",
    ) -> bytes:
        """Synthesize unary WAV speech audio using Gemini TTS."""
        ...

    async def evaluate_cefr_placement(
        self,
        *,
        input_modality: Literal["text", "audio_transcript"],
        task_prompt: str,
        user_response: str,
        tab_context: TabPromptContext | None = None,
    ) -> CefrEvaluationOutput:
        """Evaluate a learner's English sample into a calibrated CEFR assessment."""
        ...

    async def curate_music_excerpts(
        self,
        *,
        title: str,
        artist: str,
        cefr_band: str,
        timed_lines: list[LrcLineDTO],
        tab_context: TabPromptContext | None = None,
    ) -> MusicCurationOutput:
        """Curate 6-15s synchronized lyric excerpts with Context-Inference challenges."""
        ...


_STUB_HINTS_BY_CATEGORY: dict[str, dict[str, str]] = {
    "verb_tense": {
        "metalinguistic_clue": (
            "Check the verb tense in the highlighted span—does it match the exact "
            "time frame of the event?"
        ),
        "clarification_request": (
            "Wait—did that happen as a finished event in the past, or does it still "
            "continue now? Could you rephrase so the timeline is clear?"
        ),
        "elicitation": (
            "Try completing that clause again using the verb tense that connects the "
            "time marker to the action."
        ),
    },
    "preposition": {
        "metalinguistic_clue": (
            "Check the preposition linking these two words; try a more natural pairing in English."
        ),
        "clarification_request": (
            "I'm not quite following how those two parts connect—could you rephrase "
            "that link more naturally?"
        ),
        "elicitation": (
            "Which preposition normally pairs with the key adjective or verb in that expression?"
        ),
    },
    "lexical_collocation": {
        "metalinguistic_clue": (
            "One word in the highlighted expression does not pair naturally in "
            "English—try rephrasing that combination."
        ),
        "clarification_request": (
            "That word pairing sounds slightly unusual in this context—how else would "
            "you express that action?"
        ),
        "elicitation": (
            "In a professional context, which verb pairs more naturally with the noun "
            "in your phrase?"
        ),
    },
    "syntax_order": {
        "metalinguistic_clue": (
            "Check the word order in the highlighted clause and rearrange it into "
            "standard English structure."
        ),
        "clarification_request": (
            "The phrasing order made that clause hard to follow—could you reorder it?"
        ),
        "elicitation": "Try restructuring the subject, verb, and modifier order in that clause.",
    },
    "subject_verb_agreement": {
        "metalinguistic_clue": (
            "Check whether the verb form agrees in number and person with its subject."
        ),
        "clarification_request": (
            "Are you talking about one thing or multiple things there? Check how the "
            "verb matches the subject."
        ),
        "elicitation": "Adjust the verb ending so it agrees with the subject of your sentence.",
    },
    "article_determiner": {
        "metalinguistic_clue": (
            "Check the article or determiner before the noun in the highlighted span."
        ),
        "clarification_request": (
            "Are you referring to a specific item or a general concept? Check the word "
            "right before the noun."
        ),
        "elicitation": "Check whether that noun needs a definite, indefinite, or zero article.",
    },
    "conditional_modality": {
        "metalinguistic_clue": (
            "Check the auxiliary or verb form required by this conditional/modal structure."
        ),
        "clarification_request": (
            "Is this a hypothetical situation or a real possibility? Adjust the verb "
            "inside the conditional clause."
        ),
        "elicitation": (
            "Check which verb form belongs inside the condition clause versus the result clause."
        ),
    },
    "morphological_inflection": {
        "metalinguistic_clue": (
            "Check the word ending or irregular form used in the highlighted span."
        ),
        "clarification_request": (
            "Look closely at the ending of that key word—could you adjust its form?"
        ),
        "elicitation": "Recall the standard inflected or irregular form needed in that slot.",
    },
    "pronunciation_intelligibility": {
        "metalinguistic_clue": (
            "One key word in that phrase wasn't clear enough to distinguish the "
            "meaning—could you say that sentence again?"
        ),
        "clarification_request": (
            "I couldn't clearly distinguish one key word in that phrase—could you "
            "restate the sentence clearly?"
        ),
        "elicitation": "Try articulating the stressed syllable of the key word clearly again.",
    },
}

_TRACK_PERSONAS: dict[str, tuple[str, str]] = {
    "hr_interview": (
        "Senior Technical Recruiter",
        "warm, professional recruiter, clear American English, natural conversational pace",
    ),
    "tech_interview": (
        "Staff Software Engineer",
        "calm, analytical senior engineer, crisp articulation, collaborative tone",
    ),
    "curated_topics": (
        "International Conversation Partner",
        "friendly, curious native speaker, expressive and clear",
    ),
    "free_topic": (
        "Adaptive Conversation Partner",
        "friendly, engaging conversational partner, clear articulation",
    ),
}


def _tokenize_lower(text: str) -> list[str]:
    return [tok.lower() for tok in _WORD_RE.findall(text)]


class StubGeminiClient:
    """Deterministic offline Gemini client used when GEMINI_API_KEY is empty or in tests."""

    async def generate_stage1_hint(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        hint_type: str,
        context_sentence: str = "",
        tab_context: TabPromptContext | None = None,
        cefr_band: str = "B2",
    ) -> str:
        """Return a safe, leak-free pedagogical hint tailored to category and hint_type."""
        _ = (original_span, target_correction, context_sentence, cefr_band)
        category_hints = _STUB_HINTS_BY_CATEGORY.get(
            error_category, _STUB_HINTS_BY_CATEGORY["verb_tense"]
        )
        base_hint = category_hints.get(hint_type, category_hints["metalinguistic_clue"])
        if tab_context is not None and tab_context.enabled:
            return f"Take your time—one calm step at a time. {base_hint}"
        return base_hint

    async def verify_feedback_attempt(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        user_attempt: str,
        stage: Literal["stage_1_prompt", "stage_2_recast"],
        contrastive_explanation: str = "",
        cefr_band: str = "B2",
        tab_context: TabPromptContext | None = None,
    ) -> AttemptVerificationResult:
        """Deterministically evaluate a Stage 1 self-repair or Stage 2 original sentence."""
        _ = (error_category, contrastive_explanation, cefr_band, tab_context)
        orig_tokens = _tokenize_lower(original_span)
        target_tokens = _tokenize_lower(target_correction)
        attempt_tokens = _tokenize_lower(user_attempt)

        if len(attempt_tokens) < 2:
            return AttemptVerificationResult(
                target_structure_fixed=False,
                meaning_coherent=False,
                feedback_note="Attempt is too short to form a complete correction.",
            )

        if stage == "stage_1_prompt":
            orig_set = set(orig_tokens)
            target_set = set(target_tokens)
            attempt_set = set(attempt_tokens)

            added_delta = [t for t in target_tokens if t not in orig_set]
            removed_errors = [t for t in orig_tokens if t not in target_set]

            norm_target = " ".join(target_tokens)
            norm_attempt = " ".join(attempt_tokens)
            if norm_target and norm_target in norm_attempt:
                return AttemptVerificationResult(
                    target_structure_fixed=True,
                    meaning_coherent=True,
                    feedback_note="Self-repair matches the target grammatical structure.",
                )

            has_added = bool(added_delta) and all(tok in attempt_set for tok in added_delta)
            removed_fixed = all(tok not in attempt_set for tok in removed_errors)
            if has_added and removed_fixed:
                return AttemptVerificationResult(
                    target_structure_fixed=True,
                    meaning_coherent=True,
                    feedback_note="Target correction applied cleanly in Stage 1.",
                )
            return AttemptVerificationResult(
                target_structure_fixed=False,
                meaning_coherent=True,
                feedback_note="The target grammatical structure still needs adjustment.",
            )

        # stage_2_recast: learner must produce an original sentence (>= 5 tokens)
        # that does not merely repeat the erroneous original_span.
        norm_orig = " ".join(orig_tokens)
        norm_attempt = " ".join(attempt_tokens)
        distinct_alpha = {tok for tok in attempt_tokens if any(ch.isalpha() for ch in tok)}
        repeats_error = bool(norm_orig) and norm_orig in norm_attempt
        coherent = len(attempt_tokens) >= 5 and len(distinct_alpha) >= 4 and not repeats_error
        return AttemptVerificationResult(
            target_structure_fixed=coherent,
            meaning_coherent=coherent,
            feedback_note=(
                "Original sentence applies the structure in a new context."
                if coherent
                else "Write a complete original sentence applying the target structure."
            ),
        )

    async def generate_production_scenario(
        self,
        *,
        session_mode: str,
        session_track: str,
        modality: str,
        topic_title: str,
        topic_description: str,
        cefr_band: str,
        consolidated_items: list[str],
        target_items: list[str],
        episodic_notes: list[str],
        tab_context: TabPromptContext | None = None,
    ) -> GeneratedScenarioPayload:
        """Generate a deterministic i+1 production scenario without external API calls."""
        _ = (consolidated_items, episodic_notes)
        persona, tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])

        if tab_context is not None and tab_context.enabled:
            starter_hint = (
                f' You can begin with: "{tab_context.sentence_starters[0]}"'
                if tab_context.sentence_starters
                else ""
            )
            normalized_cefr = cefr_band.strip().upper()
            if normalized_cefr in {"PRE_A1", "A1", "A2"}:
                opening = (
                    f"Let's talk about '{topic_title}' in simple words. "
                    "Please tell me one short sentence about your day."
                    f"{starter_hint}"
                )
                follow_ups = [
                    "What do you do in the morning?",
                    "Do you like it? Why?",
                    "Tell me one simple example from today.",
                ]
                support_text = (
                    f"Simple focus ({normalized_cefr}): {topic_description} "
                    "Speak or write one short sentence at your own pace."
                )
            else:
                focus_note = (
                    " We will keep one gentle focus on "
                    f"{tab_context.single_category_focus.replace('_', ' ')}."
                    if tab_context.single_category_focus
                    else " We will keep one calm focus at a time."
                )
                opening = (
                    f"Let's talk about '{topic_title}'.{focus_note} "
                    "Take your time, pause whenever you need, "
                    "and use simple words to explain your idea."
                    f"{starter_hint}"
                )
                follow_ups = [
                    "What happened first in your experience?",
                    "What helped you most in that moment?",
                    "How would you describe that idea in simpler words?",
                ]
                support_text = (
                    f"Calm context ({cefr_band}): {topic_description} "
                    "When you've got a moment, share one short thought at your own pace."
                )
            return GeneratedScenarioPayload(
                scenario_title=topic_title,
                interviewer_persona=persona,
                opening_prompt=opening,
                follow_up_prompts=follow_ups,
                tts_style=tts_style,
                support_text=support_text,
                target_structures_embedded=target_items[:2],
            )

        if session_mode == "interview_prep" and session_track == "hr_interview":
            opening = (
                f"Welcome! Let's focus on '{topic_title}'. Walk me through a concrete "
                "situation from your recent experience using the STAR framework "
                "(Situation, Task, Action, Result), highlighting your exact timeline "
                "and ownership."
            )
            follow_ups = [
                "What specific responsibility did you own during the most critical phase?",
                "How did you align stakeholders or schedule key discussions to resolve it?",
                "Looking back, what would you handle differently if that scenario happened again?",
            ]
        elif session_mode == "interview_prep" and session_track == "tech_interview":
            opening = (
                f"Let's dive into '{topic_title}'. Think aloud as you walk me through "
                "the architecture decisions, scalability trade-offs, and how long your "
                "team has operated similar systems in production."
            )
            follow_ups = [
                "Why did you choose that design over a simpler alternative?",
                "Which component are you personally responsible for when latency spikes?",
                "How would you coordinate a post-mortem meeting with cross-functional teams?",
            ]
        else:
            action_verb = (
                "speak for 45–60 seconds"
                if modality == "speaking"
                else ("write a clear 120–180 word response")
            )
            opening = (
                f"Today's focus is '{topic_title}' ({cefr_band} calibration). "
                f"{topic_description} Please {action_verb} sharing your perspective "
                "with a real example from your own life or work."
            )
            follow_ups = [
                "What experience since last year shaped your current view on this?",
                "What trade-offs or challenges stand out when people debate this topic?",
                "How would you explain your position to someone who disagrees with you?",
            ]

        support_text = (
            f"Context brief ({cefr_band}): {topic_description} "
            "When you've built reliable habits, you'll notice how teams who'd planned ahead "
            "communicate timelines clearly, explain who is responsible for each deliverable, "
            "and schedule a meeting early before small risks escalate."
        )

        return GeneratedScenarioPayload(
            scenario_title=topic_title,
            interviewer_persona=persona,
            opening_prompt=opening,
            follow_up_prompts=follow_ups,
            tts_style=tts_style,
            support_text=support_text,
            target_structures_embedded=target_items[:3],
        )

    @staticmethod
    def _detect_stub_errors(transcript: str, modality: str) -> list[GeminiDetectedErrorItem]:
        """Deterministically detect classic L1-PT->L2-EN patterns with leak-free Stage 1 hints."""
        detected: list[GeminiDetectedErrorItem] = []

        yesterday_match = re.search(r"\byesterday\s+i\s+go\b", transcript, flags=re.IGNORECASE)
        if yesterday_match is not None:
            hint_type = (
                AllowedHintType.CLARIFICATION_REQUEST
                if modality == "speaking"
                else AllowedHintType.METALINGUISTIC_CLUE
            )
            detected.append(
                GeminiDetectedErrorItem(
                    original_span=yesterday_match.group(0),
                    target_correction="Yesterday I went",
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=hint_type,
                    hint_prompt=(
                        "Check the verb tense after 'yesterday'—this action finished in the "
                        "past, so adjust the verb."
                    ),
                    contrastive_explanation=(
                        "Use past simple 'went' for a completed action anchored by 'yesterday'."
                    ),
                    normalized_pattern="yesterday + present verb instead of past simple",
                    abstract_rule="Use past simple for finished events with explicit past markers.",
                    severity="global",
                    asr_confidence=0.95,
                    online_self_corrected=False,
                    salience_level=SalienceLevel.SALIENT,
                )
            )

        resp_match = re.search(r"\bresponsible\s+of\b", transcript, flags=re.IGNORECASE)
        if resp_match is not None:
            hint_type = (
                AllowedHintType.CLARIFICATION_REQUEST
                if modality == "speaking"
                else AllowedHintType.METALINGUISTIC_CLUE
            )
            detected.append(
                GeminiDetectedErrorItem(
                    original_span=resp_match.group(0),
                    target_correction="responsible for",
                    error_category=ErrorCategory.PREPOSITION,
                    hint_type=hint_type,
                    hint_prompt=(
                        "Check the preposition after 'responsible'—English pairs that adjective "
                        "with a different linking word."
                    ),
                    contrastive_explanation=(
                        "Pair 'responsible' with 'for' instead of 'of' in natural English."
                    ),
                    normalized_pattern="responsible + of instead of responsible + for",
                    abstract_rule="The adjective 'responsible' collocates with 'for'.",
                    severity="morphosyntactic",
                    asr_confidence=0.95,
                    online_self_corrected=False,
                    salience_level=SalienceLevel.SALIENT,
                )
            )

        meeting_match = re.search(r"\bmake\s+a\s+meeting\b", transcript, flags=re.IGNORECASE)
        if meeting_match is not None:
            detected.append(
                GeminiDetectedErrorItem(
                    original_span=meeting_match.group(0),
                    target_correction="schedule a meeting",
                    error_category=ErrorCategory.LEXICAL_COLLOCATION,
                    hint_type=AllowedHintType.ELICITATION,
                    hint_prompt=(
                        "In a work context, another verb pairs naturally with 'meeting'. "
                        "How would you complete '___ a meeting'?"
                    ),
                    contrastive_explanation=(
                        "Use 'schedule' or 'hold' with 'meeting' instead of 'make'."
                    ),
                    normalized_pattern="make a meeting instead of schedule a meeting",
                    abstract_rule="Collocate 'meeting' with 'schedule' or 'hold' in English.",
                    severity="morphosyntactic",
                    asr_confidence=0.95,
                    online_self_corrected=False,
                    salience_level=SalienceLevel.SALIENT,
                )
            )

        cond_match = re.search(
            r"\bif\s+i\s+would(?:\s+([a-z]+))?\b",
            transcript,
            flags=re.IGNORECASE,
        )
        if cond_match is not None:
            verb = (cond_match.group(1) or "").lower()
            if verb:
                default_past = f"{verb}d" if verb.endswith("e") else f"{verb}ed"
                past = _CONDITIONAL_PAST_MAP.get(verb, default_past)
                target_corr = f"If I {past}"
            else:
                target_corr = "If I had"
            detected.append(
                GeminiDetectedErrorItem(
                    original_span=cond_match.group(0),
                    target_correction=target_corr,
                    error_category=ErrorCategory.CONDITIONAL_MODALITY,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt=(
                        "Look at the verb inside the hypothetical 'if'-clause—English avoids "
                        "placing a modal auxiliary there."
                    ),
                    contrastive_explanation=(
                        "Use past simple in a hypothetical 'if'-clause without 'would'."
                    ),
                    normalized_pattern="if I would + verb instead of second conditional",
                    abstract_rule="Second conditional uses past simple in the if-clause.",
                    severity="global",
                    asr_confidence=0.95,
                    online_self_corrected=False,
                    salience_level=SalienceLevel.SALIENT,
                )
            )

        since_match = re.search(
            r"\bi\s+work\b[^.!?\n]{0,50}?\bsince\b",
            transcript,
            flags=re.IGNORECASE,
        )
        if since_match is not None:
            span_text = since_match.group(0)
            corrected = re.sub(
                r"\bi\s+work\b",
                "I have worked",
                span_text,
                count=1,
                flags=re.IGNORECASE,
            )
            detected.append(
                GeminiDetectedErrorItem(
                    original_span=span_text,
                    target_correction=corrected,
                    error_category=ErrorCategory.VERB_TENSE,
                    hint_type=AllowedHintType.METALINGUISTIC_CLUE,
                    hint_prompt=(
                        "Check the verb tense connecting an action that started in the past "
                        "to right now."
                    ),
                    contrastive_explanation=(
                        "Use present perfect 'have worked' with 'since' for ongoing actions."
                    ),
                    normalized_pattern="present simple + since instead of present perfect",
                    abstract_rule="Use present perfect with 'since' for continuing actions.",
                    severity="global",
                    asr_confidence=0.94,
                    online_self_corrected=False,
                    salience_level=SalienceLevel.CONTRACTED,
                )
            )

        return detected

    @staticmethod
    def _detect_stub_chunks(transcript: str) -> list[GeminiDetectedChunkItem]:
        """Extract reusable B2/C1 chunks found in the learner's production."""
        sentences = [seg.strip() for seg in _SENTENCE_SPLIT_RE.split(transcript) if seg.strip()]
        lowered = transcript.lower()
        chunks: list[GeminiDetectedChunkItem] = []
        for canonical, frame, band in _DETECTABLE_CHUNKS:
            if canonical in lowered:
                anchor = next(
                    (sent for sent in sentences if canonical in sent.lower()),
                    transcript.strip(),
                )
                chunks.append(
                    GeminiDetectedChunkItem(
                        canonical_text=canonical,
                        syntactic_frame=frame,
                        user_anchor_sentence=anchor,
                        cefr_band=band,
                    )
                )
        return chunks[:3]

    @staticmethod
    def _build_track_followup(session_track: str, topic_title: str) -> str:
        if session_track == "hr_interview":
            return (
                f"Thanks for walking through that on '{topic_title}'. What concrete result did "
                "your team achieve, and how did you align stakeholders during the toughest phase?"
            )
        if session_track == "tech_interview":
            return (
                f"Good breakdown of '{topic_title}'. If traffic tripled overnight, "
                "which trade-offs would you revisit first and why?"
            )
        if session_track == "free_topic":
            return (
                f"That's an interesting angle on '{topic_title}'. How would you respond to "
                "someone who sees the opposite trade-off?"
            )
        return (
            f"I like your perspective on '{topic_title}'. Could you share another real-world "
            "example that reinforced your point of view?"
        )

    async def analyze_production(
        self,
        *,
        modality: str,
        session_mode: str,
        session_track: str,
        topic_title: str,
        cefr_band: str,
        watchlist_errors: list[str],
        text_input: str | None = None,
        audio_bytes: bytes | None = None,
        audio_mime_type: str | None = None,
        tab_context: TabPromptContext | None = None,
        personal_goal: str | None = None,
    ) -> GeminiProductionAnalysis:
        """Deterministically analyze learner text or offline audio into SLA diagnostics."""
        _ = (session_mode, cefr_band, watchlist_errors, audio_mime_type)
        if text_input and text_input.strip():
            transcript = text_input.strip()
        else:
            transcript = (
                f"On {topic_title}, yesterday I go through the deployment checklist with our "
                "platform team because I am responsible of the production release pipeline, "
                "and I've learned that clear communication helps us align stakeholders early "
                "whenever priorities shift during critical sprints."
            )

        words = _tokenize_lower(transcript)
        word_count = max(len(words), 1)
        filler_count = sum(1 for tok in words if tok in _FILLER_WORDS)
        pause_markers = transcript.count("...")

        if modality == "speaking":
            base_hesitation = (filler_count + pause_markers) / word_count
            if audio_bytes:
                base_hesitation += 0.06
            hesitation_ratio = round(min(1.0, max(0.0, base_hesitation)), 3)
            speech_rate_wpm: float | None = round(
                max(85.0, min(175.0, 120.0 + word_count * 0.5 - hesitation_ratio * 45.0)),
                1,
            )
            asr_confidence = 0.94
        else:
            hesitation_ratio = 0.0
            speech_rate_wpm = None
            asr_confidence = 1.0

        detected_errors = self._detect_stub_errors(transcript, modality)
        detected_chunks = self._detect_stub_chunks(transcript)

        if tab_context is not None and tab_context.enabled:
            fluency_summary = (
                f"Warm steady progress across {len(words)} words. "
                "Pausing or paraphrasing with simpler words is welcome whenever you need."
            )
            followup = (
                "Thank you—if a word feels stuck, you can explain it in simpler words. "
                "What happened next?"
            )
        else:
            if detected_errors:
                fluency_summary = (
                    f"Clear communicative flow across {len(words)} words with "
                    f"{len(detected_errors)} targeted structural gap(s) ready for active repair."
                )
            else:
                fluency_summary = (
                    f"Coherent {modality} production across {len(words)} words with solid "
                    "structural control and natural pacing."
                )
            followup = self._build_track_followup(session_track, topic_title)

        lowered = transcript.lower()
        goal_achievement_mention = bool(personal_goal) and any(
            marker in lowered
            for marker in ("i got the job", "i passed", "i achieved my goal", "i did it")
        )
        return GeminiProductionAnalysis(
            transcript=transcript,
            asr_confidence=asr_confidence,
            hesitation_ratio=hesitation_ratio,
            speech_rate_wpm=speech_rate_wpm,
            fluency_summary=fluency_summary,
            interlocutor_followup=followup,
            detected_errors=detected_errors,
            detected_chunks=detected_chunks,
            goal_achievement_mention=goal_achievement_mention,
        )

    async def synthesize_tts(
        self,
        *,
        text: str,
        style: str,
        voice: str = "Kore",
    ) -> bytes:
        """Generate a valid 0.25s 16-bit mono 24kHz PCM WAV payload for offline use."""
        _ = (text, style, voice)
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as wav_file:
            wav_file.setnchannels(1)
            wav_file.setsampwidth(2)
            wav_file.setframerate(_STUB_TTS_SAMPLE_RATE)
            wav_file.writeframes(b"\x00\x00" * _STUB_TTS_NUM_FRAMES)
        return buffer.getvalue()

    @staticmethod
    def _score_to_cefr_level(score: int) -> CefrLevel:
        if score <= 19:
            return "A1"
        if score <= 39:
            return "A2"
        if score <= 59:
            return "B1"
        if score <= 79:
            return "B2"
        if score <= 94:
            return "C1"
        return "C2"

    @staticmethod
    def _detect_cefr_stub_errors(
        user_response: str,
        input_modality: Literal["text", "audio_transcript"],
    ) -> list[CefrDetectedErrorItem]:
        """Detect representative L1-PT->L2-EN errors across CEFR error categories."""
        errors: list[CefrDetectedErrorItem] = []

        yesterday_match = re.search(r"\byesterday\s+i\s+go\b", user_response, flags=re.IGNORECASE)
        if yesterday_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=yesterday_match.group(0),
                    correction="Yesterday I went",
                    category="verb_tense",
                    explanation_pt=(
                        "Use o simple past ('went') para ações concluídas no passado "
                        "com marcador temporal como 'yesterday'."
                    ),
                )
            )

        since_match = re.search(
            r"\bi\s+work\b[^.!?\n]{0,50}?\bsince\b",
            user_response,
            flags=re.IGNORECASE,
        )
        if since_match is not None:
            span = since_match.group(0)
            corr = re.sub(
                r"\bi\s+work\b",
                "I have worked",
                span,
                count=1,
                flags=re.IGNORECASE,
            )
            errors.append(
                CefrDetectedErrorItem(
                    original_span=span,
                    correction=corr,
                    category="verb_tense",
                    explanation_pt=(
                        "Use o present perfect ('have worked') com 'since' para ações que "
                        "começaram no passado e continuam no presente."
                    ),
                )
            )

        cond_match = re.search(
            r"\bif\s+i\s+would(?:\s+([a-z]+))?\b",
            user_response,
            flags=re.IGNORECASE,
        )
        if cond_match is not None:
            verb = (cond_match.group(1) or "").lower()
            if verb:
                default_past = f"{verb}d" if verb.endswith("e") else f"{verb}ed"
                past = _CONDITIONAL_PAST_MAP.get(verb, default_past)
                target_corr = f"If I {past}"
            else:
                target_corr = "If I had"
            errors.append(
                CefrDetectedErrorItem(
                    original_span=cond_match.group(0),
                    correction=target_corr,
                    category="verb_tense",
                    explanation_pt=(
                        "Na second conditional, use o simple past na oração com 'if' "
                        "e evite repetir 'would' dentro dela."
                    ),
                )
            )

        resp_match = re.search(r"\bresponsible\s+of\b", user_response, flags=re.IGNORECASE)
        if resp_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=resp_match.group(0),
                    correction="responsible for",
                    category="preposition",
                    explanation_pt=(
                        "Em inglês, o adjetivo 'responsible' exige a preposição 'for', "
                        "e não 'of' (transferência direta do português)."
                    ),
                )
            )

        meeting_match = re.search(r"\bmake\s+a\s+meeting\b", user_response, flags=re.IGNORECASE)
        if meeting_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=meeting_match.group(0),
                    correction="schedule a meeting",
                    category="collocation_vocabulary",
                    explanation_pt=(
                        "Em contexto profissional em inglês, usa-se 'schedule a meeting' "
                        "ou 'hold a meeting', e não 'make a meeting'."
                    ),
                )
            )

        age_match = re.search(r"\bi\s+have\s+(\d+)\s+years\b", user_response, flags=re.IGNORECASE)
        if age_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=age_match.group(0),
                    correction=f"I am {age_match.group(1)} years old",
                    category="false_friend_l1",
                    explanation_pt=(
                        "Em inglês, idade é expressa com o verbo 'to be' ('I am ... years old'), "
                        "e não com 'have' como em português."
                    ),
                )
            )

        pretend_match = re.search(r"\bpretend\s+to\b", user_response, flags=re.IGNORECASE)
        if pretend_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=pretend_match.group(0),
                    correction="intend to",
                    category="false_friend_l1",
                    explanation_pt=(
                        "'Pretend' é falso cognato e significa 'fingir'; para expressar intenção "
                        "('pretender'), use 'intend to' ou 'plan to'."
                    ),
                )
            )

        sva_sing = re.search(
            r"\b(she|he|it)\s+(have|go|do|work|need|want|like|say|make)\b",
            user_response,
            flags=re.IGNORECASE,
        )
        if sva_sing is not None:
            subj = sva_sing.group(1)
            verb_inf = _SVA_THIRD_SINGULAR[sva_sing.group(2).lower()]
            errors.append(
                CefrDetectedErrorItem(
                    original_span=sva_sing.group(0),
                    correction=f"{subj} {verb_inf}",
                    category="subject_verb_agreement",
                    explanation_pt=(
                        "Na 3ª pessoa do singular do simple present ('he/she/it'), "
                        "o verbo precisa de flexão ('-s'/'-es' ou 'has'/'does')."
                    ),
                )
            )
        else:
            sva_pl = re.search(
                r"\b(they|we|people)\s+(is|was|has)\b",
                user_response,
                flags=re.IGNORECASE,
            )
            if sva_pl is not None:
                subj = sva_pl.group(1)
                verb_pl = _SVA_PLURAL_BE_HAVE[sva_pl.group(2).lower()]
                errors.append(
                    CefrDetectedErrorItem(
                        original_span=sva_pl.group(0),
                        correction=f"{subj} {verb_pl}",
                        category="subject_verb_agreement",
                        explanation_pt=(
                            "Sujeitos no plural ('they/we/people') exigem concordância verbal "
                            "no plural ('are/were/have')."
                        ),
                    )
                )

        prof_match = re.search(
            r"\b(i\s+am|she\s+is|he\s+is)\s+"
            r"(engineer|developer|teacher|student|doctor|manager|designer)\b",
            user_response,
            flags=re.IGNORECASE,
        )
        if prof_match is not None:
            noun = prof_match.group(2).lower()
            article = "an" if noun[0] in {"a", "e", "i", "o", "u"} else "a"
            errors.append(
                CefrDetectedErrorItem(
                    original_span=prof_match.group(0),
                    correction=f"{prof_match.group(1)} {article} {prof_match.group(2)}",
                    category="article_determiner",
                    explanation_pt=(
                        "Antes de substantivos contáveis singulares que indicam profissão ou "
                        "papel, o inglês exige artigo indefinido ('a' ou 'an')."
                    ),
                )
            )
        else:
            art_match = re.search(
                r"\b(a|an)\s+(hour|honest|university|user|useful|european|apple|engineer|issue)\b",
                user_response,
                flags=re.IGNORECASE,
            )
            if art_match is not None:
                art = art_match.group(1).lower()
                word = art_match.group(2).lower()
                needs_an = word in _AN_INITIAL_EXCEPTIONS or (
                    word not in _A_INITIAL_EXCEPTIONS and word[0] in {"a", "e", "i", "o", "u"}
                )
                expected_art = "an" if needs_an else "a"
                if art != expected_art:
                    errors.append(
                        CefrDetectedErrorItem(
                            original_span=art_match.group(0),
                            correction=f"{expected_art} {art_match.group(2)}",
                            category="article_determiner",
                            explanation_pt=(
                                "A escolha entre 'a' e 'an' depende do som inicial da palavra "
                                "seguinte (vogal vs. consoante), e não apenas da letra."
                            ),
                        )
                    )

        order_match = re.search(
            r"\balways\s+i\s+(go|check|work|do|use|study|make)\b",
            user_response,
            flags=re.IGNORECASE,
        )
        if order_match is not None:
            errors.append(
                CefrDetectedErrorItem(
                    original_span=order_match.group(0),
                    correction=f"I always {order_match.group(1)}",
                    category="word_order",
                    explanation_pt=(
                        "Advérbios de frequência como 'always' posicionam-se entre o sujeito "
                        "e o verbo principal em inglês ('I always ...')."
                    ),
                )
            )

        if input_modality == "text":
            for typo, (corr_word, expl_pt) in _CEFR_SPELLING_TYPOS.items():
                typo_match = re.search(rf"\b{typo}\b", user_response, flags=re.IGNORECASE)
                if typo_match is not None:
                    errors.append(
                        CefrDetectedErrorItem(
                            original_span=typo_match.group(0),
                            correction=corr_word,
                            category="mechanics_spelling",
                            explanation_pt=expl_pt,
                        )
                    )
                    break

        return errors

    async def evaluate_cefr_placement(
        self,
        *,
        input_modality: Literal["text", "audio_transcript"],
        task_prompt: str,
        user_response: str,
        tab_context: TabPromptContext | None = None,
    ) -> CefrEvaluationOutput:
        """Deterministically evaluate a learner sample following docs/levelCEFR/prompt.md."""
        _ = task_prompt
        words = _WORD_RE.findall(user_response)
        word_count = len(words)
        alpha_words = [w.lower() for w in words if any(ch.isalpha() for ch in w)]
        unique_alpha = set(alpha_words)
        ttr = len(unique_alpha) / max(len(alpha_words), 1)
        avg_word_len = sum(len(w) for w in alpha_words) / max(len(alpha_words), 1)

        lowered_response = user_response.lower()
        subordination_count = sum(1 for w in alpha_words if w in _CEFR_SUBORDINATION_MARKERS)
        c1_marker_count = sum(
            1 for marker in _CEFR_C1_LEXICAL_MARKERS if marker in lowered_response
        )

        detected_errors = self._detect_cefr_stub_errors(user_response, input_modality)

        # Compute 4 analytic dimension scores independently (0..100)
        lexical_penalty = sum(
            10
            for e in detected_errors
            if e.category in {"collocation_vocabulary", "false_friend_l1"}
        )
        lexical_score = round(
            max(
                10,
                min(
                    96,
                    24
                    + min(len(unique_alpha), 45) * 1.1
                    + max(0.0, avg_word_len - 3.8) * 8.0
                    + c1_marker_count * 5
                    + ttr * 10
                    - lexical_penalty,
                ),
            )
        )

        grammar_penalty = sum(
            12
            for e in detected_errors
            if e.category
            in {
                "verb_tense",
                "subject_verb_agreement",
                "article_determiner",
                "preposition",
                "word_order",
            }
        )
        mechanics_penalty = sum(4 for e in detected_errors if e.category == "mechanics_spelling")
        grammar_base = 84 if word_count >= 50 else (72 if word_count >= 20 else 56)
        grammar_score = max(12, min(96, grammar_base - grammar_penalty - mechanics_penalty))

        syntactic_score = round(
            max(
                12,
                min(
                    95,
                    28
                    + min(word_count, 70) * 0.45
                    + min(subordination_count, 5) * 8
                    + (4 if "would" in unique_alpha or "could" in unique_alpha else 0)
                    - sum(8 for e in detected_errors if e.category == "word_order"),
                ),
            )
        )

        connector_hits = sum(
            1
            for w in alpha_words
            if w in _CEFR_SUBORDINATION_MARKERS or w in {"and", "but", "so", "then", "also"}
        )
        coherence_score = round(
            max(
                14,
                min(
                    95,
                    26 + min(word_count, 65) * 0.50 + min(connector_hits, 6) * 5.5,
                ),
            )
        )

        numeric_score = round(
            0.25 * lexical_score
            + 0.30 * grammar_score
            + 0.25 * syntactic_score
            + 0.20 * coherence_score
        )
        gating_caps_triggered: list[str] = []

        # Strict CEFR gating rules (anti-inflation) from prompt.md
        severe_basic_errors = [
            e
            for e in detected_errors
            if e.category in {"verb_tense", "subject_verb_agreement", "article_determiner"}
        ]
        if len(severe_basic_errors) >= 2 and numeric_score > 39:
            numeric_score = 37
            gating_caps_triggered.append(
                "Consistent basic tense, agreement, or article errors: capped at A2."
            )
        elif severe_basic_errors and numeric_score >= 60:
            numeric_score = 56
            gating_caps_triggered.append(
                "Basic tense, agreement, or article errors disqualify the sample from B2."
            )

        if subordination_count == 0 and numeric_score >= 60:
            numeric_score = min(numeric_score, 55)
            gating_caps_triggered.append(
                "Relies on simple/compound clauses without subordination: capped at B1."
            )

        if word_count < 20:
            if numeric_score > 59:
                numeric_score = 55
            gating_caps_triggered.append(
                "Sample length < 20 words: capped at B1 maximum "
                "(insufficient evidence for higher levels)."
            )
            confidence_score = round(min(0.40, max(0.15, 0.15 + word_count * 0.012)), 2)
        elif word_count <= 49:
            confidence_score = round(0.45 + ((word_count - 20) / 29.0) * 0.25, 2)
        else:
            confidence_score = round(min(0.95, 0.75 + min(subordination_count, 5) * 0.04), 2)

        cefr_level = self._score_to_cefr_level(numeric_score)

        criteria_breakdown = CefrCriteriaBreakdown(
            lexical_range=CefrCriterionScore(
                level=self._score_to_cefr_level(lexical_score),
                score=lexical_score,
                evidence=(
                    f"Used {len(unique_alpha)} distinct words "
                    f"(avg length {avg_word_len:.1f} chars)."
                ),
            ),
            grammatical_accuracy=CefrCriterionScore(
                level=self._score_to_cefr_level(grammar_score),
                score=grammar_score,
                evidence=(
                    f"Detected {len(detected_errors)} structural/usage issue(s) "
                    f"under {input_modality} rules."
                ),
            ),
            syntactic_complexity=CefrCriterionScore(
                level=self._score_to_cefr_level(syntactic_score),
                score=syntactic_score,
                evidence=(
                    f"Observed {subordination_count} subordination/complex linking marker(s)."
                ),
            ),
            coherence_and_cohesion=CefrCriterionScore(
                level=self._score_to_cefr_level(coherence_score),
                score=coherence_score,
                evidence=(
                    f"Found {connector_hits} discourse connector(s) across {word_count} words."
                ),
            ),
        )

        if detected_errors:
            primary_err: CefrDetectedErrorItem = detected_errors[0]
            cat_pt: dict[CefrErrorCategory, str] = {
                "verb_tense": "consistência de tempos verbais (simple past vs. present perfect)",
                "subject_verb_agreement": (
                    "concordância entre sujeito e verbo no presente e passado"
                ),
                "preposition": "regência de preposições após adjetivos e verbos em inglês",
                "article_determiner": (
                    "uso preciso de artigos definidos e indefinidos ('a'/'an'/'the')"
                ),
                "word_order": "posicionamento natural de advérbios e ordem sintática em inglês",
                "false_friend_l1": (
                    "falsos cognatos e estruturas traduzidas literalmente do português"
                ),
                "collocation_vocabulary": (
                    "colocações naturais de vocabulário em contextos profissionais"
                ),
                "mechanics_spelling": "ortografia e precisão mecânica na escrita em inglês",
            }
            next_focus_pt = (
                f"Priorize {cat_pt[primary_err.category]} — por exemplo, substituir "
                f"'{primary_err.original_span}' por '{primary_err.correction}'."
            )
        elif cefr_level in {"A1", "A2"}:
            next_focus_pt = (
                "Amplie suas respostas conectando ações no passado com conectores causais "
                "('because', 'so') e frases mais completas."
            )
        elif cefr_level == "B1":
            next_focus_pt = (
                "Incorpore orações subordinadas ('although', 'whereas', 'which') e "
                "condicionais para avançar com segurança para o nível B2."
            )
        else:
            next_focus_pt = (
                "Pratique colocações idiomáticas e nuances de registro com frases "
                "mais longas para consolidar precisão avançada."
            )

        if tab_context is not None and tab_context.enabled:
            next_focus_pt = (
                f"{next_focus_pt} Sem pressão: foque em um bloco por vez e use paráfrases "
                "simples quando alguma palavra travar."
            )

        return CefrEvaluationOutput(
            cefr_level=cefr_level,
            numeric_score=numeric_score,
            confidence_score=confidence_score,
            word_count=word_count,
            criteria_breakdown=criteria_breakdown,
            gating_caps_triggered=gating_caps_triggered,
            detected_errors=detected_errors,
            next_focus_pt=next_focus_pt,
        )

    async def curate_music_excerpts(
        self,
        *,
        title: str,
        artist: str,
        cefr_band: str,
        timed_lines: list[LrcLineDTO],
        tab_context: TabPromptContext | None = None,
    ) -> MusicCurationOutput:
        """Deterministically extract a valid 6-15s Detective excerpt from timed LRC lines."""
        _ = (artist, cefr_band, tab_context)
        if not timed_lines:
            return MusicCurationOutput(selectedExcerpts=[])

        chosen_lines = timed_lines[:3]
        first_t = chosen_lines[0].time
        last_t = chosen_lines[-1].time
        start_sec = max(0.0, round(first_t - 2.0, 2))
        end_sec = round(max(start_sec + 6.0, min(start_sec + 15.0, last_t + 2.0)), 2)

        joined_lower = " ".join(line.text.lower() for line in chosen_lines)
        spoken_pairs: list[SpokenToStandardDTO] = []
        for spoken, std in (
            ("gonna", "going to"),
            ("wanna", "want to"),
            ("ain't", "am not / is not"),
            ("'cause", "because"),
            ("don't", "do not"),
            ("won't", "will not"),
        ):
            if spoken in joined_lower:
                spoken_pairs.append(SpokenToStandardDTO(spoken=spoken, standard=std))

        target_phrase = ""
        target_type: Literal["phrasal_verb", "idiom", "slang", "collocation"] = "collocation"
        for candidate, kind in (
            ("stand by me", "phrasal_verb"),
            ("worry about", "phrasal_verb"),
            ("rise up", "phrasal_verb"),
            ("hang around", "phrasal_verb"),
            ("give up", "phrasal_verb"),
            ("find out", "phrasal_verb"),
            ("stuck in reverse", "idiom"),
        ):
            if candidate in joined_lower:
                target_phrase = candidate
                target_type = kind
                break

        if not target_phrase:
            tokens = [tok for tok in _tokenize_lower(chosen_lines[0].text) if len(tok) >= 3]
            target_phrase = " ".join(tokens[:3]) if len(tokens) >= 2 else chosen_lines[0].text[:40]

        excerpt = CuratedMusicExcerptDTO(
            startSeconds=start_sec,
            endSeconds=end_sec,
            lines=chosen_lines,
            target=MusicTargetDTO(
                phrase=target_phrase,
                type=target_type,
                register="informal",
                spokenToStandard=spoken_pairs,
            ),
            detectiveChallenge=DetectiveChallengeDTO(
                question=(
                    f"Considerando o clima de '{title}', o que expressa '{target_phrase}' "
                    "neste trecho?"
                ),
                options=[
                    f"Sentido contextual ligado ao verso '{chosen_lines[0].text[:55]}'.",
                    "Tradução literal palavra por palavra sem ligação com o restante da frase.",
                    "Expressão técnica formal exclusiva de contratos jurídicos.",
                ],
                correctIndex=0,
                contextClue=(
                    f"Os versos ligam '{target_phrase}' diretamente à ideia de "
                    f"'{chosen_lines[-1].text[:70]}'."
                ),
                formNote=(
                    f"'{target_phrase}' funciona aqui como {target_type.replace('_', ' ')} "
                    "natural na fala cotidiana em inglês."
                ),
            ),
        )
        return MusicCurationOutput(selectedExcerpts=[excerpt])


class GeminiInteractionsClient:
    """Production Gemini API client using google-genai >= 3.2.0 Interactions API v1."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-3.5-flash-lite",
        tts_model: str = "gemini-3.8-flash-lite-tts",
        thinking_level: str = "minimal",
    ) -> None:
        self._api_key: str = api_key
        self._model: str = model
        self._tts_model: str = tts_model
        self._thinking_level: str = thinking_level.strip().lower() or "minimal"
        self._client: object | None = None
        self._tts_client: object | None = None

    def _effective_thinking_level(self) -> str:
        """Clamp unsupported 'minimal' thinking on Gemini 4 / 3.8 models to 'low'."""
        normalized_model = self._model.strip().lower()
        if self._thinking_level == "minimal" and (
            normalized_model.startswith("gemini-4") or normalized_model.startswith("gemini-3.8")
        ):
            return "low"
        return self._thinking_level

    def _supports_temperature(self) -> bool:
        """Return False for Gemini 4 / 3.6+ models where temperature is deprecated."""
        normalized_model = self._model.strip().lower()
        return not normalized_model.startswith(_NO_TEMPERATURE_MODEL_PREFIXES)

    def _get_client(self) -> object:
        if self._client is None:
            from google import genai

            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _get_tts_client(self) -> object:
        if self._tts_client is None:
            from google import genai

            self._tts_client = genai.Client(
                api_key=self._api_key,
                http_options={"api_version": "v1beta"},
            )
        return self._tts_client

    def _create_structured_sync(
        self,
        *,
        system_instruction: str,
        prompt_input: str | list[dict[str, object]],
        schema_cls: type[_ModelT],
        temperature: float | None = None,
    ) -> _ModelT:
        client = self._get_client()
        generation_config: dict[str, object] = {
            "thinking_level": self._effective_thinking_level(),
        }
        if temperature is not None and self._supports_temperature():
            generation_config["temperature"] = temperature
        interaction = client.interactions.create(  # type: ignore[attr-defined]
            model=self._model,
            system_instruction=system_instruction,
            input=prompt_input,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            generation_config=generation_config,
            store=False,
        )
        raw_text = interaction.output_text
        if not raw_text:
            raise RuntimeError("Gemini Interactions API returned empty structured output.")
        return schema_cls.model_validate_json(raw_text)

    def _synthesize_tts_sync(
        self,
        *,
        text: str,
        style: str,
        voice: str,
    ) -> bytes:
        client = self._get_tts_client()
        interaction = client.interactions.create(  # type: ignore[attr-defined]
            model=self._tts_model,
            input=[
                {
                    "type": "user_input",
                    "content": [
                        {
                            "type": "text",
                            "text": text,
                            "annotations": [{"type": "speech_metadata", "style": style}],
                        }
                    ],
                }
            ],
            response_format={"type": "audio"},
            generation_config={"speech_config": [{"voice": voice}]},
            store=False,
        )
        output_audio = interaction.output_audio
        if output_audio is None or not output_audio.data:
            raise RuntimeError("Gemini TTS Interactions API returned empty audio output.")
        return base64.b64decode(output_audio.data)

    async def generate_stage1_hint(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        hint_type: str,
        context_sentence: str = "",
        tab_context: TabPromptContext | None = None,
        cefr_band: str = "B2",
    ) -> str:
        """Generate a Stage 1 non-leaking hint via Interactions API v1 structured output."""
        normalized_cefr = cefr_band.strip().upper() or "B2"
        plain_portuguese_allowed = normalized_cefr in {"PRE_A1", "A1", "A2"} or (
            tab_context is not None and tab_context.enabled
        )
        # v2 (p28): beginners and TAB learners may get the hint in simple Portuguese; the
        # hint still never translates nor reveals the target form.
        language_rule = (
            "Write the hint_prompt in simple, friendly Brazilian Portuguese (one short "
            "sentence); quote the learner's own English words if useful, but never translate "
            "or reveal the corrected English form."
            if plain_portuguese_allowed
            else "Write a concise English hint_prompt and never include Portuguese translation."
        )
        system_instruction = _append_tab_system_instruction(
            "You are an SLA corrective feedback tutor applying Lyster & Saito prompts. "
            "Hints go from the most implicit (clarification_request) to the most explicit "
            "(metalinguistic_clue); use exactly the hint_type requested. "
            "Return ONLY valid JSON with hint_prompt. "
            "STRICTLY FORBIDDEN: never include the corrected target words and never give an "
            f"explicit recast. {language_rule}",
            tab_context,
        )
        prompt_input = (
            f"Error category: {error_category}\n"
            f"Allowed hint_type: {hint_type}\n"
            f"Learner original_span: {original_span}\n"
            f"Hidden target_correction (DO NOT REVEAL OR REPEAT): {target_correction}\n"
            f"Context: {context_sentence}\n"
            "Write a single concise Stage 1 prompt that induces self-repair."
        )
        parsed = await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_input,
            schema_cls=_Stage1HintOutput,
        )
        return parsed.hint_prompt

    async def verify_feedback_attempt(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        user_attempt: str,
        stage: Literal["stage_1_prompt", "stage_2_recast"],
        contrastive_explanation: str = "",
        cefr_band: str = "B2",
        tab_context: TabPromptContext | None = None,
    ) -> AttemptVerificationResult:
        """Verify whether the learner's attempt repaired or applied the target rule."""
        normalized_cefr = cefr_band.strip().upper() or "B2"
        is_beginner_or_tab = normalized_cefr in {"PRE_A1", "A1", "A2"} or (
            tab_context is not None and tab_context.enabled
        )
        tolerance_note = (
            " The learner is a beginner or TAB-supported learner: accept any original, "
            "understandable sentence of >= 5 words that genuinely applies the target rule "
            "or valid equivalent mentioned in the contrastive note (e.g. both '-ing' and "
            "'to + verb' after 'like', or another verb following the same pattern), and do NOT "
            "reject for minor unrelated spelling, capitalization, or article slips."
            if is_beginner_or_tab
            else ""
        )
        system_instruction = _append_tab_system_instruction(
            (
                "You are an encouraging SLA grammar evaluator calibrated to CEFR "
                f"{normalized_cefr}. Return ONLY valid JSON matching AttemptVerificationResult. "
                "For stage_1_prompt verify the learner fixed the targeted error in original_span. "
                "For stage_2_recast verify the learner applied the same grammatical/collocational "
                "rule in a new original sentence (different words/context from the reference "
                f"correction).{tolerance_note} If target_structure_fixed is false or "
                "meaning_coherent is false, write a short, encouraging feedback_note in Portuguese "
                "(<= 140 chars) telling the learner specifically what to adjust."
            ),
            tab_context,
        )
        prompt_input = (
            f"Stage: {stage}\n"
            f"Learner CEFR level: {normalized_cefr}\n"
            f"Error category: {error_category}\n"
            f"Original erroneous span: {original_span}\n"
            f"Reference correction: {target_correction}\n"
            f"Rule shown to learner: {contrastive_explanation or '(none)'}\n"
            f"Learner attempt: {user_attempt}\n"
            "Evaluate target_structure_fixed and meaning_coherent."
        )
        return await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_input,
            schema_cls=AttemptVerificationResult,
        )

    async def generate_production_scenario(
        self,
        *,
        session_mode: str,
        session_track: str,
        modality: str,
        topic_title: str,
        topic_description: str,
        cefr_band: str,
        consolidated_items: list[str],
        target_items: list[str],
        episodic_notes: list[str],
        tab_context: TabPromptContext | None = None,
    ) -> GeneratedScenarioPayload:
        """Generate an i+1 production scenario via Interactions API v1 structured output."""
        persona, tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])
        system_instruction = _append_tab_system_instruction(
            f"You are a {persona} conducting an English {modality} session ({session_mode}/"
            f"{session_track}) calibrated to CEFR {cefr_band} under Krashen's i+1 hypothesis. "
            "Keep 85%-90% familiar consolidated language and design open prompts that naturally "
            "elicit the 2-3 target structures without explicitly naming grammar rules or "
            "translating into Portuguese. Return ONLY valid JSON matching "
            "GeneratedScenarioPayload.",
            tab_context,
        )
        prompt_input = (
            f"Topic: {topic_title}\n"
            f"Brief: {topic_description}\n"
            f"Recommended TTS style: {tts_style}\n"
            f"Consolidated vocabulary pool (i): {consolidated_items}\n"
            f"Target structures to elicit (+1): {target_items}\n"
            f"Recent episodic notes (avoid repeating): {episodic_notes}\n"
        )
        return await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_input,
            schema_cls=GeneratedScenarioPayload,
        )

    async def analyze_production(
        self,
        *,
        modality: str,
        session_mode: str,
        session_track: str,
        topic_title: str,
        cefr_band: str,
        watchlist_errors: list[str],
        text_input: str | None = None,
        audio_bytes: bytes | None = None,
        audio_mime_type: str | None = None,
        tab_context: TabPromptContext | None = None,
        personal_goal: str | None = None,
    ) -> GeminiProductionAnalysis:
        """Analyze learner audio or text production via Interactions API v1 structured output."""
        persona, _tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])
        system_instruction = _append_tab_system_instruction(
            _EVALUATOR_SYSTEM_PROMPT_V1,
            tab_context,
        )
        prompt_text = (
            f"Modality: {modality}\n"
            f"Session mode/track: {session_mode}/{session_track}\n"
            f"Interlocutor persona: {persona}\n"
            f"Topic: {topic_title}\n"
            f"Target CEFR band: {cefr_band}\n"
            f"Diagnostic error watchlist (monitor quietly): {watchlist_errors}\n"
        )
        if personal_goal:
            prompt_text += (
                f"Learner's personal goal: {personal_goal}\n"
                "Set goal_achievement_mention to true only if the learner explicitly says this "
                "goal has been reached; otherwise false. Never infer it.\n"
            )
        if audio_bytes is not None:
            base64_audio = base64.b64encode(audio_bytes).decode("ascii")
            prompt_payload: str | list[dict[str, object]] = [
                {
                    "type": "text",
                    "text": (
                        f"{prompt_text}"
                        "Transcribe the learner audio faithfully and evaluate errors, "
                        "chunks, fluency metrics, and interlocutor follow-up."
                    ),
                },
                {
                    "type": "audio",
                    "data": base64_audio,
                    "mime_type": audio_mime_type or "audio/webm",
                },
            ]
        else:
            learner_text = (text_input or "").strip()
            prompt_payload = (
                f"{prompt_text}"
                f"Learner text submission:\n{learner_text}\n"
                "Evaluate errors, chunks, fluency summary, and interlocutor follow-up."
            )

        return await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_payload,
            schema_cls=GeminiProductionAnalysis,
        )

    async def synthesize_tts(
        self,
        *,
        text: str,
        style: str,
        voice: str = "Kore",
    ) -> bytes:
        """Synthesize unary WAV speech audio via Gemini TTS (v1beta Interactions API)."""
        return await asyncio.to_thread(
            self._synthesize_tts_sync,
            text=text,
            style=style,
            voice=voice,
        )

    async def evaluate_cefr_placement(
        self,
        *,
        input_modality: Literal["text", "audio_transcript"],
        task_prompt: str,
        user_response: str,
        tab_context: TabPromptContext | None = None,
    ) -> CefrEvaluationOutput:
        """Evaluate learner English sample into calibrated CEFR assessment JSON."""
        prompt_input = (
            f"input_modality: {input_modality}\n"
            f"task_prompt: {task_prompt.strip()}\n"
            f"user_response:\n{user_response.strip()}"
        )
        system_instruction = _append_tab_system_instruction(
            CEFR_ASSESSMENT_SYSTEM_PROMPT,
            tab_context,
        )
        return await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_input,
            schema_cls=CefrEvaluationOutput,
            temperature=0.15,
        )

    async def curate_music_excerpts(
        self,
        *,
        title: str,
        artist: str,
        cefr_band: str,
        timed_lines: list[LrcLineDTO],
        tab_context: TabPromptContext | None = None,
    ) -> MusicCurationOutput:
        """Curate 6-15s song excerpts via Gemini Interactions API structured output."""
        tab_enabled = bool(tab_context is not None and tab_context.enabled)
        level_note = build_music_curator_level_note(cefr_band, tab_enabled=tab_enabled)
        system_instruction = f"{MUSIC_EXCERPT_CURATOR_PROMPT}\n\n{level_note}"
        bounded_lines = "\n".join(f"[{line.time:.2f}] {line.text}" for line in timed_lines[:90])
        prompt_input = (
            f"Song: {title}\n"
            f"Artist: {artist or 'Unknown'}\n"
            f"Learner CEFR level: {cefr_band}\n"
            "Select 1 to 3 high-value 6-15s excerpts from these timed .lrc lines:\n"
            f"{bounded_lines}"
        )
        return await asyncio.to_thread(
            self._create_structured_sync,
            system_instruction=system_instruction,
            prompt_input=prompt_input,
            schema_cls=MusicCurationOutput,
        )
