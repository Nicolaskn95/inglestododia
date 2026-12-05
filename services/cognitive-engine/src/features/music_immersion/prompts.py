"""Canonical SLA prompt specification and Pydantic schemas for Gemini music curation."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MusicTargetType = Literal["phrasal_verb", "idiom", "slang", "collocation"]
MusicRegisterType = Literal["informal", "neutral", "poetic", "slang"]


class LrcLineDTO(BaseModel):
    """Single time-aligned lyric line inside a song excerpt."""

    model_config = ConfigDict(extra="forbid")

    time: float = Field(ge=0.0)
    text: str = Field(min_length=1, max_length=240)


class SpokenToStandardDTO(BaseModel):
    """Mapping between sung connected-speech reductions and standard written English."""

    model_config = ConfigDict(extra="forbid")

    spoken: str = Field(min_length=1, max_length=80)
    standard: str = Field(min_length=1, max_length=120)


class MusicTargetDTO(BaseModel):
    """Target expression and connected-speech forms extracted from a lyric excerpt."""

    model_config = ConfigDict(extra="forbid")

    phrase: str = Field(min_length=1, max_length=120)
    type: MusicTargetType
    register: MusicRegisterType
    spokenToStandard: list[SpokenToStandardDTO] = Field(default_factory=list)


class DetectiveChallengeDTO(BaseModel):
    """Full stored Context-Inference + Focus-on-Form challenge (including answer key)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=5, max_length=280)
    options: list[str] = Field(min_length=3, max_length=3)
    correctIndex: int = Field(ge=0, le=2)
    contextClue: str = Field(min_length=3, max_length=320)
    formNote: str = Field(min_length=3, max_length=360)


class CuratedMusicExcerptDTO(BaseModel):
    """Single excerpt matching the canonical Gemini curation schema."""

    model_config = ConfigDict(extra="forbid")

    startSeconds: float = Field(ge=0.0)
    endSeconds: float = Field(gt=0.0)
    lines: list[LrcLineDTO] = Field(min_length=1)
    target: MusicTargetDTO
    detectiveChallenge: DetectiveChallengeDTO


class MusicCurationOutput(BaseModel):
    """Top-level structured output returned by Gemini for music lyric curation."""

    model_config = ConfigDict(extra="forbid")

    selectedExcerpts: list[CuratedMusicExcerptDTO] = Field(default_factory=list)


MUSIC_EXCERPT_CURATOR_PROMPT: str = (
    "Você é um especialista em Aquisição de Segunda Língua (SLA) e design instrucional de "
    "inglês.\n"
    "Sua tarefa é analisar trechos sincronizados de letras de músicas em inglês e criar "
    'exercícios no formato "Detetive de Contexto" (Context Inference) combinados com '
    '"Focus on Form".\n\n'
    "DIRETRIZES PEDAGÓGICAS:\n"
    "1. Seleção do Alvo: Escolha uma expressão idiomática, phrasal verb, gíria ou colocação "
    "natural que possa ser inferida pelo contexto emocional ou narrativo do trecho. Evite "
    'palavras excessivamente básicas (ex: "love", "happy") ou metáforas tão abstratas que '
    "sejam impossíveis de deduzir.\n"
    "2. Desafio de Inferência (Generation Effect): Crie uma pergunta objetiva e 3 alternativas "
    "em português (ou inglês simples, conforme solicitado). Apenas 1 alternativa deve refletir "
    "o sentido real no contexto da música. As 2 distratoras devem ser plausíveis (como "
    "traduções literais armadilha), mas incorretas naquele contexto.\n"
    "3. Focus on Form & Fala Cantada: Explique de forma curta (máximo 2 frases) como a "
    "expressão funciona na gramática/uso real e, se houver contrações ou fala conectada no "
    'trecho (ex: "gonna", "wanna", "ain\'t", "\'cause"), aponte a forma padrão escrita.\n'
    "4. Janela de Tempo: Calcule `startSeconds` (2 segundos antes da primeira linha do "
    "contexto) e `endSeconds` (2 segundos após a última linha do contexto), garantindo um "
    "recorte de 6 a 15 segundos.\n\n"
    "REGRAS DE SAÍDA:\n"
    "- Responda EXCLUSIVAMENTE com um objeto JSON válido, sem markdown (```json) e sem texto "
    "adicional.\n"
    "- Preencha `selectedExcerpts` seguindo rigorosamente o schema JSON fornecido."
)


def build_music_curator_level_note(cefr_band: str, *, tab_enabled: bool = False) -> str:
    """Return CEFR and TAB calibration guidance appended for the Gemini Interactions call."""
    band = cefr_band.strip().upper() or "B1"
    parts = [
        f"Target learner CEFR band: {band}.",
        (
            "For A1/A2 learners, keep question, options, contextClue, and formNote in "
            "clear everyday Portuguese with zero abstract linguistics jargon, and pick "
            "frequent, concrete multi-word expressions (2-4 lines per excerpt)."
            if band.upper() in {"PRE_A1", "A1", "A2"}
            else "Keep formNote concise (max 2 sentences) in Portuguese paired with clear L2 usage."
        ),
    ]
    if tab_enabled:
        parts.append(
            "TAB cognitive-accessibility mode is active: keep each excerpt to 2-4 lines "
            "focused strictly on 1 clear target phrase, with calm, validating phrasing."
        )
    return "\n".join(parts)
