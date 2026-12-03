import type {
  AllowedHintType,
  ErrorCategory,
  SalienceLevel,
} from "@/shared/api/contracts";

export function formatHintTypeLabel(hintType: AllowedHintType): string {
  switch (hintType) {
    case "metalinguistic_clue":
      return "Pista Metalinguística";
    case "clarification_request":
      return "Pedido de Esclarecimento";
    case "elicitation":
      return "Elicitação";
  }
}

export function formatErrorCategoryLabel(category: ErrorCategory): string {
  switch (category) {
    case "verb_tense":
      return "Tempo Verbal";
    case "preposition":
      return "Preposição";
    case "lexical_collocation":
      return "Colocação Lexical";
    case "syntax_order":
      return "Ordem Sintática";
    case "subject_verb_agreement":
      return "Concordância Verbal";
    case "article_determiner":
      return "Artigo / Determinante";
    case "conditional_modality":
      return "Condicional / Modal";
    case "morphological_inflection":
      return "Flexão Morfológica";
    case "pronunciation_intelligibility":
      return "Clareza na Pronúncia";
  }
}

export function formatSalienceLevelL2Label(level: SalienceLevel): string {
  switch (level) {
    case "bound":
      return "Bound morpheme";
    case "contracted":
      return "Contraction";
    case "homophonous":
      return "Homophonous form";
    case "salient":
      return "Structural chunk";
  }
}
