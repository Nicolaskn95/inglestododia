"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertCircle,
  ArrowRight,
  Brain,
  Briefcase,
  Check,
  Code2,
  Compass,
  LogOut,
  Mic,
  Music,
  PenLine,
  RefreshCw,
  Sparkles,
  Users,
  WifiOff,
} from "lucide-react";
import { useOptionalAuth } from "@/features/auth/AuthContext";
import { LearnerProfilePanel } from "@/features/learner-profile";
import {
  MoodEnergyCheckIn,
  TabProfileToggle,
} from "@/features/tab-support";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import {
  type CognitiveProfile,
  type CreateSessionRequest,
  type CuratedTopicSuggestion,
  type DurationMinutes,
  type EnergyMoodState,
  type HomeDashboardResponse,
  type Modality,
  type SessionMode,
  type SessionTrack,
} from "@/shared/api/contracts";
import { getNextCefrTarget } from "@/shared/lib/cefr-labels";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  SegmentedSessionBar,
  StreakFlameBadge,
  TactileButton,
  XpCounterPill,
} from "@/shared/ui";
import { saveSessionBootstrapCache } from "./session-storage";
import {
  MAX_FREE_TOPIC_LENGTH,
  MIN_FREE_TOPIC_LENGTH,
  calculateTimeAllocation,
  estimateSessionXp,
  formatModalityLabel,
  formatSessionTrackLabel,
  getDefaultTrackForMode,
  validateSessionSetup,
} from "./setup-rules";

export interface QuickSetupViewProps {
  readonly apiClient?: ApiClientPort;
  readonly initialDashboard?: HomeDashboardResponse | null;
}

interface DurationCardMeta {
  readonly minutes: DurationMinutes;
  readonly paceLabel: string;
  readonly recommended?: boolean;
}

const DURATION_CARDS: readonly DurationCardMeta[] = [
  { minutes: 10, paceLabel: "Sprint rápido" },
  { minutes: 15, paceLabel: "Ritmo diário", recommended: true },
  { minutes: 20, paceLabel: "Imersão ativa" },
  { minutes: 30, paceLabel: "Foco profundo" },
] as const;

const TAB_DURATION_CARDS: readonly DurationCardMeta[] = [
  { minutes: 5, paceLabel: "Entrada suave" },
  ...DURATION_CARDS,
] as const;

const CURATED_CATEGORY_LABELS: Readonly<Record<CuratedTopicSuggestion["category"], string>> = {
  everyday_life: "Cotidiano",
  current_affairs: "Atualidades",
  technology: "Tecnologia",
  opinion_debates: "Debates",
  real_world_scenarios: "Cenários reais",
};

export function QuickSetupView({
  apiClient,
  initialDashboard = null,
}: QuickSetupViewProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const auth = useOptionalAuth();
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);
  const [isLoggingOut, setIsLoggingOut] = useState<boolean>(false);

  const [dashboard, setDashboard] = useState<HomeDashboardResponse | null>(
    initialDashboard,
  );
  const [dashboardState, setDashboardState] = useState<
    "loading" | "ready" | "offline" | "error"
  >(initialDashboard ? "ready" : "loading");
  const [dashboardError, setDashboardError] = useState<string | null>(null);

  const [durationMinutes, setDurationMinutes] = useState<DurationMinutes>(
    initialDashboard?.recommended_duration_minutes ?? 15,
  );
  const [sessionMode, setSessionMode] = useState<SessionMode>(
    initialDashboard?.recommended_mode ?? "interview_prep",
  );
  const [sessionTrack, setSessionTrack] = useState<SessionTrack>(
    initialDashboard?.recommended_track ??
      getDefaultTrackForMode(initialDashboard?.recommended_mode ?? "interview_prep"),
  );
  const [modality, setModality] = useState<Modality>(
    initialDashboard?.recommended_modality ?? "speaking",
  );
  const [customTopic, setCustomTopic] = useState<string>("");
  const [selectedCuratedTopicId, setSelectedCuratedTopicId] = useState<string | null>(
    initialDashboard?.curated_topics[0]?.topic_id ?? null,
  );
  const [profileOverride, setProfileOverride] = useState<CognitiveProfile | null>(null);
  const [isUpdatingProfile, setIsUpdatingProfile] = useState<boolean>(false);
  const [profileToggleError, setProfileToggleError] = useState<string | null>(null);
  const [energyMoodState, setEnergyMoodState] = useState<EnergyMoodState>(
    initialDashboard?.tab_adaptations?.energy_mood_state ?? "stable",
  );

  const cognitiveProfile: CognitiveProfile =
    profileOverride ??
    dashboard?.cognitive_profile ??
    auth?.user?.cognitive_profile ??
    "standard";
  const isTabSupport = cognitiveProfile === "tab_support";

  // v2 (model p22): learner-defined Pressure Rehearsal (HR/tech tracks are only presets).
  const [rehearsalEnabled, setRehearsalEnabled] = useState<boolean>(false);
  const [rehearsalContext, setRehearsalContext] = useState<string>("");
  const [rehearsalRole, setRehearsalRole] = useState<string>("");
  // v2 (model p12): explicit choice to keep intensity on an agitated day (with warning).
  const [explicitIntensityChoice, setExplicitIntensityChoice] = useState<boolean>(false);
  // v2 (model p12): explicit choice for more new content than today's default.
  const [explicitMoreNewUnits, setExplicitMoreNewUnits] = useState<boolean>(false);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<{
    readonly kind: "validation" | "network" | "server";
    readonly message: string;
  } | null>(null);

  const loadDashboard = useCallback(
    async (signal?: AbortSignal) => {
      setDashboardState("loading");
      setDashboardError(null);
      try {
        const data = await client.fetchHomeDashboard({ signal });
        setDashboard(data);
        setDashboardState("ready");
        setDurationMinutes(data.recommended_duration_minutes);
        setModality(data.recommended_modality);
        setSessionMode(data.recommended_mode);
        setSessionTrack(data.recommended_track);
        if (data.tab_adaptations?.energy_mood_state) {
          setEnergyMoodState(data.tab_adaptations.energy_mood_state);
        }
        if (data.curated_topics.length > 0) {
          setSelectedCuratedTopicId((prev) => prev ?? data.curated_topics[0]?.topic_id ?? null);
        }
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (error instanceof ApiClientError && error.kind === "forbidden") {
          routerRef.current.replace("/onboarding");
          return;
        }
        if (error instanceof ApiClientError && error.kind === "network") {
          setDashboardState("offline");
          setDashboardError(error.message);
          return;
        }
        const message =
          error instanceof Error
            ? error.message
            : "Não foi possível carregar o painel inicial.";
        setDashboardState("error");
        setDashboardError(message);
      }
    },
    [client],
  );

  useEffect(() => {
    if (initialDashboard) {
      return;
    }
    const controller = new AbortController();
    void loadDashboard(controller.signal);
    return () => controller.abort();
  }, [initialDashboard, loadDashboard]);

  const timeAllocation = useMemo(
    () => calculateTimeAllocation(durationMinutes),
    [durationMinutes],
  );

  const estimatedXp = useMemo(
    () => estimateSessionXp(durationMinutes),
    [durationMinutes],
  );

  const isRehearsal = sessionMode === "interview_prep" && rehearsalEnabled;

  const currentPayload = useMemo<CreateSessionRequest>(() => {
    const trimmedTopic = customTopic.trim();
    return {
      duration_minutes: durationMinutes,
      session_mode: sessionMode,
      session_track: sessionTrack,
      modality,
      custom_topic: sessionTrack === "free_topic" ? trimmedTopic : null,
      selected_curated_topic_id:
        sessionTrack === "curated_topics" ? selectedCuratedTopicId : null,
      ...(isTabSupport ? { energy_mood_state: energyMoodState } : {}),
      ...(isRehearsal
        ? {
            session_type: "pressure_rehearsal" as const,
            rehearsal_spec: {
              context: rehearsalContext.trim(),
              role: rehearsalRole.trim(),
              interview_type: sessionTrack === "tech_interview" ? "technical" : "hr",
            },
          }
        : { session_type: "free" as const }),
      ...(isTabSupport && explicitIntensityChoice ? { explicit_intensity_choice: true } : {}),
      ...(explicitMoreNewUnits ? { explicit_more_new_units: true } : {}),
    };
  }, [
    explicitMoreNewUnits,
    customTopic,
    durationMinutes,
    energyMoodState,
    explicitIntensityChoice,
    isRehearsal,
    rehearsalContext,
    rehearsalRole,
    isTabSupport,
    modality,
    selectedCuratedTopicId,
    sessionMode,
    sessionTrack,
  ]);

  const liveValidation = useMemo(
    () =>
      validateSessionSetup(currentPayload, {
        allowMicroDuration: isTabSupport,
      }),
    [currentPayload, isTabSupport],
  );

  const handleToggleCognitiveProfile = useCallback(
    async (nextProfile: CognitiveProfile) => {
      if (isUpdatingProfile) {
        return;
      }
      setIsUpdatingProfile(true);
      setProfileToggleError(null);
      try {
        if (auth && typeof auth.updatePreferences === "function") {
          await auth.updatePreferences(nextProfile);
        } else {
          await client.updatePreferences({ cognitive_profile: nextProfile });
        }
        setProfileOverride(nextProfile);
        if (nextProfile === "standard" && durationMinutes === 5) {
          setDurationMinutes(15);
        }
        if (!initialDashboard) {
          try {
            const refreshed = await client.fetchHomeDashboard();
            if (refreshed) {
              setDashboard(refreshed);
              setDashboardState("ready");
            }
          } catch {
            // Keep toggled profile state even if background dashboard refresh fails
          }
        }
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível atualizar a preferência TAB.";
        setProfileToggleError(message);
      } finally {
        setIsUpdatingProfile(false);
      }
    },
    [auth, client, durationMinutes, initialDashboard, isUpdatingProfile],
  );

  const handleSelectMode = useCallback((nextMode: SessionMode) => {
    setSessionMode(nextMode);
    setSessionTrack(getDefaultTrackForMode(nextMode));
    setSubmitError(null);
  }, []);

  const handleSelectTrack = useCallback((nextTrack: SessionTrack) => {
    setSessionTrack(nextTrack);
    setSubmitError(null);
  }, []);

  const handleStartSession = useCallback(
    async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      setSubmitError(null);

      const validation = validateSessionSetup(currentPayload, {
        allowMicroDuration: isTabSupport,
      });
      if (!validation.valid) {
        setSubmitError({
          kind: "validation",
          message: validation.error ?? "Verifique os campos da sessão antes de iniciar.",
        });
        return;
      }

      setIsSubmitting(true);
      try {
        const created = await client.createSession(currentPayload);
        saveSessionBootstrapCache(created);
        router.push(`/session/${encodeURIComponent(created.session_id)}`);
      } catch (error: unknown) {
        if (error instanceof ApiClientError) {
          if (error.kind === "forbidden") {
            router.replace("/onboarding");
            return;
          }
          setSubmitError({
            kind:
              error.kind === "validation"
                ? "validation"
                : error.kind === "network"
                  ? "network"
                  : "server",
            message: error.message,
          });
        } else {
          setSubmitError({
            kind: "server",
            message:
              error instanceof Error
                ? error.message
                : "Erro inesperado ao iniciar a sessão.",
          });
        }
      } finally {
        setIsSubmitting(false);
      }
    },
    [client, currentPayload, isTabSupport, router],
  );

  const handleLogout = useCallback(async () => {
    if (!auth || isLoggingOut) {
      return;
    }
    setIsLoggingOut(true);
    try {
      await auth.logout();
      router.replace("/login");
    } finally {
      setIsLoggingOut(false);
    }
  }, [auth, isLoggingOut, router]);

  const activeCefrBand = dashboard?.cefr_band ?? auth?.user?.cefr_band ?? "B2";
  const streakDays = dashboard?.gamification.current_streak_days ?? 0;
  // v2 (model p6): after the absence margin, highlight total practiced days (never decreases).
  const totalPracticeDays = dashboard?.gamification.total_practice_days ?? 0;
  const highlightTotalDays = dashboard?.gamification.highlight_total_days ?? false;
  const totalXp = dashboard?.gamification.total_xp ?? 0;
  const dailyXp = dashboard?.gamification.daily_xp_today;
  const dailyXpGoal = dashboard?.gamification.daily_goal_xp;
  const completedToday = dashboard?.gamification.completed_today ?? false;
  const curatedTopics = dashboard?.curated_topics ?? [];
  const trimmedFreeTopicLength = customTopic.trim().length;

  return (
    <div className="min-h-screen bg-surface-canvas pb-14">
      <header className="border-b-2 border-slate-200/80 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white shadow-sm">
              <Brain className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="font-display text-lg font-extrabold tracking-tight text-ink-primary sm:text-xl">
                  English Cognitive System
                </h1>
                <Badge
                  variant="cobalt"
                  data-testid="header-cefr-badge"
                  className="hidden sm:inline-flex"
                >
                  {activeCefrBand} &rarr; {getNextCefrTarget(activeCefrBand)}
                </Badge>
              </div>
              <p className="text-xs font-semibold text-ink-muted">
                Treino ativo diário · Memória procedimental com FSRS + RAG i+1
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <TabProfileToggle
              currentProfile={cognitiveProfile}
              onChangeProfile={handleToggleCognitiveProfile}
              isUpdating={isUpdatingProfile}
              error={profileToggleError}
            />
            <Link
              href="/music"
              data-testid="music-nav-link"
              className="inline-flex items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-2 text-xs font-extrabold text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
            >
              <Music className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
              <span>Música</span>
            </Link>
            <Link
              href="/telemetry"
              data-testid="telemetry-nav-link"
              className="inline-flex items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-2 text-xs font-extrabold text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
            >
              <Activity className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
              <span>Telemetria</span>
            </Link>
            {highlightTotalDays ? (
              <Badge variant="emerald" data-testid="total-practice-days">
                {totalPracticeDays} {totalPracticeDays === 1 ? "dia praticado" : "dias praticados"}
              </Badge>
            ) : (
              <StreakFlameBadge
                streakDays={streakDays}
                completedToday={completedToday}
              />
            )}
            <XpCounterPill
              totalXp={totalXp}
              dailyXp={dailyXp}
              dailyGoal={dailyXpGoal}
            />
            {auth?.status === "authenticated" && auth.user && (
              <div className="flex items-center gap-2">
                <span
                  data-testid="auth-user-display-name"
                  className="hidden text-xs font-bold text-ink-secondary md:inline"
                >
                  {auth.user.display_name || auth.user.username}
                </span>
                <TactileButton
                  type="button"
                  variant="outline"
                  size="sm"
                  data-testid="logout-button"
                  isLoading={isLoggingOut}
                  onClick={() => void handleLogout()}
                  leftIcon={<LogOut className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  Sair
                </TactileButton>
              </div>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-6 px-4 pt-6 sm:px-6 sm:pt-8">
        {/* Readiness Hero Strip */}
        <section
          aria-label="Prontidão cognitiva do dia"
          className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-slate-200 bg-white px-4 py-3.5 shadow-card sm:px-5"
        >
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-emerald-soft text-[#2B6B00]">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </span>

            {dashboardState === "loading" && (
              <span
                data-testid="fsrs-readiness-pill"
                className="inline-flex items-center gap-2 text-sm font-semibold text-ink-muted"
              >
                Consultando curva FSRS e fila de revisões...
              </span>
            )}

            {dashboardState === "ready" && dashboard && (
              <div
                data-testid="fsrs-readiness-pill"
                className="flex flex-wrap items-center gap-2 text-sm font-bold text-ink-primary"
              >
                <span className="tabular-nums-strict">
                  {dashboard.fsrs_readiness.due_reviews_today}{" "}
                  {dashboard.fsrs_readiness.due_reviews_today === 1
                    ? "revisão pronta hoje"
                    : "revisões prontas hoje"}
                </span>
                <span aria-hidden="true" className="text-slate-300">
                  &middot;
                </span>
                <span className="text-[#2B6B00] tabular-nums-strict">
                  {dashboard.fsrs_readiness.procedural_memory_pct}% memória procedimental
                </span>
                {dashboard.fsrs_readiness.calibration_mode === "downshift" && (
                  <Badge variant="amber">Calibragem leve 90/10</Badge>
                )}
              </div>
            )}

            {(dashboardState === "offline" || dashboardState === "error") && (
              <div
                data-testid="fsrs-readiness-pill"
                className="flex flex-wrap items-center gap-2 text-sm font-bold text-[#9A5200]"
              >
                <WifiOff className="h-4 w-4 text-brand-amber" aria-hidden="true" />
                <span>
                  {dashboardState === "offline"
                    ? "Motor cognitivo offline — configure sua sessão e reconecte para iniciar"
                    : "Erro ao consultar a fila FSRS"}
                </span>
              </div>
            )}
          </div>

          {(dashboardState === "offline" || dashboardState === "error") && (
            <TactileButton
              variant="outline"
              size="sm"
              onClick={() => void loadDashboard()}
              leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              Reconectar
            </TactileButton>
          )}
        </section>

        {dashboardError && (
          <div
            role="status"
            data-testid="dashboard-offline-notice"
            className="flex items-start gap-3 rounded-2xl border-2 border-brand-amber/45 bg-brand-amber-soft px-4 py-3 text-xs font-semibold text-[#9A5200]"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-brand-amber" aria-hidden="true" />
            <p>{dashboardError}</p>
          </div>
        )}

        {isTabSupport && dashboard?.gamification.streak_protected_by_grace && (
          <div
            role="status"
            data-testid="tab-streak-grace-banner"
            className="flex items-start gap-3 rounded-2xl border-2 border-brand-emerald/45 bg-brand-emerald-soft/75 px-4 py-3 text-xs font-bold text-[#2B6B00]"
          >
            <Sparkles className="mt-0.5 h-4 w-4 shrink-0 text-brand-emerald" aria-hidden="true" />
            <p>
              Sequência protegida com gentileza — seus dias de descanso ou menor energia não apagam seu progresso acumulado.
            </p>
          </div>
        )}

        {isTabSupport && dashboard?.tab_adaptations?.pacing_guard_active && (
          <div
            role="status"
            data-testid="tab-pacing-guard-banner"
            className="flex items-start gap-3 rounded-2xl border-2 border-brand-cobalt/40 bg-brand-cobalt-soft/75 px-4 py-3 text-xs font-bold text-[#0369A1]"
          >
            <Brain className="mt-0.5 h-4 w-4 shrink-0 text-brand-cobalt" aria-hidden="true" />
            <p>
              Consolidação calma ativa — hoje priorizamos revisar o que você já conhece sem sobrecarga (máximo de{" "}
              {dashboard.tab_adaptations.max_new_units_today} unidade(s) nova(s)).
            </p>
          </div>
        )}

        <div className="mb-6">
          <LearnerProfilePanel client={client} isTabSupport={isTabSupport} />
        </div>

        <form onSubmit={handleStartSession} noValidate className="space-y-6">
          {isTabSupport && (
            <MoodEnergyCheckIn
              value={energyMoodState}
              onChange={setEnergyMoodState}
              guidanceMessagePt={dashboard?.tab_adaptations?.guidance_message_pt ?? null}
              disabled={isSubmitting}
            />
          )}

          {isTabSupport && energyMoodState === "accelerated" && (
            <label
              data-testid="explicit-intensity-choice"
              className="flex items-start gap-2.5 rounded-2xl border-2 border-brand-amber/40 bg-brand-amber-soft/60 px-4 py-3 text-xs font-semibold text-ink-primary"
            >
              <input
                type="checkbox"
                className="mt-0.5"
                checked={explicitIntensityChoice}
                disabled={isSubmitting}
                onChange={(evt) => setExplicitIntensityChoice(evt.target.checked)}
              />
              <span>
                Hoje o padrão é um ritmo mais calmo, só consolidando. Se preferir, posso seguir
                com mais intensidade — em dias agitados um ritmo calmo costuma ajudar, mas a
                escolha é sua.
              </span>
            </label>
          )}

          {/* PASSO 1 — TEMPO DISPONÍVEL */}
          <Card>
            <CardContent className="space-y-5 p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-brand-cobalt text-xs font-extrabold text-white">
                    1
                  </span>
                  <h2 className="font-display text-lg font-extrabold text-ink-primary">
                    Quanto tempo, mais ou menos?
                  </h2>
                </div>
                <Badge variant="neutral">
                  Só uma estimativa · sem cronômetro · pode parar quando quiser
                </Badge>
              </div>

              <div
                role="group"
                aria-label="Selecione a duração da sessão"
                className={cn(
                  "grid grid-cols-2 gap-3",
                  "sm:grid-cols-5",
                )}
              >
                {TAB_DURATION_CARDS.map((card) => {
                  const isSelected = durationMinutes === card.minutes;
                  const cardAlloc = calculateTimeAllocation(card.minutes);

                  return (
                    <button
                      key={card.minutes}
                      type="button"
                      data-testid={`duration-option-${card.minutes}`}
                      aria-pressed={isSelected}
                      onClick={() => {
                        setDurationMinutes(card.minutes);
                        setSubmitError(null);
                      }}
                      className={cn(
                        "group relative flex flex-col items-start rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                        "active:translate-y-[2px] active:border-b-2",
                        isSelected
                          ? "border-brand-cobalt bg-brand-cobalt-soft shadow-card-cobalt"
                          : "border-slate-200 border-b-slate-300 bg-white hover:border-slate-300 hover:bg-slate-50/70",
                      )}
                    >
                      <div className="flex w-full items-center justify-between">
                        <span
                          className={cn(
                            "font-display text-2xl font-extrabold tabular-nums-strict",
                            isSelected ? "text-[#0369A1]" : "text-ink-primary",
                          )}
                        >
                          {card.minutes} min
                        </span>
                        {isSelected && (
                          <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-brand-cobalt text-white">
                            <Check className="h-3.5 w-3.5 stroke-[3]" aria-hidden="true" />
                          </span>
                        )}
                      </div>

                      <span className="mt-1 text-xs font-bold text-ink-secondary">
                        {card.paceLabel}
                      </span>
                      <span className="mt-2 text-[11px] font-semibold text-ink-muted tabular-nums-strict">
                        {cardAlloc.warmup_item_cap} desafios FSRS
                      </span>

                      {card.recommended && (
                        <span className="mt-2 inline-flex rounded-full bg-brand-emerald-soft px-2 py-0.5 text-[10px] font-extrabold uppercase tracking-wide text-[#2B6B00]">
                          Ideal
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>

              <div className="rounded-2xl border border-slate-200/80 bg-surface-canvas p-4">
                <SegmentedSessionBar
                  allocation={timeAllocation}
                  mode="preview"
                  calmProgressMode={Boolean(
                    isTabSupport && dashboard?.tab_adaptations?.hide_countdown_timer,
                  )}
                />
              </div>
            </CardContent>
          </Card>

          {/* PASSO 2 — MODO DE TREINO & SUB-TRILHA */}
          <Card>
            <CardContent className="space-y-5 p-5 sm:p-6">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-brand-cobalt text-xs font-extrabold text-white">
                    2
                  </span>
                  <h2 className="font-display text-lg font-extrabold text-ink-primary">
                    Escolha o modo de treino
                  </h2>
                </div>
                <span className="text-xs font-semibold text-ink-muted">
                  Memória RAG + FSRS unificada entre os modos
                </span>
              </div>

              <div
                role="group"
                aria-label="Modo de treino"
                className="grid gap-3 sm:grid-cols-3"
              >
                <button
                  type="button"
                  data-testid="mode-interview_prep"
                  aria-pressed={sessionMode === "interview_prep"}
                  onClick={() => handleSelectMode("interview_prep")}
                  className={cn(
                    "flex items-start gap-3.5 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                    "active:translate-y-[2px] active:border-b-2",
                    sessionMode === "interview_prep"
                      ? "border-brand-cobalt bg-brand-cobalt-soft shadow-card-cobalt"
                      : "border-slate-200 border-b-slate-300 bg-white hover:bg-slate-50/70",
                  )}
                >
                  <span
                    className={cn(
                      "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
                      sessionMode === "interview_prep"
                        ? "bg-brand-cobalt text-white"
                        : "bg-slate-100 text-ink-secondary",
                    )}
                  >
                    <Briefcase className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div className="space-y-1">
                    <div className="font-display text-base font-extrabold text-ink-primary">
                      Preparo para Entrevista
                    </div>
                    <p className="text-xs leading-relaxed text-ink-secondary">
                      Simulação autêntica de RH (STAR &amp; Screening) ou Técnica (Arquitetura &amp; Trade-offs).
                    </p>
                  </div>
                </button>

                <button
                  type="button"
                  data-testid="mode-daily_learning"
                  aria-pressed={sessionMode === "daily_learning"}
                  onClick={() => handleSelectMode("daily_learning")}
                  className={cn(
                    "flex items-start gap-3.5 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                    "active:translate-y-[2px] active:border-b-2",
                    sessionMode === "daily_learning"
                      ? "border-brand-cobalt bg-brand-cobalt-soft shadow-card-cobalt"
                      : "border-slate-200 border-b-slate-300 bg-white hover:bg-slate-50/70",
                  )}
                >
                  <span
                    className={cn(
                      "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
                      sessionMode === "daily_learning"
                        ? "bg-brand-cobalt text-white"
                        : "bg-slate-100 text-ink-secondary",
                    )}
                  >
                    <Compass className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div className="space-y-1">
                    <div className="font-display text-base font-extrabold text-ink-primary">
                      Treino Diário Variado
                    </div>
                    <p className="text-xs leading-relaxed text-ink-secondary">
                      Temas curados calibrados em i+1 ou assunto livre do seu interesse hoje.
                    </p>
                  </div>
                </button>

                <button
                  type="button"
                  data-testid="mode-music_immersion"
                  onClick={() => router.push("/music")}
                  className={cn(
                    "flex items-start gap-3.5 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                    "active:translate-y-[2px] active:border-b-2",
                    "border-brand-emerald/45 border-b-brand-emerald/70 bg-brand-emerald-soft/35 hover:bg-brand-emerald-soft/65",
                  )}
                >
                  <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-emerald text-white">
                    <Music className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-display text-base font-extrabold text-ink-primary">
                        Treino com Música
                      </span>
                      <Badge variant="emerald">YouTube + FSRS</Badge>
                    </div>
                    <p className="text-xs leading-relaxed text-ink-secondary">
                      Detetive de Contexto em trechos curtos com fala cantada e foco na forma.
                    </p>
                  </div>
                </button>
              </div>

              {/* Sub-trilhas específicas do modo ativo */}
              <div className="space-y-3 rounded-2xl border border-slate-200/80 bg-surface-canvas p-4">
                <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
                  {sessionMode === "interview_prep"
                    ? "Trilha de Entrevista"
                    : "Formato do Treino Diário"}
                </p>

                {sessionMode === "interview_prep" ? (
                  <div
                    role="group"
                    aria-label="Sub-trilhas de entrevista"
                    className="grid gap-3 sm:grid-cols-2"
                  >
                    <button
                      type="button"
                      data-testid="track-hr_interview"
                      aria-pressed={sessionTrack === "hr_interview"}
                      onClick={() => handleSelectTrack("hr_interview")}
                      className={cn(
                        "flex items-start gap-3 rounded-xl border-2 p-3.5 text-left transition-colors",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                        sessionTrack === "hr_interview"
                          ? "border-brand-emerald bg-brand-emerald-soft/75"
                          : "border-slate-200 bg-white hover:border-slate-300",
                      )}
                    >
                      <Users
                        className={cn(
                          "mt-0.5 h-5 w-5 shrink-0",
                          sessionTrack === "hr_interview"
                            ? "text-[#2B6B00]"
                            : "text-ink-muted",
                        )}
                        aria-hidden="true"
                      />
                      <div>
                        <div className="font-display text-sm font-extrabold text-ink-primary">
                          Entrevista RH (STAR &amp; Screening)
                        </div>
                        <p className="mt-0.5 text-xs text-ink-secondary">
                          Elevator pitch, conflitos, ownership e alinhamento cultural.
                        </p>
                      </div>
                    </button>

                    <button
                      type="button"
                      data-testid="track-tech_interview"
                      aria-pressed={sessionTrack === "tech_interview"}
                      onClick={() => handleSelectTrack("tech_interview")}
                      className={cn(
                        "flex items-start gap-3 rounded-xl border-2 p-3.5 text-left transition-colors",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                        sessionTrack === "tech_interview"
                          ? "border-brand-emerald bg-brand-emerald-soft/75"
                          : "border-slate-200 bg-white hover:border-slate-300",
                      )}
                    >
                      <Code2
                        className={cn(
                          "mt-0.5 h-5 w-5 shrink-0",
                          sessionTrack === "tech_interview"
                            ? "text-[#2B6B00]"
                            : "text-ink-muted",
                        )}
                        aria-hidden="true"
                      />
                      <div>
                        <div className="font-display text-sm font-extrabold text-ink-primary">
                          Entrevista Técnica (Arquitetura &amp; Trade-offs)
                        </div>
                        <p className="mt-0.5 text-xs text-ink-secondary">
                          Thinking aloud, system design, escalabilidade e defesa de decisões.
                        </p>
                      </div>
                    </button>
                  </div>
                ) : (
                  <div className="space-y-4">
                    <div
                      role="group"
                      aria-label="Sub-trilhas de treino diário"
                      className="grid gap-3 sm:grid-cols-2"
                    >
                      <button
                        type="button"
                        data-testid="track-curated_topics"
                        aria-pressed={sessionTrack === "curated_topics"}
                        onClick={() => handleSelectTrack("curated_topics")}
                        className={cn(
                          "flex items-start gap-3 rounded-xl border-2 p-3.5 text-left transition-colors",
                          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                          sessionTrack === "curated_topics"
                            ? "border-brand-emerald bg-brand-emerald-soft/75"
                            : "border-slate-200 bg-white hover:border-slate-300",
                        )}
                      >
                        <Sparkles
                          className={cn(
                            "mt-0.5 h-5 w-5 shrink-0",
                            sessionTrack === "curated_topics"
                              ? "text-[#2B6B00]"
                              : "text-ink-muted",
                          )}
                          aria-hidden="true"
                        />
                        <div>
                          <div className="font-display text-sm font-extrabold text-ink-primary">
                            Temas Curados (i+1)
                          </div>
                          <p className="mt-0.5 text-xs text-ink-secondary">
                            Rotação anti-repetição combinando seu vocabulário + lacunas FSRS.
                          </p>
                        </div>
                      </button>

                      <button
                        type="button"
                        data-testid="track-free_topic"
                        aria-pressed={sessionTrack === "free_topic"}
                        onClick={() => handleSelectTrack("free_topic")}
                        className={cn(
                          "flex items-start gap-3 rounded-xl border-2 p-3.5 text-left transition-colors",
                          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                          sessionTrack === "free_topic"
                            ? "border-brand-emerald bg-brand-emerald-soft/75"
                            : "border-slate-200 bg-white hover:border-slate-300",
                        )}
                      >
                        <PenLine
                          className={cn(
                            "mt-0.5 h-5 w-5 shrink-0",
                            sessionTrack === "free_topic"
                              ? "text-[#2B6B00]"
                              : "text-ink-muted",
                          )}
                          aria-hidden="true"
                        />
                        <div>
                          <div className="font-display text-sm font-extrabold text-ink-primary">
                            Assunto Livre
                          </div>
                          <p className="mt-0.5 text-xs text-ink-secondary">
                            Digite qualquer tema que você queira praticar em inglês hoje.
                          </p>
                        </div>
                      </button>
                    </div>

                    {sessionTrack === "curated_topics" && (
                      <div className="space-y-2.5">
                        <p className="text-xs font-bold text-ink-secondary">
                          Sugestões calibradas para seu nível (i+1):
                        </p>
                        {curatedTopics.length > 0 ? (
                          <div className="grid gap-2.5 sm:grid-cols-2">
                            {curatedTopics.map((topic) => {
                              const isPicked = selectedCuratedTopicId === topic.topic_id;
                              return (
                                <button
                                  key={topic.topic_id}
                                  type="button"
                                  data-testid={`curated-topic-${topic.topic_id}`}
                                  aria-pressed={isPicked}
                                  onClick={() => setSelectedCuratedTopicId(topic.topic_id)}
                                  className={cn(
                                    "rounded-xl border-2 p-3 text-left transition-colors",
                                    isPicked
                                      ? "border-brand-cobalt bg-white ring-2 ring-brand-cobalt/20"
                                      : "border-slate-200 bg-white hover:border-slate-300",
                                  )}
                                >
                                  <div className="flex items-center justify-between gap-2">
                                    <Badge variant="neutral">
                                      {CURATED_CATEGORY_LABELS[topic.category]}
                                    </Badge>
                                    <span className="text-[11px] font-bold text-[#2B6B00]">
                                      {topic.matched_due_targets} alvos FSRS
                                    </span>
                                  </div>
                                  <p className="mt-1.5 font-display text-sm font-extrabold text-ink-primary">
                                    {topic.title}
                                  </p>
                                  <p className="mt-0.5 text-xs leading-snug text-ink-secondary">
                                    {topic.summary}
                                  </p>
                                </button>
                              );
                            })}
                          </div>
                        ) : (
                          <p className="rounded-xl border border-dashed border-slate-300 bg-white px-3.5 py-3 text-xs font-medium text-ink-muted">
                            {dashboardState === "loading"
                              ? "Carregando sugestões curadas da API..."
                              : "As sugestões curadas i+1 aparecerão assim que o motor cognitivo responder. Você também pode iniciar para rotação automática."}
                          </p>
                        )}
                      </div>
                    )}

                    {sessionTrack === "free_topic" && (
                      <div className="space-y-1.5">
                        <label
                          htmlFor="free-topic-input"
                          className="block text-xs font-extrabold text-ink-primary"
                        >
                          Sobre o que você quer praticar hoje?
                        </label>
                        <input
                          id="free-topic-input"
                          data-testid="free-topic-input"
                          type="text"
                          value={customTopic}
                          maxLength={MAX_FREE_TOPIC_LENGTH}
                          onChange={(event) => {
                            setCustomTopic(event.target.value);
                            setSubmitError(null);
                          }}
                          placeholder="Ex.: Trade-offs between microservices and modular monoliths"
                          className={cn(
                            "w-full rounded-xl border-2 bg-white px-3.5 py-2.5 text-sm font-medium text-ink-primary placeholder:text-slate-400",
                            "focus:outline-none focus:ring-4",
                            trimmedFreeTopicLength > 0 &&
                              trimmedFreeTopicLength < MIN_FREE_TOPIC_LENGTH
                              ? "border-brand-coral focus:border-brand-coral focus:ring-brand-coral/15"
                              : "border-slate-200 focus:border-brand-cobalt focus:ring-brand-cobalt/15",
                          )}
                        />
                        <div className="flex items-center justify-between text-[11px] font-semibold">
                          <span
                            className={cn(
                              trimmedFreeTopicLength > 0 &&
                                trimmedFreeTopicLength < MIN_FREE_TOPIC_LENGTH
                                ? "text-brand-coral"
                                : "text-ink-muted",
                            )}
                          >
                            Mínimo de {MIN_FREE_TOPIC_LENGTH} caracteres para calibrar o cenário i+1.
                          </span>
                          <span className="text-ink-muted tabular-nums-strict">
                            {trimmedFreeTopicLength}/{MAX_FREE_TOPIC_LENGTH}
                          </span>
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>

          {/* PASSO 3 — MODALIDADE */}
          <Card>
            <CardContent className="space-y-4 p-5 sm:p-6">
              <div className="flex items-center gap-2.5">
                <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-brand-cobalt text-xs font-extrabold text-white">
                  3
                </span>
                <h2 className="font-display text-lg font-extrabold text-ink-primary">
                  Qual modalidade você vai treinar agora?
                </h2>
              </div>

              <div
                role="group"
                aria-label="Modalidade da sessão"
                className="grid gap-3 sm:grid-cols-2"
              >
                <button
                  type="button"
                  data-testid="modality-speaking"
                  aria-pressed={modality === "speaking"}
                  onClick={() => {
                    setModality("speaking");
                    setSubmitError(null);
                  }}
                  className={cn(
                    "flex items-start gap-3.5 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                    "active:translate-y-[2px] active:border-b-2",
                    modality === "speaking"
                      ? "border-brand-cobalt bg-brand-cobalt-soft shadow-card-cobalt"
                      : "border-slate-200 border-b-slate-300 bg-white hover:bg-slate-50/70",
                  )}
                >
                  <span
                    className={cn(
                      "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
                      modality === "speaking"
                        ? "bg-brand-cobalt text-white"
                        : "bg-slate-100 text-ink-secondary",
                    )}
                  >
                    <Mic className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="font-display text-base font-extrabold text-ink-primary">
                      Fala (Speaking Studio)
                    </div>
                    <p className="mt-0.5 text-xs leading-relaxed text-ink-secondary">
                      Turnos de áudio de 30–90s com interlocutor TTS e métricas de fluidez e pausas.
                    </p>
                  </div>
                </button>

                <button
                  type="button"
                  data-testid="modality-writing"
                  aria-pressed={modality === "writing"}
                  onClick={() => {
                    setModality("writing");
                    setSubmitError(null);
                  }}
                  className={cn(
                    "flex items-start gap-3.5 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                    "active:translate-y-[2px] active:border-b-2",
                    modality === "writing"
                      ? "border-brand-cobalt bg-brand-cobalt-soft shadow-card-cobalt"
                      : "border-slate-200 border-b-slate-300 bg-white hover:bg-slate-50/70",
                  )}
                >
                  <span
                    className={cn(
                      "inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
                      modality === "writing"
                        ? "bg-brand-cobalt text-white"
                        : "bg-slate-100 text-ink-secondary",
                    )}
                  >
                    <PenLine className="h-5 w-5" aria-hidden="true" />
                  </span>
                  <div>
                    <div className="font-display text-base font-extrabold text-ink-primary">
                      Escrita (Writing Editor)
                    </div>
                    <p className="mt-0.5 text-xs leading-relaxed text-ink-secondary">
                      Texto de 100–250 palavras em editor limpo sem corretor automático para expor lacunas reais.
                    </p>
                  </div>
                </button>
              </div>
            </CardContent>
          </Card>

          {/* Validation / API Error Banner */}
          {submitError && (
            <div
              role="alert"
              data-testid="setup-error-banner"
              className={cn(
                "flex items-start gap-3 rounded-2xl border-2 px-4 py-3.5 text-sm font-bold animate-pop-in",
                submitError.kind === "validation"
                  ? "border-brand-coral/55 bg-brand-coral-soft text-[#B91C1C]"
                  : "border-brand-amber/55 bg-brand-amber-soft text-[#9A5200]",
              )}
            >
              <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" aria-hidden="true" />
              <div className="space-y-0.5">
                <p>
                  {submitError.kind === "validation"
                    ? "Ajuste a configuração da sessão"
                    : "Não foi possível iniciar a sessão no servidor"}
                </p>
                <p className="text-xs font-semibold opacity-90">
                  {submitError.message}
                </p>
              </div>
            </div>
          )}

          {sessionMode === "interview_prep" && (
            <Card data-testid="pressure-rehearsal-card">
              <CardContent className="space-y-3 p-5 sm:p-6">
                <label className="flex items-start gap-2.5 text-sm font-bold text-ink-primary">
                  <input
                    type="checkbox"
                    className="mt-1"
                    data-testid="pressure-rehearsal-toggle"
                    checked={rehearsalEnabled}
                    disabled={isSubmitting}
                    onChange={(evt) => setRehearsalEnabled(evt.target.checked)}
                  />
                  <span>
                    Ensaio sob Pressão: simular uma entrevista que você definir
                    <span className="mt-0.5 block text-xs font-medium text-ink-secondary">
                      Sem correção durante o ensaio; as pistas vêm todas no final.
                    </span>
                  </span>
                </label>
                {rehearsalEnabled && (
                  <div className="grid gap-3 sm:grid-cols-2">
                    <input
                      data-testid="rehearsal-context"
                      value={rehearsalContext}
                      disabled={isSubmitting}
                      onChange={(evt) => setRehearsalContext(evt.target.value)}
                      placeholder="Empresa ou contexto (ex.: banco, startup)"
                      className="rounded-xl border-2 border-slate-200 bg-white p-2.5 text-sm focus:border-brand-cobalt focus:outline-none"
                    />
                    <input
                      data-testid="rehearsal-role"
                      value={rehearsalRole}
                      disabled={isSubmitting}
                      onChange={(evt) => setRehearsalRole(evt.target.value)}
                      placeholder="Vaga (ex.: Backend Developer)"
                      className="rounded-xl border-2 border-slate-200 bg-white p-2.5 text-sm focus:border-brand-cobalt focus:outline-none"
                    />
                  </div>
                )}
              </CardContent>
            </Card>
          )}

          <label
            data-testid="explicit-more-new-units"
            className="flex items-start gap-2.5 px-1 text-xs font-semibold text-ink-secondary"
          >
            <input
              type="checkbox"
              className="mt-0.5"
              checked={explicitMoreNewUnits}
              disabled={isSubmitting}
              onChange={(evt) => setExplicitMoreNewUnits(evt.target.checked)}
            />
            <span>
              Hoje quero mais conteúdo novo do que o recomendado (se o padrão de hoje for só
              revisão, você verá um aviso curto).
            </span>
          </label>

          {/* Action Bar */}
          <div className="flex flex-col gap-4 rounded-2xl border-2 border-slate-200 bg-white p-5 shadow-card sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="emerald">+{estimatedXp} XP de consistência</Badge>
                <span className="text-xs font-bold text-ink-muted tabular-nums-strict">
                  {durationMinutes} min ·{" "}
                  {isRehearsal ? "Ensaio sob Pressão" : "Sessão Livre · sem cronômetro"}
                </span>
              </div>
              <p className="text-sm font-bold text-ink-primary">
                {formatSessionTrackLabel(sessionTrack)} · {formatModalityLabel(modality)}
              </p>
            </div>

            <TactileButton
              type="submit"
              variant="primary"
              size="lg"
              data-testid="start-session-button"
              isLoading={isSubmitting}
              disabled={!liveValidation.valid && sessionTrack === "free_topic" && trimmedFreeTopicLength === 0}
              rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
              className="sm:min-w-[230px]"
            >
              Começar Sessão
            </TactileButton>
          </div>
        </form>
      </main>
    </div>
  );
}
