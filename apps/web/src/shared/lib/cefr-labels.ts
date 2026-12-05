import type {
  CefrBand,
  CefrCriteriaBreakdown,
  CefrErrorCategory,
} from "@/shared/api/contracts";

export type CefrCriterionKey = keyof CefrCriteriaBreakdown;

const NEXT_CEFR_TARGET_MAP: Readonly<Record<CefrBand, string>> = {
  pre_A1: "A1",
  A1: "A2",
  A2: "B1",
  B1: "B2",
  B2: "C1",
  C1: "C2",
  C2: "C2+",
};

export function getNextCefrTarget(band: CefrBand): string {
  return NEXT_CEFR_TARGET_MAP[band];
}

export const CEFR_BAND_DESCRIPTIONS: Readonly<Record<CefrBand, string>> = {
  pre_A1: "Começando do zero (iniciante absoluto)",
  A1: "Iniciante (Breakthrough)",
  A2: "Básico (Waystage)",
  B1: "Intermediário (Threshold)",
  B2: "Intermediário Avançado (Vantage)",
  C1: "Avançado (Effective Operational Proficiency)",
  C2: "Maestria (Mastery)",
};

/** Display label for a level; pre_A1 reads as "Pré-A1". */
export function formatCefrBandLabel(band: CefrBand): string {
  return band === "pre_A1" ? "Pré-A1" : band;
}

export const CEFR_CRITERION_LABELS: Readonly<
  Record<CefrCriterionKey, { readonly title: string; readonly description: string }>
> = {
  lexical_range: {
    title: "Amplitude Lexical",
    description: "Variedade de vocabulário, precisão e colocações naturais",
  },
  grammatical_accuracy: {
    title: "Precisão Gramatical",
    description: "Controle de tempos verbais, concordância e determinantes",
  },
  syntactic_complexity: {
    title: "Complexidade Sintática",
    description: "Uso de subordinação, condicionais e variedade de cláusulas",
  },
  coherence_and_cohesion: {
    title: "Coerência e Coesão",
    description: "Fluxo lógico do discurso e uso efetivo de conectores",
  },
};

export function formatCefrCriterionLabel(criterion: CefrCriterionKey): string {
  return CEFR_CRITERION_LABELS[criterion].title;
}

export const CEFR_ERROR_CATEGORY_LABELS: Readonly<Record<CefrErrorCategory, string>> = {
  verb_tense: "Tempo Verbal",
  subject_verb_agreement: "Concordância Verbal",
  preposition: "Preposição",
  article_determiner: "Artigo / Determinante",
  word_order: "Ordem das Palavras",
  false_friend_l1: "Falso Cognato (PT → EN)",
  collocation_vocabulary: "Vocabulário / Colocação",
  mechanics_spelling: "Ortografia / Pontuação",
};

export function formatCefrErrorCategoryLabel(category: CefrErrorCategory): string {
  return CEFR_ERROR_CATEGORY_LABELS[category];
}
