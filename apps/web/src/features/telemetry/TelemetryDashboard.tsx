"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  BrainCircuit,
  Clock,
  Flame,
  LogOut,
  Mic,
  PenLine,
  RefreshCw,
  ShieldAlert,
  TrendingUp,
} from "lucide-react";
import { useOptionalAuth } from "@/features/auth/AuthContext";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import type { TelemetryOverviewResponse } from "@/shared/api/contracts";
import { getNextCefrTarget } from "@/shared/lib/cefr-labels";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  StreakFlameBadge,
  TactileButton,
  XpCounterPill,
} from "@/shared/ui";

export interface TelemetryDashboardProps {
  readonly initialOverview?: TelemetryOverviewResponse | null;
  readonly apiClient?: ApiClientPort;
}

const WINDOW_OPTIONS = [7, 30, 90] as const;
type WindowOption = (typeof WINDOW_OPTIONS)[number];

const ERROR_CATEGORY_LABELS: Readonly<Record<string, string>> = {
  verb_tense: "Tempo Verbal",
  preposition: "Preposição",
  lexical_collocation: "Colocação Lexical",
  syntax_order: "Ordem Sintática",
  subject_verb_agreement: "Concordância Verbal",
  article_determiner: "Artigo / Determinante",
  conditional_modality: "Condicional / Modal",
  morphological_inflection: "Flexão Morfológica",
  pronunciation_intelligibility: "Clareza na Pronúncia",
};

function formatGapCategoryLabel(category: string): string {
  return ERROR_CATEGORY_LABELS[category] ?? category.replace(/_/g, " ");
}

function formatShortDate(isoDate: string): string {
  const parts = isoDate.split("-");
  if (parts.length !== 3) {
    return isoDate;
  }
  return `${parts[2]}/${parts[1]}`;
}

/**
 * Slice 4 — Cognitive Telemetry & Neuroplasticity Dashboard (PRD RF-05).
 * Displays procedural migration rate, recurring 30-day gap map, and 14-day speaking/writing active volume.
 */
export function TelemetryDashboard({
  initialOverview = null,
  apiClient,
}: TelemetryDashboardProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const auth = useOptionalAuth();
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);
  const [isLoggingOut, setIsLoggingOut] = useState<boolean>(false);

  const [windowDays, setWindowDays] = useState<WindowOption>(
    initialOverview?.window_days === 7 || initialOverview?.window_days === 90
      ? initialOverview.window_days
      : 30,
  );
  const [overview, setOverview] = useState<TelemetryOverviewResponse | null>(
    initialOverview,
  );
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">(
    initialOverview ? "ready" : "loading",
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadTelemetry = useCallback(
    async (targetWindow: WindowOption, signal?: AbortSignal) => {
      setLoadState((prev) => (prev === "ready" && overview ? "ready" : "loading"));
      setErrorMessage(null);
      try {
        const data = await client.fetchTelemetryOverview(targetWindow, { signal });
        setOverview(data);
        setLoadState("ready");
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (error instanceof ApiClientError && error.kind === "forbidden") {
          routerRef.current.replace("/onboarding");
          return;
        }
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível carregar a telemetria cognitiva.";
        setErrorMessage(message);
        setLoadState("error");
      }
    },
    [client, overview],
  );

  useEffect(() => {
    if (initialOverview && initialOverview.window_days === windowDays) {
      return;
    }
    const controller = new AbortController();
    void loadTelemetry(windowDays, controller.signal);
    return () => controller.abort();
  }, [initialOverview, loadTelemetry, windowDays]);

  const maxGapOccurrences = useMemo(() => {
    if (!overview || overview.recurring_gaps_30d.length === 0) {
      return 1;
    }
    return Math.max(
      1,
      ...overview.recurring_gaps_30d.map((item) => item.occurrence_count),
    );
  }, [overview]);

  const maxDailyMinutes = useMemo(() => {
    if (!overview || overview.daily_active_minutes.length === 0) {
      return 1;
    }
    return Math.max(
      1,
      ...overview.daily_active_minutes.map((day) => day.active_minutes),
    );
  }, [overview]);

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

  return (
    <div data-testid="telemetry-dashboard" className="min-h-screen bg-surface-canvas pb-16">
      <header className="sticky top-0 z-20 border-b-2 border-slate-200/80 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              data-testid="telemetry-back-home"
              className="inline-flex h-10 w-10 items-center justify-center rounded-xl border-2 border-slate-200 bg-surface-canvas text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
              aria-label="Voltar para configuração da sessão"
            >
              <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            </Link>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-lg font-extrabold tracking-tight text-ink-primary sm:text-xl">
                  Telemetria Cognitiva
                </h1>
                {overview && (
                  <Badge variant="cobalt" data-testid="telemetry-cefr-badge">
                    CEFR {overview.cefr_band} &rarr; {getNextCefrTarget(overview.cefr_band)}
                  </Badge>
                )}
              </div>
              <p className="text-xs font-semibold text-ink-muted">
                Migração para memória procedimental, gargalos recorrentes e ritmo ativo
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {overview && (
              <>
                <StreakFlameBadge
                  compact
                  streakDays={overview.gamification.current_streak_days}
                  completedToday={overview.gamification.completed_today}
                />
                <XpCounterPill
                  compact
                  totalXp={overview.gamification.total_xp}
                  dailyXp={overview.gamification.daily_xp_today}
                  dailyGoal={overview.gamification.daily_goal_xp}
                />
              </>
            )}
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

      <main className="mx-auto max-w-5xl space-y-6 px-4 pt-6 sm:px-6 sm:pt-8">
        {/* Time Window Selector Bar */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-slate-200 bg-white p-3.5 shadow-card">
          <div className="flex items-center gap-2 text-xs font-bold text-ink-secondary">
            <Activity className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
            <span>Janela de análise cognitiva</span>
          </div>
          <div
            role="group"
            aria-label="Selecionar janela de dias"
            className="flex items-center gap-1.5 rounded-xl bg-slate-100 p-1"
          >
            {WINDOW_OPTIONS.map((days) => {
              const selected = windowDays === days;
              return (
                <button
                  key={days}
                  type="button"
                  data-testid={`telemetry-window-${days}`}
                  onClick={() => setWindowDays(days)}
                  aria-pressed={selected}
                  className={cn(
                    "rounded-lg px-3 py-1.5 text-xs font-extrabold transition-colors tabular-nums-strict",
                    selected
                      ? "bg-brand-cobalt text-white shadow-sm"
                      : "text-ink-secondary hover:bg-white hover:text-ink-primary",
                  )}
                >
                  {days} dias
                </button>
              );
            })}
          </div>
        </div>

        {loadState === "loading" && !overview && (
          <Card className="p-8 text-center">
            <div className="mx-auto mb-3 h-9 w-9 animate-spin rounded-full border-4 border-brand-cobalt/25 border-t-brand-cobalt" />
            <p className="font-display text-sm font-extrabold text-ink-primary">
              Agregando indicadores de neuroplasticidade...
            </p>
            <p className="mt-1 text-xs text-ink-muted">
              Consultando unidades FSRS, nós de erro e histórico ativo no MongoDB
            </p>
          </Card>
        )}

        {errorMessage && (
          <Card accent="coral" data-testid="telemetry-error-banner">
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="flex items-center gap-2 text-sm font-bold text-[#B91C1C]">
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{errorMessage}</span>
              </div>
              <TactileButton
                variant="outline"
                size="sm"
                onClick={() => void loadTelemetry(windowDays)}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Tentar novamente
              </TactileButton>
            </CardContent>
          </Card>
        )}

        {overview && (
          <>
            {/* KPI Summary Grid */}
            <section
              aria-label="Indicadores principais de consolidação"
              className="grid gap-4 md:grid-cols-3"
            >
              {/* KPI 1: Procedural Migration */}
              <Card accent="emerald" data-testid="telemetry-migration-card">
                <CardContent className="space-y-3 p-5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#2B6B00]">
                      <BrainCircuit className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
                      <span>Migração Procedimental</span>
                    </span>
                    <Badge variant="emerald" className="tabular-nums-strict">
                      {overview.migration.target_reached_count} meta &ge; 21d
                    </Badge>
                  </div>

                  <div className="flex items-baseline gap-2">
                    <span className="font-display text-3xl font-extrabold text-ink-primary tabular-nums-strict">
                      {overview.migration.migration_rate_pct.toFixed(1)}%
                    </span>
                    <span className="text-xs font-semibold text-ink-muted tabular-nums-strict">
                      ({overview.migration.procedural_units_count} /{" "}
                      {overview.migration.total_units} unidades)
                    </span>
                  </div>

                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className="h-full rounded-full bg-brand-emerald transition-all"
                      style={{
                        width: `${Math.min(100, Math.max(0, overview.migration.migration_rate_pct))}%`,
                      }}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-semibold text-ink-secondary">
                    <span className="tabular-nums-strict">
                      Declarativas: {overview.migration.declarative_units_count}
                    </span>
                    <span className="tabular-nums-strict">
                      Estabilidade média:{" "}
                      {overview.migration.avg_stability_days.toFixed(1)}d
                    </span>
                  </div>
                </CardContent>
              </Card>

              {/* KPI 2: Active Volume */}
              <Card accent="cobalt" data-testid="telemetry-volume-card">
                <CardContent className="space-y-3 p-5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
                      <Clock className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
                      <span>Produção Ativa ({overview.window_days}d)</span>
                    </span>
                    <Badge variant="cobalt" className="tabular-nums-strict">
                      {overview.total_sessions_window}{" "}
                      {overview.total_sessions_window === 1 ? "sessão" : "sessões"}
                    </Badge>
                  </div>

                  <div className="flex items-baseline gap-2">
                    <span className="font-display text-3xl font-extrabold text-ink-primary tabular-nums-strict">
                      {overview.total_active_minutes_window.toFixed(1)} min
                    </span>
                  </div>

                  <p className="text-xs leading-relaxed text-ink-secondary">
                    Soma de turnos ativos em voz e escrita sem tradução passiva.
                  </p>
                </CardContent>
              </Card>

              {/* KPI 3: Consistency & Streak */}
              <Card accent="amber" data-testid="telemetry-streak-card">
                <CardContent className="space-y-3 p-5">
                  <div className="flex items-center justify-between gap-2">
                    <span className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#9A5200]">
                      <Flame className="h-4 w-4 text-brand-amber" aria-hidden="true" />
                      <span>Ritmo e Streak</span>
                    </span>
                    <Badge variant="amber" className="tabular-nums-strict">
                      Recorde {overview.gamification.longest_streak_days}d
                    </Badge>
                  </div>

                  <div className="flex items-baseline gap-2">
                    <span className="font-display text-3xl font-extrabold text-ink-primary tabular-nums-strict">
                      {overview.gamification.current_streak_days}{" "}
                      {overview.gamification.current_streak_days === 1 ? "dia" : "dias"}
                    </span>
                  </div>

                  <p className="text-xs font-semibold text-ink-secondary tabular-nums-strict">
                    Hoje: {overview.gamification.daily_xp_today} /{" "}
                    {overview.gamification.daily_goal_xp} XP de meta diária
                  </p>
                </CardContent>
              </Card>
            </section>

            {/* Detailed Charts Section */}
            <div className="grid gap-5 lg:grid-cols-2">
              {/* Recurring 30d Gaps Map */}
              <Card data-testid="telemetry-gaps-card">
                <CardHeader>
                  <div className="flex items-center gap-2">
                    <ShieldAlert className="h-5 w-5 text-brand-amber" aria-hidden="true" />
                    <CardTitle className="text-base">
                      Mapa de Gargalos Recorrentes (30d)
                    </CardTitle>
                  </div>
                  <CardDescription>
                    Categorias de erro ordenadas por recorrência com taxa ativa vs. consolidada.
                  </CardDescription>
                </CardHeader>
                <CardContent>
                  {overview.recurring_gaps_30d.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-surface-canvas p-5 text-center">
                      <p className="text-sm font-bold text-ink-primary">
                        Nenhum gargalo recorrente nos últimos 30 dias
                      </p>
                      <p className="mt-1 text-xs text-ink-muted">
                        Desvios persistentes detectados no Bloco 2 aparecem aqui ranqueados para calibragem i+1.
                      </p>
                    </div>
                  ) : (
                    <ul className="space-y-3.5">
                      {overview.recurring_gaps_30d.map((gap) => {
                        const widthPct = Math.round(
                          (gap.occurrence_count / maxGapOccurrences) * 100,
                        );
                        return (
                          <li
                            key={gap.error_category}
                            data-testid={`telemetry-gap-${gap.error_category}`}
                            className="space-y-1.5 rounded-xl border border-slate-200 bg-surface-canvas p-3.5"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-display text-sm font-extrabold text-ink-primary">
                                {formatGapCategoryLabel(gap.error_category)}
                              </span>
                              <div className="flex flex-wrap items-center gap-1.5">
                                <Badge variant="amber" className="tabular-nums-strict">
                                  {gap.occurrence_count}{" "}
                                  {gap.occurrence_count === 1
                                    ? "ocorrência"
                                    : "ocorrências"}
                                </Badge>
                                <Badge variant="neutral" className="tabular-nums-strict">
                                  Dif. {gap.avg_difficulty.toFixed(1)}
                                </Badge>
                              </div>
                            </div>

                            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                              <div
                                className="h-full rounded-full bg-brand-amber"
                                style={{ width: `${Math.max(8, widthPct)}%` }}
                              />
                            </div>

                            <div className="flex items-center justify-between text-[11px] font-semibold text-ink-muted tabular-nums-strict">
                              <span>Em treino ativo: {gap.active_count}</span>
                              <span>Consolidadas: {gap.procedural_count}</span>
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </CardContent>
              </Card>

              {/* Daily Active Volume (Speaking vs Writing) */}
              <Card data-testid="telemetry-daily-volume-card">
                <CardHeader>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <TrendingUp className="h-5 w-5 text-brand-cobalt" aria-hidden="true" />
                      <CardTitle className="text-base">
                        Volume Diário de Produção Ativa
                      </CardTitle>
                    </div>
                    <div className="flex items-center gap-3 text-[11px] font-bold text-ink-secondary">
                      <span className="inline-flex items-center gap-1">
                        <Mic className="h-3 w-3 text-brand-cobalt" aria-hidden="true" />
                        Fala
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <PenLine className="h-3 w-3 text-brand-emerald" aria-hidden="true" />
                        Escrita
                      </span>
                    </div>
                  </div>
                  <CardDescription>
                    Minutos ativos por data local e XP de consistência acumulado.
                  </CardDescription>
                </CardHeader>

                <CardContent>
                  {overview.daily_active_minutes.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-surface-canvas p-5 text-center">
                      <p className="text-sm font-bold text-ink-primary">
                        Sem sessões concluídas nesta janela ainda
                      </p>
                      <p className="mt-1 text-xs text-ink-muted">
                        Conclua uma sessão de 10 a 30 minutos para visualizar seu gráfico de fala e escrita.
                      </p>
                      <div className="mt-4">
                        <Link href="/">
                          <TactileButton variant="primary" size="sm">
                            Iniciar Sessão Hoje
                          </TactileButton>
                        </Link>
                      </div>
                    </div>
                  ) : (
                    <ul className="space-y-3">
                      {overview.daily_active_minutes.map((day) => {
                        const speakingPct = Math.round(
                          (day.speaking_minutes / maxDailyMinutes) * 100,
                        );
                        const writingPct = Math.round(
                          (day.writing_minutes / maxDailyMinutes) * 100,
                        );
                        return (
                          <li
                            key={day.local_date}
                            data-testid={`telemetry-day-${day.local_date}`}
                            className="space-y-1.5 rounded-xl border border-slate-200 bg-surface-canvas p-3"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                              <span className="font-display font-extrabold text-ink-primary tabular-nums-strict">
                                {formatShortDate(day.local_date)}
                              </span>
                              <div className="flex items-center gap-2 text-[11px] font-bold text-ink-secondary tabular-nums-strict">
                                <span>{day.active_minutes.toFixed(1)} min</span>
                                <span aria-hidden="true">&middot;</span>
                                <span>
                                  {day.sessions_count}{" "}
                                  {day.sessions_count === 1 ? "sessão" : "sessões"}
                                </span>
                                <Badge variant="emerald">+{day.xp_earned} XP</Badge>
                              </div>
                            </div>

                            <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-200">
                              {speakingPct > 0 && (
                                <div
                                  title={`Fala: ${day.speaking_minutes.toFixed(1)} min`}
                                  className="h-full bg-brand-cobalt"
                                  style={{ width: `${Math.max(4, speakingPct)}%` }}
                                />
                              )}
                              {writingPct > 0 && (
                                <div
                                  title={`Escrita: ${day.writing_minutes.toFixed(1)} min`}
                                  className="h-full bg-brand-emerald"
                                  style={{ width: `${Math.max(4, writingPct)}%` }}
                                />
                              )}
                            </div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
