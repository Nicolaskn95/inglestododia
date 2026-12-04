"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertCircle,
  ArrowLeft,
  Brain,
  CheckCircle2,
  Music,
  PauseCircle,
  RefreshCw,
} from "lucide-react";
import { ApiClientError, createApiClient, type ApiClientPort } from "@/shared/api/client";
import type {
  GamificationSnapshot,
  MusicAttemptResponse,
  MusicCatalogResponse,
  MusicCurateResponse,
  MusicTrackWithExcerptsDTO,
} from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  StreakFlameBadge,
  TactileButton,
  XpCounterPill,
} from "@/shared/ui";
import { DetectiveChallengeCard } from "./DetectiveChallengeCard";
import { MusicCuratorPanel } from "./MusicCuratorPanel";
import { YouTubeExcerptPlayer } from "./YouTubeExcerptPlayer";

export interface MusicStudioViewProps {
  readonly apiClient?: ApiClientPort;
  readonly initialCatalog?: MusicCatalogResponse | null;
}

export function MusicStudioView({
  apiClient,
  initialCatalog = null,
}: MusicStudioViewProps) {
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [catalog, setCatalog] = useState<MusicCatalogResponse | null>(initialCatalog);
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">(
    initialCatalog ? "ready" : "loading",
  );
  const [loadError, setLoadError] = useState<string | null>(null);

  const [selectedTrackId, setSelectedTrackId] = useState<string | null>(
    initialCatalog?.tracks[0]?.track_id ?? null,
  );
  const [selectedExcerptIndex, setSelectedExcerptIndex] = useState<number>(0);
  const [activePlaybackSec, setActivePlaybackSec] = useState<number | null>(null);
  const [replaysCount, setReplaysCount] = useState<number>(0);
  const [sessionSolvedCount, setSessionSolvedCount] = useState<number>(0);
  const [breakDismissedAtCount, setBreakDismissedAtCount] = useState<number>(0);

  const loadCatalog = useCallback(async () => {
    if (!client.fetchMusicCatalog) {
      setLoadState("error");
      setLoadError("Cliente de API do Modo Música não configurado.");
      return;
    }
    setLoadState("loading");
    setLoadError(null);
    try {
      const resp = await client.fetchMusicCatalog();
      setCatalog(resp);
      setLoadState("ready");
      if (resp.tracks.length > 0) {
        setSelectedTrackId((prev) => prev ?? resp.tracks[0].track_id);
      }
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : "Não foi possível carregar o catálogo musical.";
      setLoadState("error");
      setLoadError(msg);
    }
  }, [client]);

  useEffect(() => {
    if (initialCatalog) {
      return;
    }
    void loadCatalog();
  }, [initialCatalog, loadCatalog]);

  const activeTrack: MusicTrackWithExcerptsDTO | null = useMemo(() => {
    if (!catalog || catalog.tracks.length === 0) {
      return null;
    }
    return (
      catalog.tracks.find((track) => track.track_id === selectedTrackId) ??
      catalog.tracks[0]
    );
  }, [catalog, selectedTrackId]);

  const activeExcerpt = useMemo(() => {
    if (!activeTrack || activeTrack.excerpts.length === 0) {
      return null;
    }
    return (
      activeTrack.excerpts[selectedExcerptIndex] ?? activeTrack.excerpts[0]
    );
  }, [activeTrack, selectedExcerptIndex]);

  const handleSelectTrack = (trackId: string) => {
    setSelectedTrackId(trackId);
    setSelectedExcerptIndex(0);
    setActivePlaybackSec(null);
    setReplaysCount(0);
  };

  const handleAttemptResolved = (
    excerptId: string,
    result: MusicAttemptResponse,
  ) => {
    setSessionSolvedCount((prev) => prev + 1);
    setCatalog((prev) => {
      if (!prev) {
        return prev;
      }
      return {
        ...prev,
        gamification: result.gamification,
        tracks: prev.tracks.map((track) => ({
          ...track,
          excerpts: track.excerpts.map((ex) =>
            ex.excerpt_id === excerptId
              ? {
                  ...ex,
                  spokenToStandard: result.spoken_to_standard,
                  completed: true,
                  last_is_correct: result.is_correct,
                  saved_fsrs_unit_id: result.fsrs_unit_id,
                  challenge: {
                    ...ex.challenge,
                    correctIndex: result.correct_index,
                    contextClue: result.context_clue,
                    formNote: result.form_note,
                  },
                }
              : ex,
          ),
        })),
      };
    });
  };

  const handlePracticeCompleted = (
    excerptId: string,
    gamification: GamificationSnapshot,
    sentence: string,
  ) => {
    setCatalog((prev) => {
      if (!prev) {
        return prev;
      }
      return {
        ...prev,
        gamification,
        tracks: prev.tracks.map((track) => ({
          ...track,
          excerpts: track.excerpts.map((ex) =>
            ex.excerpt_id === excerptId
              ? {
                  ...ex,
                  practice_completed: true,
                  practice_sentence: sentence,
                }
              : ex,
          ),
        })),
      };
    });
  };

  const handleTrackCurated = (res: MusicCurateResponse) => {
    setCatalog((prev) => {
      if (!prev) {
        return prev;
      }
      const remaining = prev.tracks.filter(
        (tr) => tr.track_id !== res.track.track_id,
      );
      return {
        ...prev,
        tracks: [res.track, ...remaining],
      };
    });
    setSelectedTrackId(res.track.track_id);
    setSelectedExcerptIndex(0);
    setActivePlaybackSec(null);
    setReplaysCount(0);
  };

  const showTabBreakCard = Boolean(
    catalog?.tab_mode_active &&
      catalog.tab_break_interval &&
      sessionSolvedCount > 0 &&
      sessionSolvedCount % catalog.tab_break_interval === 0 &&
      breakDismissedAtCount !== sessionSolvedCount,
  );

  return (
    <div className="min-h-screen bg-surface-canvas pb-14">
      <header className="border-b-2 border-slate-200/80 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              data-testid="music-back-home-link"
              className="inline-flex h-10 w-10 items-center justify-center rounded-2xl border-2 border-slate-200 bg-surface-canvas text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
              aria-label="Voltar para o início"
            >
              <ArrowLeft className="h-5 w-5" aria-hidden="true" />
            </Link>
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl border-b-4 border-brand-cobalt-dark bg-brand-cobalt text-white shadow-sm">
              <Music className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-lg font-extrabold tracking-tight text-ink-primary sm:text-xl">
                  Treino com Música
                </h1>
                {catalog && (
                  <Badge variant="cobalt">CEFR {catalog.cefr_band}</Badge>
                )}
              </div>
              <p className="text-xs font-semibold text-ink-muted">
                Detetive de Contexto &middot; Focus on Form &middot; YouTube + .LRC
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/telemetry"
              className="inline-flex items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-2 text-xs font-extrabold text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
            >
              <Activity className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
              <span>Telemetria</span>
            </Link>
            {catalog && (
              <>
                <StreakFlameBadge
                  streakDays={catalog.gamification.current_streak_days}
                  completedToday={catalog.gamification.completed_today}
                />
                <XpCounterPill
                  totalXp={catalog.gamification.total_xp}
                  dailyXp={catalog.gamification.daily_xp_today}
                  dailyGoal={catalog.gamification.daily_goal_xp}
                />
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-4xl space-y-5 px-4 pt-6 sm:px-6">
        {catalog?.tab_mode_active && (
          <div
            data-testid="music-tab-guidance-banner"
            className="flex items-start gap-3 rounded-2xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/65 px-4 py-3 text-xs font-bold text-[#0369A1]"
          >
            <Brain className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
            <p>
              Ritmo acolhedor ativo: mostramos apenas 2–4 versos de cada vez, sem cronômetro,
              com pausa sugerida a cada {catalog.tab_break_interval ?? 2} trechos e replays
              ilimitados no FSRS.
            </p>
          </div>
        )}

        {showTabBreakCard && (
          <Card accent="amber" data-testid="music-tab-break-card">
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
              <div className="flex items-start gap-2.5">
                <PauseCircle className="mt-0.5 h-5 w-5 shrink-0 text-brand-amber" aria-hidden="true" />
                <div>
                  <p className="font-display text-sm font-extrabold text-[#9A5200]">
                    Pausa gentil após {sessionSolvedCount} trechos
                  </p>
                  <p className="text-xs font-semibold text-ink-secondary">
                    Respire por alguns segundos — aprender com música funciona melhor com calma e
                    sem pressa para encadear tudo de uma vez.
                  </p>
                </div>
              </div>
              <TactileButton
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setBreakDismissedAtCount(sessionSolvedCount)}
              >
                Continuar quando quiser
              </TactileButton>
            </CardContent>
          </Card>
        )}

        {loadState === "loading" && (
          <Card>
            <CardContent className="p-6 text-center text-sm font-semibold text-ink-muted">
              Carregando faixas musicais calibradas para o seu nível...
            </CardContent>
          </Card>
        )}

        {loadState === "error" && (
          <Card accent="amber">
            <CardContent className="flex flex-wrap items-center justify-between gap-3 p-5">
              <div className="flex items-center gap-2 text-xs font-bold text-[#9A5200]">
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{loadError}</span>
              </div>
              <TactileButton
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void loadCatalog()}
                leftIcon={<RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Tentar novamente
              </TactileButton>
            </CardContent>
          </Card>
        )}

        {loadState === "ready" && catalog && (
          <>
            {/* Track Selector Strip */}
            <section aria-label="Escolha uma música" className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="font-display text-sm font-extrabold uppercase tracking-wider text-ink-muted">
                  Catálogo Musical ({catalog.tracks.length} faixas)
                </h2>
              </div>

              <div className="grid gap-2.5 sm:grid-cols-2">
                {catalog.tracks.map((track) => {
                  const isActive = activeTrack?.track_id === track.track_id;
                  const solvedCount = track.excerpts.filter((ex) => ex.completed).length;

                  return (
                    <button
                      key={track.track_id}
                      type="button"
                      data-testid={`music-track-${track.video_id}`}
                      aria-pressed={isActive}
                      onClick={() => handleSelectTrack(track.track_id)}
                      className={cn(
                        "flex items-center justify-between gap-3 rounded-2xl border-2 p-3.5 text-left transition-colors",
                        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                        isActive
                          ? "border-brand-cobalt bg-brand-cobalt-soft/80 shadow-card-cobalt"
                          : "border-slate-200 bg-white hover:border-slate-300",
                      )}
                    >
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="truncate font-display text-sm font-extrabold text-ink-primary">
                            {track.title}
                          </span>
                          <Badge variant="cobalt">{track.cefr_band}</Badge>
                        </div>
                        <p className="truncate text-xs font-semibold text-ink-secondary">
                          {track.artist} &middot; {solvedCount}/{track.excerpts.length} trecho(s)
                        </p>
                      </div>
                      {solvedCount === track.excerpts.length && track.excerpts.length > 0 && (
                        <CheckCircle2
                          className="h-5 w-5 shrink-0 text-brand-emerald"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                  );
                })}
              </div>
            </section>

            {/* Excerpt switcher when a track has multiple slices */}
            {activeTrack && activeTrack.excerpts.length > 1 && (
              <div className="flex flex-wrap items-center gap-2">
                {activeTrack.excerpts.map((ex, idx) => (
                  <button
                    key={ex.excerpt_id}
                    type="button"
                    data-testid={`music-excerpt-tab-${idx}`}
                    onClick={() => {
                      setSelectedExcerptIndex(idx);
                      setActivePlaybackSec(null);
                      setReplaysCount(0);
                    }}
                    className={cn(
                      "rounded-xl border-2 px-3 py-1.5 text-xs font-extrabold transition-colors",
                      idx === selectedExcerptIndex
                        ? "border-brand-emerald bg-brand-emerald-soft text-[#2B6B00]"
                        : "border-slate-200 bg-white text-ink-secondary hover:border-slate-300",
                    )}
                  >
                    Trecho {idx + 1}: &ldquo;{ex.target_phrase}&rdquo;
                    {ex.completed ? " ✓" : ""}
                  </button>
                ))}
              </div>
            )}

            {/* Player + Context-Inference Challenge */}
            {activeTrack && activeExcerpt && (
              <div className="space-y-4">
                <YouTubeExcerptPlayer
                  videoId={activeExcerpt.video_id}
                  startSeconds={activeExcerpt.startSeconds}
                  endSeconds={activeExcerpt.endSeconds}
                  title={activeTrack.title}
                  tabModeActive={catalog.tab_mode_active}
                  onReplay={(count) => setReplaysCount(count)}
                  onTimeUpdate={(sec) => setActivePlaybackSec(sec)}
                />

                <DetectiveChallengeCard
                  excerpt={activeExcerpt}
                  activeTimeSec={activePlaybackSec}
                  replaysCount={replaysCount}
                  tabModeActive={catalog.tab_mode_active}
                  apiClient={client}
                  onAttemptResolved={handleAttemptResolved}
                  onPracticeCompleted={handlePracticeCompleted}
                />
              </div>
            )}

            {/* Add / Curate Custom Song */}
            <MusicCuratorPanel
              youtubeApiConfigured={catalog.youtube_api_configured}
              apiClient={client}
              onTrackCurated={handleTrackCurated}
            />
          </>
        )}
      </main>
    </div>
  );
}
