"""Explicit choice kinds and short warnings (pedagogy-engine §7.4, model p12).

Evidence-based defaults are defaults, not locks: when the learner explicitly picks
something the evidence advises against, the system respects it and shows a short warning.
"""

from __future__ import annotations

from enum import StrEnum


class ExplicitChoiceKind(StrEnum):
    """Kinds of explicit choices persisted in the explicit_choices collection."""

    REVEAL_ANSWER = "reveal_answer"
    MORE_NEW_UNITS = "more_new_units"
    INTENSITY_ON_ACCELERATED = "intensity_on_accelerated"
    PRESSURE_REHEARSAL_TAB = "pressure_rehearsal_tab"
    MULTIPLE_CHOICE_ONLY = "multiple_choice_only"
    DISABLE_ADAPTATIONS = "disable_adaptations"


EXPLICIT_CHOICE_WARNINGS_PT: dict[ExplicitChoiceKind, str] = {
    ExplicitChoiceKind.REVEAL_ANSWER: (
        "Tudo bem, aqui está a resposta. Só um aviso: tentar sozinho com a pista costuma "
        "fixar melhor. Agora crie uma frase sua usando essa forma."
    ),
    ExplicitChoiceKind.MORE_NEW_UNITS: (
        "Combinado, hoje entra mais conteúdo novo. Só um aviso: novidade demais num dia "
        "pode atrapalhar a memória do que já está em revisão."
    ),
    ExplicitChoiceKind.INTENSITY_ON_ACCELERATED: (
        "Combinado, seguimos com mais intensidade. Só um aviso: em dias agitados, um "
        "ritmo mais calmo costuma ajudar. Você pode parar quando quiser, sem perder nada."
    ),
    ExplicitChoiceKind.PRESSURE_REHEARSAL_TAB: (
        "Combinado, vamos ao Ensaio sob Pressão. Só um aviso: hoje seu dia não está "
        "estável, e a pressão pode cansar mais. Você pode parar quando quiser, sem perder nada."
    ),
    ExplicitChoiceKind.MULTIPLE_CHOICE_ONLY: (
        "Combinado. Só um aviso: escolher entre opções ajuda no começo, mas lembrar e "
        "falar sozinho é o que destrava a fala."
    ),
    ExplicitChoiceKind.DISABLE_ADAPTATIONS: (
        "Combinado, as adaptações ficam desligadas. Você pode ligá-las de novo quando quiser."
    ),
}


def warning_for(kind: ExplicitChoiceKind) -> str:
    """Return the short PT-BR warning shown when the learner makes this explicit choice."""
    return EXPLICIT_CHOICE_WARNINGS_PT[kind]
