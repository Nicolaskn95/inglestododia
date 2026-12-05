import {
  clearStoredAuthToken,
  notifyUnauthorized,
  readStoredAuthToken,
} from "@/features/auth/token-storage";
import type {
  AuthTokenResponse,
  CefrAssessmentRequest,
  CefrOnboardingResponse,
  CompleteSessionRequest,
  CreateSessionRequest,
  DailyDiagnosticSummaryResponse,
  ExplicitRevealRequest,
  FeedbackTurnResponse,
  HomeDashboardResponse,
  LoginRequest,
  LogoutResponse,
  MusicAttemptRequest,
  MusicAttemptResponse,
  MusicCatalogResponse,
  MusicCurateRequest,
  MusicCurateResponse,
  MusicPracticeRequest,
  MusicPracticeResponse,
  MusicSearchRequest,
  MusicSearchResponse,
  NoticingActivateResponse,
  NoticingConfirmRequest,
  NoticingConfirmResponse,
  ProductionTurnResponse,
  ProductionTurnTextRequest,
  SessionBootstrapResponse,
  SkipCefrOnboardingRequest,
  Stage2RecastResponse,
  CefrBand,
  GoalCheckAnswerRequest,
  LearnerProfileResponse,
  SetGoalRequest,
  SpeechNudgeAnswerResponse,
  UpdateLearnerPreferencesRequest,
  SubmitFeedbackAttemptRequest,
  TelemetryOverviewResponse,
  TtsSynthesizeRequest,
  UpdatePreferencesRequest,
  UserSessionDTO,
  WarmupEvaluationResponse,
  WarmupSubmitRequest,
} from "./contracts";

export type ApiErrorKind =
  | "validation"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "server"
  | "network";

export interface ApiClientErrorInit {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly message: string;
  readonly code?: string;
  readonly detail?: unknown;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly code?: string;
  readonly detail?: unknown;

  constructor(init: ApiClientErrorInit) {
    super(init.message);
    this.name = "ApiClientError";
    this.status = init.status;
    this.kind = init.kind;
    this.code = init.code;
    this.detail = init.detail;
  }
}

export interface ApiRequestOptions {
  readonly baseUrl?: string;
  readonly signal?: AbortSignal;
  readonly fetcher?: typeof fetch;
  readonly getAuthToken?: () => string | null;
  readonly onUnauthorized?: () => void;
  readonly skipAuth?: boolean;
}

export interface ApiClientPort {
  login(
    req: LoginRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<AuthTokenResponse>;
  logout(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LogoutResponse>;
  fetchMe(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<UserSessionDTO>;
  updatePreferences(
    req: UpdatePreferencesRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<UserSessionDTO>;
  submitCefrOnboarding(
    req: CefrAssessmentRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<CefrOnboardingResponse>;
  fetchLatestCefrAssessment(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<CefrOnboardingResponse>;
  skipCefrOnboarding?(
    req?: SkipCefrOnboardingRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<UserSessionDTO>;
  fetchHomeDashboard(options?: Pick<ApiRequestOptions, "signal">): Promise<HomeDashboardResponse>;
  createSession(
    req: CreateSessionRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<SessionBootstrapResponse>;
  fetchSession(
    sessionId: string,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<SessionBootstrapResponse>;
  submitWarmupItem(
    sessionId: string,
    unitId: string,
    req: WarmupSubmitRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<WarmupEvaluationResponse>;
  submitProductionTextTurn(
    sessionId: string,
    req: ProductionTurnTextRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<ProductionTurnResponse>;
  submitProductionAudioTurn(
    sessionId: string,
    formData: FormData,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<ProductionTurnResponse>;
  synthesizeTts(
    sessionId: string,
    req: TtsSynthesizeRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<Blob>;
  confirmNoticingSpan(
    spanId: string,
    req: NoticingConfirmRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<NoticingConfirmResponse>;
  activateSessionNoticing(
    sessionId: string,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<NoticingActivateResponse>;
  submitFeedbackAttempt(
    errorNodeId: string,
    req: SubmitFeedbackAttemptRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<FeedbackTurnResponse>;
  submitFeedbackAudioAttempt(
    errorNodeId: string,
    formData: FormData,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<FeedbackTurnResponse>;
  /** v2 (p12, p16): show the answer at the learner's explicit request (after the warning). */
  requestExplicitReveal(
    errorNodeId: string,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<Stage2RecastResponse>;
  /** v2 (p22): end a Pressure Rehearsal and start its post-rehearsal hint cycles. */
  finishRehearsal(
    sessionId: string,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<SessionBootstrapResponse>;
  /** v2 learner profile (§7.2-§7.4): motivations, goal, level, preferences, nudges. */
  fetchLearnerProfile(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  updateMotivations(
    motivations: readonly string[],
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  skipMotivations(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  setPersonalGoal(
    req: SetGoalRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  answerGoalCheck(
    req: GoalCheckAnswerRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  answerLevelProposal(
    accept: boolean,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  setLearnerLevel(
    cefrBand: CefrBand,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  updateLearnerPreferences(
    req: UpdateLearnerPreferencesRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<LearnerProfileResponse>;
  answerSpeechNudge(
    accepted: boolean,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<SpeechNudgeAnswerResponse>;
  completeSession(
    sessionId: string,
    req?: CompleteSessionRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<DailyDiagnosticSummaryResponse>;
  fetchSessionSummary(
    sessionId: string,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<DailyDiagnosticSummaryResponse>;
  fetchTelemetryOverview(
    windowDays?: number,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<TelemetryOverviewResponse>;
  fetchMusicCatalog?(
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<MusicCatalogResponse>;
  searchMusicVideos?(
    req: MusicSearchRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<MusicSearchResponse>;
  curateMusicTrack?(
    req: MusicCurateRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<MusicCurateResponse>;
  submitMusicAttempt?(
    excerptId: string,
    req: MusicAttemptRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<MusicAttemptResponse>;
  submitMusicPractice?(
    excerptId: string,
    req: MusicPracticeRequest,
    options?: Pick<ApiRequestOptions, "signal">,
  ): Promise<MusicPracticeResponse>;
}

const DEFAULT_API_URL = "http://localhost:8000";

export function getApiBaseUrl(override?: string): string {
  const raw = override ?? process.env.NEXT_PUBLIC_API_URL ?? DEFAULT_API_URL;
  return raw.replace(/\/+$/, "");
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function extractFastApiError(
  payload: unknown,
  fallbackMessage: string,
): { message: string; code?: string } {
  if (!isRecord(payload)) {
    return { message: fallbackMessage };
  }

  if (isRecord(payload.error)) {
    const errCode = typeof payload.error.code === "string" ? payload.error.code : undefined;
    const errMsg =
      typeof payload.error.message === "string" && payload.error.message.trim().length > 0
        ? payload.error.message
        : fallbackMessage;
    if (errCode === "NOTICING_WINDOW_EXPIRED") {
      return {
        code: errCode,
        message:
          "A janela de 120s de atenção imediata (Schmidt Noticing) expirou. Envie um novo turno para confirmar dentro de 120s.",
      };
    }
    return { message: errMsg, code: errCode };
  }

  const code = typeof payload.code === "string" ? payload.code : undefined;
  const detail = payload.detail;

  if (typeof detail === "string" && detail.trim().length > 0) {
    return { message: detail, code };
  }

  if (Array.isArray(detail) && detail.length > 0) {
    const messages = detail
      .map((item) => {
        if (!isRecord(item)) {
          return null;
        }
        const msg = typeof item.msg === "string" ? item.msg : null;
        const loc = Array.isArray(item.loc)
          ? item.loc
              .filter(
                (part): part is string | number =>
                  typeof part === "string" || typeof part === "number",
              )
              .join(".")
          : null;
        if (msg && loc) {
          return `${loc}: ${msg}`;
        }
        return msg;
      })
      .filter((entry): entry is string => entry !== null);

    if (messages.length > 0) {
      return { message: messages.join(" · "), code };
    }
  }

  if (typeof payload.message === "string" && payload.message.trim().length > 0) {
    return { message: payload.message, code };
  }

  return { message: fallbackMessage, code };
}

function classifyHttpError(status: number): ApiErrorKind {
  if (status === 422 || status === 400) {
    return "validation";
  }
  if (status === 401) {
    return "unauthorized";
  }
  if (status === 403) {
    return "forbidden";
  }
  if (status === 404) {
    return "not_found";
  }
  return "server";
}

async function parseJsonSafe(response: Response): Promise<unknown> {
  const contentType = response.headers.get("content-type") ?? "";
  if (!contentType.includes("application/json")) {
    return null;
  }
  try {
    return (await response.json()) as unknown;
  } catch {
    return null;
  }
}

function buildHttpApiError(status: number, parsedPayload: unknown): ApiClientError {
  const fallback =
    status === 401
      ? "Sessão expirada ou credenciais inválidas. Faça login novamente."
      : status === 403
        ? "Acesso restrito. Conclua o nivelamento CEFR inicial para continuar."
        : status === 422
          ? "Os dados enviados para a sessão não passaram na validação pedagógica (HTTP 422)."
          : status === 404
            ? "Recurso não encontrado no motor cognitivo."
            : `Erro inesperado no motor cognitivo (HTTP ${status}).`;

  const extracted = extractFastApiError(parsedPayload, fallback);
  return new ApiClientError({
    status,
    kind: classifyHttpError(status),
    message: extracted.message,
    code: extracted.code,
    detail: parsedPayload,
  });
}

function buildAuthHeaders(options?: ApiRequestOptions): Record<string, string> {
  if (options?.skipAuth) {
    return {};
  }
  const token = (options?.getAuthToken ?? readStoredAuthToken)();
  if (!token) {
    return {};
  }
  return { Authorization: `Bearer ${token}` };
}

function handleUnauthorizedResponse(
  path: string,
  status: number,
  options?: ApiRequestOptions,
): void {
  if (status !== 401 || options?.skipAuth || path === "/api/v1/auth/login") {
    return;
  }
  clearStoredAuthToken();
  if (options?.onUnauthorized) {
    options.onUnauthorized();
  } else {
    notifyUnauthorized();
  }
}

async function executeFetch(
  path: string,
  init: RequestInit,
  options?: ApiRequestOptions,
): Promise<Response> {
  const baseUrl = getApiBaseUrl(options?.baseUrl);
  const fetcher = options?.fetcher ?? fetch;
  const url = `${baseUrl}${path}`;

  try {
    return await fetcher(url, {
      ...init,
      signal: options?.signal ?? init.signal,
    });
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiClientError({
      status: 0,
      kind: "network",
      message: `Não foi possível conectar ao motor cognitivo (${baseUrl}). Verifique se a API FastAPI está em execução.`,
      detail: error,
    });
  }
}

async function requestJson<T>(
  path: string,
  init: Omit<RequestInit, "headers">,
  options?: ApiRequestOptions,
): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(init.body !== undefined && !isFormData ? { "Content-Type": "application/json" } : {}),
    ...buildAuthHeaders(options),
  };

  const response = await executeFetch(
    path,
    {
      ...init,
      headers,
    },
    options,
  );

  const parsedPayload = await parseJsonSafe(response);

  if (!response.ok) {
    handleUnauthorizedResponse(path, response.status, options);
    throw buildHttpApiError(response.status, parsedPayload);
  }

  return parsedPayload as T;
}

async function requestBlob(
  path: string,
  init: Omit<RequestInit, "headers">,
  options?: ApiRequestOptions,
): Promise<Blob> {
  const headers: Record<string, string> = {
    Accept: "audio/wav, audio/*;q=0.9, application/json;q=0.5",
    ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
    ...buildAuthHeaders(options),
  };

  const response = await executeFetch(
    path,
    {
      ...init,
      headers,
    },
    options,
  );

  if (!response.ok) {
    handleUnauthorizedResponse(path, response.status, options);
    const parsedPayload = await parseJsonSafe(response);
    throw buildHttpApiError(response.status, parsedPayload);
  }

  return response.blob();
}

export type ApiClientConfig = Pick<ApiRequestOptions, "baseUrl" | "fetcher"> & {
  readonly getAuthToken?: () => string | null;
  readonly onUnauthorized?: () => void;
};

export function createApiClient(config?: ApiClientConfig): ApiClientPort {
  return {
    login(req, options) {
      return requestJson<AuthTokenResponse>(
        "/api/v1/auth/login",
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal, skipAuth: true },
      );
    },
    logout(options) {
      return requestJson<LogoutResponse>(
        "/api/v1/auth/logout",
        { method: "POST" },
        { ...config, signal: options?.signal },
      );
    },
    fetchMe(options) {
      return requestJson<UserSessionDTO>(
        "/api/v1/auth/me",
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    updatePreferences(req, options) {
      return requestJson<UserSessionDTO>(
        "/api/v1/auth/preferences",
        {
          method: "PATCH",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitCefrOnboarding(req, options) {
      return requestJson<CefrOnboardingResponse>(
        "/api/v1/onboarding/cefr",
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    fetchLatestCefrAssessment(options) {
      return requestJson<CefrOnboardingResponse>(
        "/api/v1/onboarding/cefr/latest",
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    skipCefrOnboarding(req, options) {
      return requestJson<UserSessionDTO>(
        "/api/v1/onboarding/cefr/skip",
        {
          method: "POST",
          body: JSON.stringify(req ?? {}),
        },
        { ...config, signal: options?.signal },
      );
    },
    fetchHomeDashboard(options) {
      return requestJson<HomeDashboardResponse>(
        "/api/v1/dashboard/home",
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    createSession(req, options) {
      return requestJson<SessionBootstrapResponse>(
        "/api/v1/sessions",
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    fetchSession(sessionId, options) {
      const encodedId = encodeURIComponent(sessionId);
      return requestJson<SessionBootstrapResponse>(
        `/api/v1/sessions/${encodedId}`,
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    submitWarmupItem(sessionId, unitId, req, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      const encodedUnitId = encodeURIComponent(unitId);
      return requestJson<WarmupEvaluationResponse>(
        `/api/v1/sessions/${encodedSessionId}/warmup/${encodedUnitId}/submit`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitProductionTextTurn(sessionId, req, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestJson<ProductionTurnResponse>(
        `/api/v1/sessions/${encodedSessionId}/production/turn`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitProductionAudioTurn(sessionId, formData, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      // Do NOT set Content-Type manually: browser/fetch generates multipart boundary.
      return requestJson<ProductionTurnResponse>(
        `/api/v1/sessions/${encodedSessionId}/production/turn`,
        {
          method: "POST",
          body: formData,
        },
        { ...config, signal: options?.signal },
      );
    },
    synthesizeTts(sessionId, req, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestBlob(
        `/api/v1/sessions/${encodedSessionId}/tts`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    confirmNoticingSpan(spanId, req, options) {
      const encodedSpanId = encodeURIComponent(spanId);
      return requestJson<NoticingConfirmResponse>(
        `/api/v1/noticing/${encodedSpanId}/confirm`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    activateSessionNoticing(sessionId, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestJson<NoticingActivateResponse>(
        `/api/v1/noticing/session/${encodedSessionId}/activate`,
        {
          method: "POST",
        },
        { ...config, signal: options?.signal },
      );
    },
    submitFeedbackAttempt(errorNodeId, req, options) {
      const encodedErrorId = encodeURIComponent(errorNodeId);
      return requestJson<FeedbackTurnResponse>(
        `/api/v1/feedback/${encodedErrorId}/attempt`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitFeedbackAudioAttempt(errorNodeId, formData, options) {
      const encodedErrorId = encodeURIComponent(errorNodeId);
      return requestJson<FeedbackTurnResponse>(
        `/api/v1/feedback/${encodedErrorId}/attempt`,
        {
          method: "POST",
          body: formData,
        },
        { ...config, signal: options?.signal },
      );
    },
    requestExplicitReveal(errorNodeId, options) {
      const encodedErrorId = encodeURIComponent(errorNodeId);
      const body: ExplicitRevealRequest = { acknowledged_warning: true };
      return requestJson<Stage2RecastResponse>(
        `/api/v1/feedback/${encodedErrorId}/explicit-reveal`,
        {
          method: "POST",
          body: JSON.stringify(body),
        },
        { ...config, signal: options?.signal },
      );
    },
    finishRehearsal(sessionId, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestJson<SessionBootstrapResponse>(
        `/api/v1/sessions/${encodedSessionId}/rehearsal/finish`,
        { method: "POST" },
        { ...config, signal: options?.signal },
      );
    },
    fetchLearnerProfile(options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile",
        { method: "GET" },
        { ...config, signal: options?.signal },
      );
    },
    updateMotivations(motivations, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/motivations",
        { method: "PUT", body: JSON.stringify({ motivations }) },
        { ...config, signal: options?.signal },
      );
    },
    skipMotivations(options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/motivations/skip",
        { method: "POST" },
        { ...config, signal: options?.signal },
      );
    },
    setPersonalGoal(req, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/goal",
        { method: "PUT", body: JSON.stringify(req) },
        { ...config, signal: options?.signal },
      );
    },
    answerGoalCheck(req, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/goal/check",
        { method: "POST", body: JSON.stringify(req) },
        { ...config, signal: options?.signal },
      );
    },
    answerLevelProposal(accept, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/level-proposal",
        { method: "POST", body: JSON.stringify({ accept }) },
        { ...config, signal: options?.signal },
      );
    },
    setLearnerLevel(cefrBand, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/level",
        { method: "PUT", body: JSON.stringify({ cefr_band: cefrBand }) },
        { ...config, signal: options?.signal },
      );
    },
    updateLearnerPreferences(req, options) {
      return requestJson<LearnerProfileResponse>(
        "/api/v1/profile/preferences",
        { method: "PATCH", body: JSON.stringify(req) },
        { ...config, signal: options?.signal },
      );
    },
    answerSpeechNudge(accepted, options) {
      return requestJson<SpeechNudgeAnswerResponse>(
        "/api/v1/profile/speech-nudge",
        { method: "POST", body: JSON.stringify({ accepted }) },
        { ...config, signal: options?.signal },
      );
    },
    completeSession(sessionId, req, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestJson<DailyDiagnosticSummaryResponse>(
        `/api/v1/sessions/${encodedSessionId}/complete`,
        {
          method: "POST",
          body: JSON.stringify(req ?? { force_early_exit: false }),
        },
        { ...config, signal: options?.signal },
      );
    },
    fetchSessionSummary(sessionId, options) {
      const encodedSessionId = encodeURIComponent(sessionId);
      return requestJson<DailyDiagnosticSummaryResponse>(
        `/api/v1/sessions/${encodedSessionId}/summary`,
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    fetchTelemetryOverview(windowDays = 30, options) {
      const safeWindow = Math.min(90, Math.max(7, Math.round(windowDays)));
      return requestJson<TelemetryOverviewResponse>(
        `/api/v1/telemetry/overview?window_days=${safeWindow}`,
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    fetchMusicCatalog(options) {
      return requestJson<MusicCatalogResponse>(
        "/api/v1/music/catalog",
        { method: "GET", cache: "no-store" },
        { ...config, signal: options?.signal },
      );
    },
    searchMusicVideos(req, options) {
      return requestJson<MusicSearchResponse>(
        "/api/v1/music/search",
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    curateMusicTrack(req, options) {
      return requestJson<MusicCurateResponse>(
        "/api/v1/music/curate",
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitMusicAttempt(excerptId, req, options) {
      const encodedId = encodeURIComponent(excerptId);
      return requestJson<MusicAttemptResponse>(
        `/api/v1/music/excerpts/${encodedId}/attempt`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
    submitMusicPractice(excerptId, req, options) {
      const encodedId = encodeURIComponent(excerptId);
      return requestJson<MusicPracticeResponse>(
        `/api/v1/music/excerpts/${encodedId}/practice`,
        {
          method: "POST",
          body: JSON.stringify(req),
        },
        { ...config, signal: options?.signal },
      );
    },
  };
}

export async function fetchHomeDashboard(
  options?: ApiRequestOptions,
): Promise<HomeDashboardResponse> {
  return createApiClient(options).fetchHomeDashboard({ signal: options?.signal });
}

export async function createSession(
  req: CreateSessionRequest,
  options?: ApiRequestOptions,
): Promise<SessionBootstrapResponse> {
  return createApiClient(options).createSession(req, { signal: options?.signal });
}

export async function fetchSession(
  sessionId: string,
  options?: ApiRequestOptions,
): Promise<SessionBootstrapResponse> {
  return createApiClient(options).fetchSession(sessionId, { signal: options?.signal });
}

export async function submitWarmupItem(
  sessionId: string,
  unitId: string,
  req: WarmupSubmitRequest,
  options?: ApiRequestOptions,
): Promise<WarmupEvaluationResponse> {
  return createApiClient(options).submitWarmupItem(sessionId, unitId, req, {
    signal: options?.signal,
  });
}

export async function submitProductionTextTurn(
  sessionId: string,
  req: ProductionTurnTextRequest,
  options?: ApiRequestOptions,
): Promise<ProductionTurnResponse> {
  return createApiClient(options).submitProductionTextTurn(sessionId, req, {
    signal: options?.signal,
  });
}

export async function submitProductionAudioTurn(
  sessionId: string,
  formData: FormData,
  options?: ApiRequestOptions,
): Promise<ProductionTurnResponse> {
  return createApiClient(options).submitProductionAudioTurn(sessionId, formData, {
    signal: options?.signal,
  });
}

export async function synthesizeTts(
  sessionId: string,
  req: TtsSynthesizeRequest,
  options?: ApiRequestOptions,
): Promise<Blob> {
  return createApiClient(options).synthesizeTts(sessionId, req, {
    signal: options?.signal,
  });
}

export async function confirmNoticingSpan(
  spanId: string,
  req: NoticingConfirmRequest,
  options?: ApiRequestOptions,
): Promise<NoticingConfirmResponse> {
  return createApiClient(options).confirmNoticingSpan(spanId, req, {
    signal: options?.signal,
  });
}

export async function activateSessionNoticing(
  sessionId: string,
  options?: ApiRequestOptions,
): Promise<NoticingActivateResponse> {
  return createApiClient(options).activateSessionNoticing(sessionId, {
    signal: options?.signal,
  });
}

export async function submitFeedbackAttempt(
  errorNodeId: string,
  req: SubmitFeedbackAttemptRequest,
  options?: ApiRequestOptions,
): Promise<FeedbackTurnResponse> {
  return createApiClient(options).submitFeedbackAttempt(errorNodeId, req, {
    signal: options?.signal,
  });
}

export async function completeSession(
  sessionId: string,
  req?: CompleteSessionRequest,
  options?: ApiRequestOptions,
): Promise<DailyDiagnosticSummaryResponse> {
  return createApiClient(options).completeSession(sessionId, req, {
    signal: options?.signal,
  });
}

export async function fetchSessionSummary(
  sessionId: string,
  options?: ApiRequestOptions,
): Promise<DailyDiagnosticSummaryResponse> {
  return createApiClient(options).fetchSessionSummary(sessionId, {
    signal: options?.signal,
  });
}

export async function login(
  req: LoginRequest,
  options?: ApiRequestOptions,
): Promise<AuthTokenResponse> {
  return createApiClient(options).login(req, { signal: options?.signal });
}

export async function logout(
  options?: ApiRequestOptions,
): Promise<LogoutResponse> {
  return createApiClient(options).logout({ signal: options?.signal });
}

export async function fetchMe(
  options?: ApiRequestOptions,
): Promise<UserSessionDTO> {
  return createApiClient(options).fetchMe({ signal: options?.signal });
}

export async function updatePreferences(
  req: UpdatePreferencesRequest,
  options?: ApiRequestOptions,
): Promise<UserSessionDTO> {
  return createApiClient(options).updatePreferences(req, {
    signal: options?.signal,
  });
}

export async function submitCefrOnboarding(
  req: CefrAssessmentRequest,
  options?: ApiRequestOptions,
): Promise<CefrOnboardingResponse> {
  return createApiClient(options).submitCefrOnboarding(req, {
    signal: options?.signal,
  });
}

export async function fetchLatestCefrAssessment(
  options?: ApiRequestOptions,
): Promise<CefrOnboardingResponse> {
  return createApiClient(options).fetchLatestCefrAssessment({
    signal: options?.signal,
  });
}

export async function skipCefrOnboarding(
  req?: SkipCefrOnboardingRequest,
  options?: ApiRequestOptions,
): Promise<UserSessionDTO> {
  const client = createApiClient(options);
  if (!client.skipCefrOnboarding) {
    throw new Error("skipCefrOnboarding is not implemented on API client.");
  }
  return client.skipCefrOnboarding(req, {
    signal: options?.signal,
  });
}

export async function fetchTelemetryOverview(
  windowDays = 30,
  options?: ApiRequestOptions,
): Promise<TelemetryOverviewResponse> {
  return createApiClient(options).fetchTelemetryOverview(windowDays, {
    signal: options?.signal,
  });
}

export async function fetchMusicCatalog(
  options?: ApiRequestOptions,
): Promise<MusicCatalogResponse> {
  const client = createApiClient(options);
  if (!client.fetchMusicCatalog) {
    throw new Error("fetchMusicCatalog is not implemented.");
  }
  return client.fetchMusicCatalog({ signal: options?.signal });
}

export async function searchMusicVideos(
  req: MusicSearchRequest,
  options?: ApiRequestOptions,
): Promise<MusicSearchResponse> {
  const client = createApiClient(options);
  if (!client.searchMusicVideos) {
    throw new Error("searchMusicVideos is not implemented.");
  }
  return client.searchMusicVideos(req, { signal: options?.signal });
}

export async function curateMusicTrack(
  req: MusicCurateRequest,
  options?: ApiRequestOptions,
): Promise<MusicCurateResponse> {
  const client = createApiClient(options);
  if (!client.curateMusicTrack) {
    throw new Error("curateMusicTrack is not implemented.");
  }
  return client.curateMusicTrack(req, { signal: options?.signal });
}

export async function submitMusicAttempt(
  excerptId: string,
  req: MusicAttemptRequest,
  options?: ApiRequestOptions,
): Promise<MusicAttemptResponse> {
  const client = createApiClient(options);
  if (!client.submitMusicAttempt) {
    throw new Error("submitMusicAttempt is not implemented.");
  }
  return client.submitMusicAttempt(excerptId, req, { signal: options?.signal });
}

export async function submitMusicPractice(
  excerptId: string,
  req: MusicPracticeRequest,
  options?: ApiRequestOptions,
): Promise<MusicPracticeResponse> {
  const client = createApiClient(options);
  if (!client.submitMusicPractice) {
    throw new Error("submitMusicPractice is not implemented.");
  }
  return client.submitMusicPractice(excerptId, req, { signal: options?.signal });
}
