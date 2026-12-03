"""Gemini API Interactions v1 client, typed contracts, and deterministic local stub."""

from __future__ import annotations

import asyncio
import base64
import io
import re
import wave
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict, Field

from features.feedback_loop.schemas import AllowedHintType, ErrorCategory
from features.memory_rag.schemas import SalienceLevel

_ModelT = TypeVar("_ModelT", bound=BaseModel)
_WORD_RE = re.compile(r"[a-zA-Z0-9']+")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")

_STUB_TTS_SAMPLE_RATE: int = 24000
_STUB_TTS_DURATION_SEC: float = 0.25
_STUB_TTS_NUM_FRAMES: int = int(_STUB_TTS_SAMPLE_RATE * _STUB_TTS_DURATION_SEC)

_FILLER_WORDS: frozenset[str] = frozenset({"uh", "um", "erm", "er", "hmm", "hm"})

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
    ) -> str:
        """Return a safe, leak-free pedagogical hint tailored to category and hint_type."""
        _ = (original_span, target_correction, context_sentence)
        category_hints = _STUB_HINTS_BY_CATEGORY.get(
            error_category, _STUB_HINTS_BY_CATEGORY["verb_tense"]
        )
        return category_hints.get(hint_type, category_hints["metalinguistic_clue"])

    async def verify_feedback_attempt(
        self,
        *,
        original_span: str,
        target_correction: str,
        error_category: str,
        user_attempt: str,
        stage: Literal["stage_1_prompt", "stage_2_recast"],
    ) -> AttemptVerificationResult:
        """Deterministically evaluate a Stage 1 self-repair or Stage 2 original sentence."""
        _ = error_category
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
    ) -> GeneratedScenarioPayload:
        """Generate a deterministic i+1 production scenario without external API calls."""
        _ = (consolidated_items, episodic_notes)
        persona, tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])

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

        return GeminiProductionAnalysis(
            transcript=transcript,
            asr_confidence=asr_confidence,
            hesitation_ratio=hesitation_ratio,
            speech_rate_wpm=speech_rate_wpm,
            fluency_summary=fluency_summary,
            interlocutor_followup=self._build_track_followup(session_track, topic_title),
            detected_errors=detected_errors,
            detected_chunks=detected_chunks,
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
        if self._thinking_level == "minimal" and (
            self._model.startswith("gemini-4") or self._model.startswith("gemini-3.8")
        ):
            return "low"
        return self._thinking_level

    def _get_client(self) -> object:
        from google import genai

        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _get_tts_client(self) -> object:
        from google import genai

        if self._tts_client is None:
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
    ) -> _ModelT:
        client = self._get_client()
        interaction = client.interactions.create(  # type: ignore[attr-defined]
            model=self._model,
            system_instruction=system_instruction,
            input=prompt_input,
            response_format={
                "type": "text",
                "mime_type": "application/json",
                "schema": schema_cls.model_json_schema(),
            },
            generation_config={"thinking_level": self._effective_thinking_level()},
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
    ) -> str:
        """Generate a Stage 1 non-leaking hint via Interactions API v1 structured output."""
        system_instruction = (
            "You are an SLA corrective feedback tutor applying Lyster & Saito Stage 1 prompts. "
            "Return ONLY valid JSON with a concise English hint_prompt. "
            "STRICTLY FORBIDDEN: never include the corrected target words, never give an "
            "explicit recast, and never include Portuguese translation."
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
    ) -> AttemptVerificationResult:
        """Verify whether the learner's attempt repaired or applied the target rule."""
        system_instruction = (
            "You are a strict SLA grammar evaluator. Return ONLY valid JSON matching "
            "AttemptVerificationResult. For stage_1_prompt verify the learner fixed the "
            "targeted error in original_span. For stage_2_recast verify the learner applied "
            "the same grammatical/collocational rule accurately in an original new sentence."
        )
        prompt_input = (
            f"Stage: {stage}\n"
            f"Error category: {error_category}\n"
            f"Original erroneous span: {original_span}\n"
            f"Reference correction: {target_correction}\n"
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
    ) -> GeneratedScenarioPayload:
        """Generate an i+1 production scenario via Interactions API v1 structured output."""
        persona, tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])
        system_instruction = (
            f"You are a {persona} conducting an English {modality} session ({session_mode}/"
            f"{session_track}) calibrated to CEFR {cefr_band} under Krashen's i+1 hypothesis. "
            "Keep 85%-90% familiar consolidated language and design open prompts that naturally "
            "elicit the 2-3 target structures without explicitly naming grammar rules or "
            "translating into Portuguese. Return ONLY valid JSON matching GeneratedScenarioPayload."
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
    ) -> GeminiProductionAnalysis:
        """Analyze learner audio or text production via Interactions API v1 structured output."""
        persona, _tts_style = _TRACK_PERSONAS.get(session_track, _TRACK_PERSONAS["curated_topics"])
        prompt_text = (
            f"Modality: {modality}\n"
            f"Session mode/track: {session_mode}/{session_track}\n"
            f"Interlocutor persona: {persona}\n"
            f"Topic: {topic_title}\n"
            f"Target CEFR band: {cefr_band}\n"
            f"Diagnostic error watchlist (monitor quietly): {watchlist_errors}\n"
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
            system_instruction=_EVALUATOR_SYSTEM_PROMPT_V1,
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
