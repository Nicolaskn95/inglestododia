import {
  DURATION_OPTIONS,
  type CreateSessionRequest,
  type DurationMinutes,
  type Modality,
  type SessionMode,
  type SessionTrack,
  type TimeAllocation,
} from "@/shared/api/contracts";

export const MIN_FREE_TOPIC_LENGTH = 3;
export const MAX_FREE_TOPIC_LENGTH = 160;

export const MODE_TRACK_COMPATIBILITY: Readonly<
  Record<SessionMode, readonly SessionTrack[]>
> = {
  interview_prep: ["hr_interview", "tech_interview"],
  daily_learning: ["curated_topics", "free_topic"],
} as const;

export interface SessionSetupValidationResult {
  readonly valid: boolean;
  readonly error?: string;
}

/**
 * Splits a session duration strictly into 20% Warmup / 60% Production / 20% Feedback
 * and computes the FSRS active-recall item cap (clamped between 2 and 5 items).
 */
export function calculateTimeAllocation(
  durationMinutes: DurationMinutes,
): TimeAllocation {
  const totalSeconds = durationMinutes * 60;
  const warmupSeconds = Math.round(totalSeconds * 0.2);
  const productionSeconds = Math.round(totalSeconds * 0.6);
  const feedbackSeconds = totalSeconds - warmupSeconds - productionSeconds;
  const warmupItemCap = Math.min(5, Math.max(2, Math.floor(warmupSeconds / 60)));

  return {
    duration_minutes: durationMinutes,
    total_seconds: totalSeconds,
    warmup_seconds: warmupSeconds,
    production_seconds: productionSeconds,
    feedback_seconds: feedbackSeconds,
    warmup_pct: 20,
    production_pct: 60,
    feedback_pct: 20,
    warmup_item_cap: warmupItemCap,
  };
}

export function isTrackCompatibleWithMode(
  mode: SessionMode,
  track: SessionTrack,
): boolean {
  const allowedTracks = MODE_TRACK_COMPATIBILITY[mode];
  return allowedTracks.includes(track);
}

export function getDefaultTrackForMode(mode: SessionMode): SessionTrack {
  return mode === "interview_prep" ? "hr_interview" : "curated_topics";
}

export function getAllowedTracksForMode(
  mode: SessionMode,
): readonly SessionTrack[] {
  return MODE_TRACK_COMPATIBILITY[mode];
}

/**
 * Validates session configuration before submitting POST /api/v1/sessions.
 * Enforces mode x track compatibility and free_topic minimum length (>= 3 trimmed chars).
 */
export function validateSessionSetup(
  input: CreateSessionRequest,
  options?: { readonly allowMicroDuration?: boolean },
): SessionSetupValidationResult {
  // v2 (model p11): 5 minutes is available for every profile; the option is kept for
  // backward compatibility of callers.
  void options?.allowMicroDuration;
  if (!DURATION_OPTIONS.includes(input.duration_minutes)) {
    return {
      valid: false,
      error: "Selecione uma duração válida: 5, 10, 15, 20 ou 30 minutos.",
    };
  }

  if (input.session_type === "pressure_rehearsal") {
    const spec = input.rehearsal_spec;
    if (!spec || spec.context.trim().length < 2 || spec.role.trim().length < 2) {
      return {
        valid: false,
        error: "Para o Ensaio sob Pressão, diga a empresa (ou contexto) e a vaga.",
      };
    }
  }

  if (input.modality !== "speaking" && input.modality !== "writing") {
    return {
      valid: false,
      error: "Selecione uma modalidade válida: Fala (Speaking) ou Escrita (Writing).",
    };
  }

  if (
    input.session_mode !== "interview_prep" &&
    input.session_mode !== "daily_learning"
  ) {
    return {
      valid: false,
      error: "Selecione um modo de treino válido.",
    };
  }

  if (!isTrackCompatibleWithMode(input.session_mode, input.session_track)) {
    return {
      valid: false,
      error:
        input.session_mode === "interview_prep"
          ? "No modo Preparo para Entrevista, escolha Entrevista RH ou Entrevista Técnica."
          : "No modo Treino Diário Variado, escolha Temas Curados ou Assunto Livre.",
    };
  }

  if (input.session_track === "free_topic") {
    const trimmedTopic = (input.custom_topic ?? "").trim();
    if (trimmedTopic.length < MIN_FREE_TOPIC_LENGTH) {
      return {
        valid: false,
        error: `Informe um assunto livre com pelo menos ${MIN_FREE_TOPIC_LENGTH} caracteres.`,
      };
    }
    if (trimmedTopic.length > MAX_FREE_TOPIC_LENGTH) {
      return {
        valid: false,
        error: `O assunto livre deve ter no máximo ${MAX_FREE_TOPIC_LENGTH} caracteres.`,
      };
    }
  }

  return { valid: true };
}

export function estimateSessionXp(durationMinutes: DurationMinutes): number {
  switch (durationMinutes) {
    case 5:
      return 20;
    case 10:
      return 30;
    case 15:
      return 45;
    case 20:
      return 60;
    case 30:
      return 90;
  }
}

export function formatSecondsAsClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function formatSessionModeLabel(mode: SessionMode): string {
  return mode === "interview_prep"
    ? "Preparo para Entrevista"
    : "Treino Diário Variado";
}

export function formatSessionTrackLabel(track: SessionTrack): string {
  switch (track) {
    case "hr_interview":
      return "Entrevista RH (STAR & Screening)";
    case "tech_interview":
      return "Entrevista Técnica (Arquitetura & Trade-offs)";
    case "curated_topics":
      return "Temas Curados (i+1)";
    case "free_topic":
      return "Assunto Livre";
  }
}

export function formatModalityLabel(modality: Modality): string {
  return modality === "speaking"
    ? "Fala (Speaking Studio)"
    : "Escrita (Writing Editor)";
}
