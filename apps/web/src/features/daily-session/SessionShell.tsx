"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Flag,
  Lightbulb,
  MessageSquareText,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
  Target,
  Trophy,
} from "lucide-react";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
  type ApiErrorKind,
} from "@/shared/api/client";
import {
  isReformulationVerifiedResponse,
  type DailyDiagnosticSummaryResponse,
  type FeedbackTurnResponse,
  type NoticingConfirmResponse,
  type ProductionTurnResponse,
  type SessionBlockId,
  type SessionBootstrapResponse,
  type WarmupEvaluationResponse,
  type WarmupItemDTO,
} from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import {
  formatErrorCategoryLabel,
  formatHintTypeLabel,
} from "@/shared/lib/pedagogy-labels";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  NoticingTextPanel,
  SegmentedSessionBar,
  StreakFlameBadge,
  TactileButton,
  XpCounterPill,
} from "@/shared/ui";
import { SpeakingStudio } from "@/features/speaking-studio/SpeakingStudio";
import { MindfulnessAnchorCard } from "@/features/tab-support";
import { WritingEditorSurface } from "@/features/writing-editor/WritingEditorSurface";
import { DailyDiagnosticSummary } from "./DailyDiagnosticSummary";
import { FeedbackDrawer } from "./FeedbackDrawer";
import {
  clearSessionBootstrapCache,
  readSessionBootstrapCache,
  saveSessionBootstrapCache,
} from "./session-storage";
import {
  formatModalityLabel,
  formatSessionModeLabel,
  formatSessionTrackLabel,
} from "./setup-rules";

const DELETE_BURST_GAP_MS = 1500;

export interface SessionShellProps {
  readonly sessionId: string;
  readonly initialSession?: SessionBootstrapResponse | null;
  readonly apiClient?: ApiClientPort;
}

const CHALLENGE_KIND_LABELS: Readonly<
  Record<WarmupItemDTO["challenge_kind"], string>
> = {
  active_reformulation: "Reformulação Ativa",
  context_completion: "Produção em Contexto",
  spontaneous_anchor: "Frase Âncora Original",
};

function getBlockDurationSeconds(
  session: SessionBootstrapResponse,
  block: SessionBlockId,
): number {
  switch (block) {
    case "warmup":
      return session.time_allocation.warmup_seconds;
    case "production":
      return session.time_allocation.production_seconds;
    case "feedback":
      return session.time_allocation.feedback_seconds;
  }
}

function mergePendingErrorNodes(
  existing: readonly FeedbackTurnResponse[],
  incoming: readonly FeedbackTurnResponse[],
): readonly FeedbackTurnResponse[] {
  if (incoming.length === 0) {
    return existing;
  }
  const byId = new Map<string, FeedbackTurnResponse>();
  for (const node of existing) {
    byId.set(node.error_node_id, node);
  }
  for (const node of incoming) {
    byId.set(node.error_node_id, node);
  }
  return Array.from(byId.values());
}

export function SessionShell({
  sessionId,
  initialSession = null,
  apiClient,
}: SessionShellProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  routerRef.current = router;
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [session, setSession] = useState<SessionBootstrapResponse | null>(
    initialSession,
  );
  const [loadState, setLoadState] = useState<"loading" | "ready" | "error">(
    initialSession ? "ready" : "loading",
  );
  const [errorInfo, setErrorInfo] = useState<{
    readonly kind: ApiErrorKind;
    readonly message: string;
  } | null>(null);

  const [activeBlock, setActiveBlock] = useState<SessionBlockId>(
    initialSession?.active_block ?? "warmup",
  );
  const [remainingSeconds, setRemainingSeconds] = useState<number>(
    initialSession
      ? getBlockDurationSeconds(initialSession, initialSession.active_block)
      : 0,
  );
  const [isTimerPaused, setIsTimerPaused] = useState<boolean>(false);
  const [sessionElapsedSeconds, setSessionElapsedSeconds] = useState<number>(0);
  const [mindfulnessDismissed, setMindfulnessDismissed] = useState<boolean>(false);
  const [breakCheckpointDismissed, setBreakCheckpointDismissed] = useState<boolean>(false);

  // Block 1 Active Recall Warmup interaction state (ZERO passive translation / multiple choice)
  const [warmupIndex, setWarmupIndex] = useState<number>(0);
  const [warmupDrafts, setWarmupDrafts] = useState<Readonly<Record<string, string>>>({});
  const [completedWarmupIds, setCompletedWarmupIds] = useState<readonly string[]>(
    initialSession?.completed_warmup_ids ?? [],
  );
  const [isSubmittingWarmup, setIsSubmittingWarmup] = useState<boolean>(false);
  const [warmupSubmitError, setWarmupSubmitError] = useState<string | null>(null);
  const [currentWarmupEvaluation, setCurrentWarmupEvaluation] =
    useState<WarmupEvaluationResponse | null>(null);
  const [warmupBlockCompleted, setWarmupBlockCompleted] = useState<boolean>(false);
  const [warmupXpEarned, setWarmupXpEarned] = useState<number>(0);

  // Block 2 & Block 3 accumulated session state
  const [completedProductionTurnsCount, setCompletedProductionTurnsCount] =
    useState<number>(0);
  const [pendingErrorNodes, setPendingErrorNodes] = useState<
    readonly FeedbackTurnResponse[]
  >(initialSession?.pending_error_nodes ?? []);
  const [microCelebration, setMicroCelebration] = useState<string | null>(null);
  const [diagnosticSummary, setDiagnosticSummary] =
    useState<DailyDiagnosticSummaryResponse | null>(null);
  const [isCompletingSession, setIsCompletingSession] = useState<boolean>(false);
  const [completeError, setCompleteError] = useState<string | null>(null);
  // v2 (p5, p13): speech invitation state; declining has no effect on progress.
  const [nudgeAnswer, setNudgeAnswer] = useState<string | null>(null);

  // Silent cognitive timing/backtrack refs for the active warmup item
  const warmupItemShownAtRef = useRef<number>(Date.now());
  const warmupFirstKeyLatencyMsRef = useRef<number | null>(null);
  const warmupBacktrackCountRef = useRef<number>(0);
  const warmupInDeleteBurstRef = useRef<boolean>(false);
  const warmupLastDeleteAtRef = useRef<number>(0);

  const resetWarmupItemTelemetry = useCallback(() => {
    warmupItemShownAtRef.current = Date.now();
    warmupFirstKeyLatencyMsRef.current = null;
    warmupBacktrackCountRef.current = 0;
    warmupInDeleteBurstRef.current = false;
    warmupLastDeleteAtRef.current = 0;
  }, []);

  const loadSession = useCallback(
    async (signal?: AbortSignal) => {
      const cached = initialSession ?? readSessionBootstrapCache(sessionId);
      if (cached) {
        setSession(cached);
        setActiveBlock(cached.active_block);
        setRemainingSeconds(getBlockDurationSeconds(cached, cached.active_block));
        if (cached.completed_warmup_ids?.length) {
          const cachedIds = cached.completed_warmup_ids;
          setCompletedWarmupIds((prev) =>
            Array.from(new Set([...prev, ...cachedIds])),
          );
        }
        if (cached.pending_error_nodes?.length) {
          const cachedNodes = cached.pending_error_nodes;
          setPendingErrorNodes((prev) => mergePendingErrorNodes(prev, cachedNodes));
        }
        setLoadState("ready");
      } else {
        setLoadState("loading");
      }
      setErrorInfo(null);

      try {
        const fresh = await client.fetchSession(sessionId, { signal });
        saveSessionBootstrapCache(fresh);
        setSession(fresh);
        setActiveBlock((prev) => prev ?? fresh.active_block);
        setRemainingSeconds((prev) =>
          prev > 0 ? prev : getBlockDurationSeconds(fresh, fresh.active_block),
        );
        if (fresh.completed_warmup_ids?.length) {
          const freshIds = fresh.completed_warmup_ids;
          setCompletedWarmupIds((prev) =>
            Array.from(new Set([...prev, ...freshIds])),
          );
        }
        if (fresh.pending_error_nodes?.length) {
          const freshNodes = fresh.pending_error_nodes;
          setPendingErrorNodes((prev) => mergePendingErrorNodes(prev, freshNodes));
        }
        if (fresh.status === "completed" || fresh.status === "abandoned") {
          try {
            const summary = await client.fetchSessionSummary(sessionId, { signal });
            setDiagnosticSummary(summary);
          } catch {
            // Keep session shell usable even if summary fetch fails transiently
          }
        }
        setLoadState("ready");
      } catch (error: unknown) {
        if (error instanceof DOMException && error.name === "AbortError") {
          return;
        }
        if (error instanceof ApiClientError) {
          if (error.kind === "forbidden") {
            routerRef.current.replace("/onboarding");
            return;
          }
          if (error.kind === "not_found" || error.kind === "validation") {
            clearSessionBootstrapCache(sessionId);
            setSession(null);
            setLoadState("error");
            setErrorInfo({ kind: error.kind, message: error.message });
            return;
          }
          if (!cached) {
            setLoadState("error");
            setErrorInfo({ kind: error.kind, message: error.message });
          }
          return;
        }

        if (!cached) {
          setLoadState("error");
          setErrorInfo({
            kind: "server",
            message:
              error instanceof Error
                ? error.message
                : "Erro ao carregar a sessão.",
          });
        }
      }
    },
    [client, initialSession, sessionId],
  );

  useEffect(() => {
    if (initialSession) {
      return;
    }
    const controller = new AbortController();
    void loadSession(controller.signal);
    return () => controller.abort();
  }, [initialSession, loadSession]);

  // Live block countdown timer & break checkpoint tracker
  useEffect(() => {
    if (loadState !== "ready" || isTimerPaused || diagnosticSummary !== null) {
      return;
    }
    const timer = window.setInterval(() => {
      setRemainingSeconds((prev) => Math.max(0, prev - 1));
      setSessionElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [diagnosticSummary, isTimerPaused, loadState]);

  const switchBlock = useCallback(
    (nextBlock: SessionBlockId) => {
      if (!session) {
        return;
      }
      if (
        nextBlock === "feedback" &&
        activeBlock !== "feedback" &&
        session.session_type === "pressure_rehearsal"
      ) {
        // v2 (p22): no correction during the rehearsal; hint cycles start when it ends.
        void client
          .finishRehearsal(session.session_id)
          .then((finished) => {
            const nodes = finished.pending_error_nodes ?? [];
            setPendingErrorNodes((prev) => mergePendingErrorNodes(prev, nodes));
          })
          .catch(() => {
            setCompleteError(
              "Não foi possível abrir as correções do ensaio agora. Tente de novo em instantes.",
            );
          });
      }
      if (
        activeBlock === "warmup" &&
        nextBlock === "production" &&
        completedWarmupIds.length > 0
      ) {
        setMicroCelebration(
          "Bloco 1 (Aquecimento FSRS) concluído! Mente ativa para produzir em inglês.",
        );
      } else if (
        activeBlock === "production" &&
        nextBlock === "feedback" &&
        completedProductionTurnsCount > 0
      ) {
        setMicroCelebration(
          "Bloco 2 (Produção Ativa) concluído! Agora as pistas: você tenta corrigir primeiro.",
        );
      } else if (nextBlock !== activeBlock) {
        setMicroCelebration(null);
      }
      setActiveBlock(nextBlock);
      setRemainingSeconds(getBlockDurationSeconds(session, nextBlock));
      setIsTimerPaused(false);
    },
    [
      client,
      activeBlock,
      completedProductionTurnsCount,
      completedWarmupIds.length,
      session,
    ],
  );

  const handleSpeechNudgeAnswer = useCallback(
    async (accepted: boolean) => {
      try {
        const res = await client.answerSpeechNudge(accepted);
        setNudgeAnswer(res?.message_pt ?? (accepted ? "Boa!" : "Tudo bem."));
      } catch {
        setNudgeAnswer(accepted ? "Boa!" : "Tudo bem, sem problema.");
      }
    },
    [client],
  );

  const handleExit = useCallback(() => {
    router.push("/");
  }, [router]);

  const handleWarmupKeyDown = useCallback(
    (event: KeyboardEvent<HTMLTextAreaElement>) => {
      const now = Date.now();
      if (
        warmupFirstKeyLatencyMsRef.current === null &&
        !["Shift", "Control", "Alt", "Meta", "Tab", "CapsLock"].includes(event.key)
      ) {
        warmupFirstKeyLatencyMsRef.current = Math.max(
          0,
          now - warmupItemShownAtRef.current,
        );
      }

      if (event.key === "Backspace" || event.key === "Delete") {
        const isNewBurst =
          !warmupInDeleteBurstRef.current ||
          now - warmupLastDeleteAtRef.current > DELETE_BURST_GAP_MS;
        if (isNewBurst) {
          warmupBacktrackCountRef.current += 1;
          warmupInDeleteBurstRef.current = true;
        }
        warmupLastDeleteAtRef.current = now;
      } else if (event.key.length === 1 || event.key === "Enter") {
        warmupInDeleteBurstRef.current = false;
      }
    },
    [],
  );

  const handleProductionTurnCompleted = useCallback(
    (turn: ProductionTurnResponse) => {
      setCompletedProductionTurnsCount((prev) => prev + 1);
      setSession((prev) => {
        if (!prev) {
          return prev;
        }
        const updated: SessionBootstrapResponse = {
          ...prev,
          gamification: turn.gamification,
        };
        saveSessionBootstrapCache(updated);
        return updated;
      });
      if (turn.pending_error_nodes.length > 0) {
        setPendingErrorNodes((prev) =>
          mergePendingErrorNodes(prev, turn.pending_error_nodes),
        );
      }
    },
    [],
  );

  const handleConfirmNoticingSpan = useCallback(
    (spanId: string, userResponse: string): Promise<NoticingConfirmResponse> => {
      return client.confirmNoticingSpan(spanId, { user_response: userResponse });
    },
    [client],
  );

  const handleActivateNoticingSpans = useCallback(async () => {
    const targetSessionId = session?.session_id ?? sessionId;
    const res = await client.activateSessionNoticing(targetSessionId);
    return res?.remaining_seconds_by_span;
  }, [client, session?.session_id, sessionId]);

  const handleFeedbackItemUpdated = useCallback(
    (updated: FeedbackTurnResponse) => {
      setPendingErrorNodes((prev) => mergePendingErrorNodes(prev, [updated]));
    },
    [],
  );

  const verifiedFeedbackCount = useMemo(
    () =>
      pendingErrorNodes.filter((item) => isReformulationVerifiedResponse(item))
        .length,
    [pendingErrorNodes],
  );
  const remainingFeedbackCount = Math.max(
    0,
    pendingErrorNodes.length - verifiedFeedbackCount,
  );
  const allFeedbackVerified = remainingFeedbackCount === 0;

  const handleCompleteSession = useCallback(
    async (forceEarlyExit: boolean) => {
      if (!session || isCompletingSession) {
        return;
      }
      if (!forceEarlyExit && !allFeedbackVerified) {
        return;
      }
      setIsCompletingSession(true);
      setCompleteError(null);
      try {
        const summary = await client.completeSession(session.session_id, {
          force_early_exit: forceEarlyExit,
        });
        setDiagnosticSummary(summary);
        setIsTimerPaused(true);
        clearSessionBootstrapCache(session.session_id);
        setSession((prev) =>
          prev
            ? {
                ...prev,
                status: summary.status,
                gamification: summary.gamification,
              }
            : prev,
        );
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível concluir a sessão e gerar o diagnóstico diário.";
        setCompleteError(message);
      } finally {
        setIsCompletingSession(false);
      }
    },
    [allFeedbackVerified, client, isCompletingSession, session],
  );

  const activeBlockProgressPct = useMemo(() => {
    if (!session) {
      return 0;
    }
    if (diagnosticSummary !== null) {
      return 100;
    }
    if (activeBlock === "warmup") {
      if (session.warmup_items.length === 0) {
        return 100;
      }
      return Math.min(
        100,
        Math.round((completedWarmupIds.length / session.warmup_items.length) * 100),
      );
    }
    const blockDuration = getBlockDurationSeconds(session, activeBlock);
    if (blockDuration <= 0) {
      return 0;
    }
    const elapsed = blockDuration - remainingSeconds;
    const timePct = Math.min(
      100,
      Math.max(10, Math.round((elapsed / blockDuration) * 100)),
    );
    if (activeBlock === "production" && completedProductionTurnsCount > 0) {
      return Math.min(100, Math.max(timePct, completedProductionTurnsCount * 50));
    }
    if (activeBlock === "feedback" && pendingErrorNodes.length > 0) {
      const feedbackPct = Math.round(
        (verifiedFeedbackCount / pendingErrorNodes.length) * 100,
      );
      return Math.min(100, Math.max(timePct, feedbackPct));
    }
    return timePct;
  }, [
    activeBlock,
    completedProductionTurnsCount,
    completedWarmupIds.length,
    diagnosticSummary,
    pendingErrorNodes.length,
    remainingSeconds,
    session,
    verifiedFeedbackCount,
  ]);

  if (loadState === "loading") {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface-canvas px-4">
        <Card className="w-full max-w-md p-6 text-center">
          <div className="mx-auto mb-3 h-10 w-10 animate-spin rounded-full border-4 border-brand-cobalt/25 border-t-brand-cobalt" />
          <p className="font-display text-base font-extrabold text-ink-primary">
            Preparando sua sessão cognitiva...
          </p>
          <p className="mt-1 text-xs font-medium text-ink-muted">
            Carregando fila FSRS (20%) e calibragem i+1 (60%)
          </p>
        </Card>
      </div>
    );
  }

  if (loadState === "error" || !session) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-surface-canvas px-4">
        <Card accent="coral" className="w-full max-w-lg">
          <CardHeader>
            <div className="flex items-center gap-2 text-[#B91C1C]">
              <AlertCircle className="h-5 w-5" aria-hidden="true" />
              <CardTitle>Não foi possível abrir esta sessão</CardTitle>
            </div>
            <CardDescription className="text-[#991B1B]">
              {errorInfo?.message ?? "Sessão indisponível no momento."}
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-wrap items-center gap-3 pt-2">
            <TactileButton
              variant="outline"
              onClick={handleExit}
              leftIcon={<ArrowLeft className="h-4 w-4" aria-hidden="true" />}
            >
              Voltar para configuração
            </TactileButton>
            {errorInfo?.kind !== "not_found" && (
              <TactileButton
                variant="cobalt"
                onClick={() => void loadSession()}
                leftIcon={<RefreshCw className="h-4 w-4" aria-hidden="true" />}
              >
                Tentar novamente
              </TactileButton>
            )}
          </CardContent>
        </Card>
      </div>
    );
  }

  const tabAdaptation = session.tab_adaptations ?? null;
  const isTabEnabled = Boolean(tabAdaptation?.enabled);
  const showBreakCheckpoint =
    isTabEnabled &&
    typeof tabAdaptation?.break_checkpoint_after_sec === "number" &&
    tabAdaptation.break_checkpoint_after_sec > 0 &&
    session.time_allocation.duration_minutes >= 20 &&
    sessionElapsedSeconds >= tabAdaptation.break_checkpoint_after_sec &&
    !breakCheckpointDismissed &&
    diagnosticSummary === null;

  const warmupItems = session.warmup_items;
  const currentWarmupItem: WarmupItemDTO | undefined = warmupItems[warmupIndex];
  const currentWarmupDraft = currentWarmupItem
    ? (warmupDrafts[currentWarmupItem.unit_id] ?? "")
    : "";

  const handleSubmitWarmupItem = async () => {
    if (
      !currentWarmupItem ||
      currentWarmupDraft.trim().length < 2 ||
      isSubmittingWarmup
    ) {
      return;
    }

    setIsSubmittingWarmup(true);
    setWarmupSubmitError(null);

    const responseLatencyMs =
      warmupFirstKeyLatencyMsRef.current ??
      Math.max(0, Date.now() - warmupItemShownAtRef.current);
    const editBacktrackCount = warmupBacktrackCountRef.current;

    try {
      const evaluation = await client.submitWarmupItem(
        session.session_id,
        currentWarmupItem.unit_id,
        {
          submission_text: currentWarmupDraft.trim(),
          modality: "writing",
          response_latency_ms: responseLatencyMs,
          hesitation_ratio: 0,
          edit_backtrack_count: editBacktrackCount,
          hint_used: false,
        },
      );

      setSession((prev) => {
        if (!prev) {
          return prev;
        }
        const updated: SessionBootstrapResponse = {
          ...prev,
          gamification: evaluation.gamification,
        };
        saveSessionBootstrapCache(updated);
        return updated;
      });

      setWarmupXpEarned((prev) => prev + evaluation.xp_awarded);
      setCompletedWarmupIds((prev) =>
        prev.includes(currentWarmupItem.unit_id)
          ? prev
          : [...prev, currentWarmupItem.unit_id],
      );

      if (evaluation.feedback_turn !== null) {
        const feedbackTurn = evaluation.feedback_turn;
        setPendingErrorNodes((prev) =>
          mergePendingErrorNodes(prev, [feedbackTurn]),
        );
      }

      setCurrentWarmupEvaluation(evaluation);
      if (evaluation.block_completed) {
        setWarmupBlockCompleted(true);
      }
    } catch (error: unknown) {
      const message =
        error instanceof ApiClientError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Não foi possível avaliar sua resposta no aquecimento FSRS.";
      setWarmupSubmitError(message);
    } finally {
      setIsSubmittingWarmup(false);
    }
  };

  const handleAdvanceWarmup = () => {
    if (warmupIndex < warmupItems.length - 1) {
      setWarmupIndex((prev) => prev + 1);
      setCurrentWarmupEvaluation(null);
      setWarmupSubmitError(null);
      resetWarmupItemTelemetry();
    } else {
      setWarmupBlockCompleted(true);
      setCurrentWarmupEvaluation(null);
      setWarmupSubmitError(null);
    }
  };

  const isLastWarmupItem = warmupIndex >= warmupItems.length - 1;
  const showStandaloneCelebration =
    warmupItems.length > 0 && warmupBlockCompleted && currentWarmupEvaluation === null;
  const showInlineCelebrationAfterLastEval =
    warmupItems.length > 0 &&
    currentWarmupEvaluation !== null &&
    (currentWarmupEvaluation.block_completed || isLastWarmupItem);

  return (
    <div data-testid="session-shell" className="min-h-screen bg-surface-canvas pb-16">
      {/* Single-focus sticky top progress bar — NO sidebar or distracting menus */}
      <header className="sticky top-0 z-30 border-b-2 border-slate-200/80 bg-surface-canvas/95 backdrop-blur-md">
        <div className="mx-auto max-w-4xl space-y-3 px-4 py-3.5 sm:px-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2 text-xs font-bold text-ink-secondary">
              <Badge variant="cobalt">
                {formatSessionModeLabel(session.session_mode)}
              </Badge>
              <span>{formatSessionTrackLabel(session.session_track)}</span>
              <span aria-hidden="true" className="text-slate-300">
                &middot;
              </span>
              <span>{formatModalityLabel(session.modality)}</span>
            </div>

            <div className="flex items-center gap-2">
              <StreakFlameBadge
                compact
                streakDays={session.gamification.current_streak_days}
                completedToday={session.gamification.completed_today}
              />
              <XpCounterPill
                compact
                totalXp={session.gamification.total_xp}
              />
            </div>
          </div>

          <SegmentedSessionBar
            allocation={session.time_allocation}
            mode="live"
            activeBlock={activeBlock}
            activeBlockProgressPct={activeBlockProgressPct}
            remainingSeconds={remainingSeconds}
            isTimerPaused={isTimerPaused}
            calmProgressMode={
              // v2 (p11): no Free Session shows a countdown; only the rehearsal may.
              session.session_type !== "pressure_rehearsal" ||
              Boolean(isTabEnabled && tabAdaptation?.hide_countdown_timer)
            }
            onToggleTimer={() => setIsTimerPaused((prev) => !prev)}
            onExit={handleExit}
          />
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-6 px-4 pt-6 sm:px-6 sm:pt-8">
        {session.explicit_choice_warning && diagnosticSummary === null && (
          <div
            role="note"
            data-testid="explicit-choice-warning"
            className="flex items-start gap-2 rounded-2xl border-2 border-brand-amber/40 bg-brand-amber-soft px-4 py-3 text-xs font-semibold text-ink-primary"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-brand-amber" aria-hidden="true" />
            <span>{session.explicit_choice_warning}</span>
          </div>
        )}
        {session.returning_after_absence && session.welcome_back_message_pt && diagnosticSummary === null && (
          <div
            role="note"
            data-testid="welcome-back-banner"
            className="rounded-2xl border-2 border-brand-emerald/40 bg-brand-emerald-soft/60 px-4 py-3 text-sm font-semibold text-[#2B6B00]"
          >
            {session.welcome_back_message_pt}
          </div>
        )}
        {session.speech_nudge && diagnosticSummary === null && (
          <div
            data-testid={`speech-nudge-${session.speech_nudge.kind}`}
            className="space-y-2 rounded-2xl border-2 border-brand-cobalt/30 bg-brand-cobalt-soft/40 px-4 py-3 text-sm font-semibold text-ink-primary"
          >
            <p>{session.speech_nudge.message_pt}</p>
            {session.speech_nudge.kind === "invite" &&
              (nudgeAnswer === null ? (
                <div className="flex flex-wrap gap-2">
                  <TactileButton
                    size="sm"
                    variant="cobalt"
                    data-testid="speech-nudge-accept"
                    onClick={() => void handleSpeechNudgeAnswer(true)}
                  >
                    Vou falar
                  </TactileButton>
                  <TactileButton
                    size="sm"
                    variant="ghost"
                    data-testid="speech-nudge-decline"
                    onClick={() => void handleSpeechNudgeAnswer(false)}
                  >
                    Agora não
                  </TactileButton>
                </div>
              ) : (
                <p className="text-xs text-ink-secondary">{nudgeAnswer}</p>
              ))}
          </div>
        )}
        {diagnosticSummary !== null ? (
          <DailyDiagnosticSummary
            summary={diagnosticSummary}
            onStartNewSession={handleExit}
          />
        ) : (
          <>
            {showBreakCheckpoint && (
              <Card
                accent="emerald"
                data-testid="tab-break-checkpoint-card"
                className="animate-pop-in"
              >
                <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div className="space-y-1">
                    <p className="font-display text-sm font-extrabold text-[#2B6B00]">
                      Convite para uma pausa breve (opcional)
                    </p>
                    <p className="text-xs font-medium text-ink-secondary">
                      Sessões de {session.time_allocation.duration_minutes} min ficam mais leves com pausas breves. Respire, tome água e retome no seu ritmo.
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <TactileButton
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => setIsTimerPaused(true)}
                    >
                      Pausar um instante
                    </TactileButton>
                    <TactileButton
                      type="button"
                      variant="primary"
                      size="sm"
                      data-testid="tab-break-dismiss-button"
                      onClick={() => {
                        setIsTimerPaused(false);
                        setBreakCheckpointDismissed(true);
                      }}
                    >
                      Continuar
                    </TactileButton>
                  </div>
                </CardContent>
              </Card>
            )}

            {microCelebration && (
              <div
                data-testid="block-micro-celebration"
                role="status"
                className="animate-pop-in flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-brand-emerald bg-brand-emerald-soft px-4 py-3 text-sm font-bold text-[#2B6B00]"
              >
                <div className="flex items-center gap-2">
                  <Sparkles className="h-4 w-4 shrink-0 text-brand-emerald" aria-hidden="true" />
                  <span>{microCelebration}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setMicroCelebration(null)}
                  className="rounded-lg px-2 py-1 text-xs font-extrabold text-[#2B6B00]/80 hover:bg-white/60"
                >
                  Fechar
                </button>
              </div>
            )}

            {/* Compact Block Stepper */}
            <nav
              aria-label="Etapas da sessão 20/60/20"
              className="grid grid-cols-3 gap-2 rounded-2xl border-2 border-slate-200 bg-white p-1.5 shadow-card"
            >
              {(
                [
                  { id: "warmup", label: "1. Aquecimento", pct: "20%" },
                  { id: "production", label: "2. Produção i+1", pct: "60%" },
                  { id: "feedback", label: "3. Feedback", pct: "20%" },
                ] as const
              ).map((step) => {
                const isActive = activeBlock === step.id;
                const showPendingBadge =
                  step.id === "feedback" && remainingFeedbackCount > 0;
                return (
                  <button
                    key={step.id}
                    type="button"
                    data-testid={`block-tab-${step.id}`}
                    aria-current={isActive ? "step" : undefined}
                    onClick={() => switchBlock(step.id)}
                    className={cn(
                      "flex items-center justify-center gap-1.5 rounded-xl px-2.5 py-2 text-xs font-extrabold transition-colors sm:text-sm",
                      isActive
                        ? "bg-brand-emerald text-white shadow-sm"
                        : "text-ink-secondary hover:bg-slate-100 hover:text-ink-primary",
                    )}
                  >
                    <span>{step.label}</span>
                    {showPendingBadge ? (
                      <span
                        className={cn(
                          "rounded-full px-1.5 py-0.5 text-[10px] font-extrabold tabular-nums-strict",
                          isActive
                            ? "bg-white/25 text-white"
                            : "bg-brand-amber-soft text-[#9A5200]",
                        )}
                      >
                        {remainingFeedbackCount}
                      </span>
                    ) : (
                      <span
                        className={cn(
                          "hidden rounded-full px-1.5 py-0.5 text-[10px] sm:inline-block",
                          isActive
                            ? "bg-white/20 text-white"
                            : "bg-slate-100 text-ink-muted",
                        )}
                      >
                        {step.pct}
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>

        {/* BLOCO 1 — AQUECIMENTO FSRS (20%) */}
        {activeBlock === "warmup" && (
          <section
            data-testid="block-warmup-panel"
            aria-label="Bloco 1: Aquecimento FSRS"
            className="space-y-5 animate-pop-in"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <Badge variant="amber">Bloco 1 · Recuperação Ativa FSRS (20%)</Badge>
                <h1 className="mt-2 font-display text-2xl font-extrabold text-ink-primary">
                  Aquecimento de Memória Ativa
                </h1>
                <p className="mt-1 text-sm text-ink-secondary">
                  Produza ou reformule estruturas vencidas no FSRS sem tradução passiva.
                </p>
              </div>
              <Badge variant="neutral" className="tabular-nums-strict">
                {completedWarmupIds.length}/{warmupItems.length} concluídos
              </Badge>
            </div>

            {warmupItems.length === 0 ? (
              <Card accent="emerald">
                <CardContent className="space-y-4 p-6">
                  <div className="flex items-start gap-3">
                    <CheckCircle2
                      className="mt-0.5 h-6 w-6 shrink-0 text-brand-emerald"
                      aria-hidden="true"
                    />
                    <div className="space-y-1">
                      <h2 className="font-display text-lg font-extrabold text-ink-primary">
                        Fila FSRS zerada para hoje!
                      </h2>
                      <p className="text-sm text-ink-secondary">
                        Você não tem estruturas vencidas no agendador neste momento. Avance direto para o cenário calibrado em i+1 do Bloco 2.
                      </p>
                    </div>
                  </div>
                  <TactileButton
                    variant="primary"
                    size="lg"
                    data-testid="proceed-to-production-button"
                    onClick={() => switchBlock("production")}
                    rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
                  >
                    Iniciar Bloco 2 — Produção Ativa
                  </TactileButton>
                </CardContent>
              </Card>
            ) : showStandaloneCelebration ? (
              <Card
                accent="emerald"
                data-testid="warmup-celebration-card"
                className="animate-pop-in"
              >
                <CardContent className="space-y-4 p-6">
                  <div className="flex items-center gap-3">
                    <span className="inline-flex h-12 w-12 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white">
                      <Trophy className="h-6 w-6" aria-hidden="true" />
                    </span>
                    <div>
                      <Badge variant="emerald">
                        +{warmupXpEarned} XP no aquecimento
                      </Badge>
                      <h2 className="mt-1 font-display text-xl font-extrabold text-ink-primary">
                        Aquecimento FSRS concluído!
                      </h2>
                    </div>
                  </div>
                  <p className="text-sm text-ink-secondary">
                    Suas {warmupItems.length} estruturas alvo já foram reativadas na memória de trabalho. Agora aplique-as em contexto inédito no Bloco 2.
                  </p>
                  <TactileButton
                    variant="primary"
                    size="lg"
                    data-testid="proceed-to-production-button"
                    onClick={() => switchBlock("production")}
                    rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
                  >
                    Avançar para Produção Ativa (60%)
                  </TactileButton>
                </CardContent>
              </Card>
            ) : (
              currentWarmupItem && (
                <div className="space-y-4">
                  <Card data-testid="active-warmup-card">
                    <CardHeader className="border-b border-slate-100 pb-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex flex-wrap items-center gap-2">
                          <Badge variant="amber">
                            Desafio {warmupIndex + 1} de {warmupItems.length}
                          </Badge>
                          <Badge variant="neutral">
                            {CHALLENGE_KIND_LABELS[currentWarmupItem.challenge_kind]}
                          </Badge>
                          <Badge variant="structural">
                            {currentWarmupItem.structural_tag}
                          </Badge>
                        </div>
                        <span className="text-xs font-bold text-ink-muted tabular-nums-strict">
                          Visto há {currentWarmupItem.days_since_last_seen}d ·{" "}
                          {currentWarmupItem.memory_stage === "procedural"
                            ? "Procedimental"
                            : "Declarativa"}
                        </span>
                      </div>
                      <CardTitle className="mt-2">
                        {currentWarmupItem.prompt_instruction}
                      </CardTitle>
                      <CardDescription>
                        Categoria alvo: <strong>{currentWarmupItem.category_label}</strong>
                      </CardDescription>
                    </CardHeader>

                    <CardContent className="space-y-4 pt-4">
                      <div className="rounded-xl border-2 border-brand-amber/35 bg-brand-amber-soft/70 p-4">
                        <p className="text-xs font-extrabold uppercase tracking-wider text-[#9A5200]">
                          Contexto para produção ativa (L2)
                        </p>
                        <p className="mt-1.5 text-[15px] font-semibold leading-relaxed text-ink-primary">
                          {currentWarmupItem.context_cue}
                        </p>
                      </div>

                      <div className="space-y-1.5">
                        <label
                          htmlFor="warmup-active-response"
                          className="block text-xs font-extrabold text-ink-primary"
                        >
                          Sua produção ativa em inglês (sem corretor ortográfico):
                        </label>
                        <textarea
                          id="warmup-active-response"
                          data-testid="warmup-active-textarea"
                          rows={3}
                          spellCheck={false}
                          autoCorrect="off"
                          autoCapitalize="off"
                          autoComplete="off"
                          disabled={
                            isSubmittingWarmup || currentWarmupEvaluation !== null
                          }
                          value={currentWarmupDraft}
                          onKeyDown={handleWarmupKeyDown}
                          onChange={(event) => {
                            const nextVal = event.target.value;
                            setWarmupDrafts((prev) => ({
                              ...prev,
                              [currentWarmupItem.unit_id]: nextVal,
                            }));
                            setWarmupSubmitError(null);
                          }}
                          placeholder="Reformulate or produce a natural English sentence applying the target structure..."
                          className="w-full rounded-xl border-2 border-slate-200 bg-white p-3.5 text-sm font-medium text-ink-primary placeholder:text-slate-400 focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15 disabled:bg-slate-50 disabled:text-ink-secondary"
                        />
                      </div>

                      {warmupSubmitError && (
                        <div
                          role="alert"
                          className="flex items-center gap-2 rounded-xl border-2 border-brand-coral/40 bg-brand-coral-soft px-3.5 py-2.5 text-xs font-semibold text-[#B91C1C]"
                        >
                          <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                          <span>{warmupSubmitError}</span>
                        </div>
                      )}

                      {/* Duolingo-style Motivational Evaluation Banner */}
                      {currentWarmupEvaluation && (
                        <div
                          data-testid="warmup-evaluation-banner"
                          data-outcome={
                            currentWarmupEvaluation.is_correct
                              ? "correct"
                              : "needs_repair"
                          }
                          className={cn(
                            "animate-pop-in space-y-3 rounded-2xl border-2 p-4",
                            currentWarmupEvaluation.is_correct
                              ? "border-brand-emerald bg-brand-emerald-soft"
                              : "border-brand-amber bg-brand-amber-soft",
                          )}
                        >
                          {currentWarmupEvaluation.is_correct ? (
                            <div className="space-y-2">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2">
                                  <CheckCircle2
                                    className="h-5 w-5 text-brand-emerald"
                                    aria-hidden="true"
                                  />
                                  <span className="font-display text-base font-extrabold text-[#2B6B00]">
                                    Recuperação ativa excelente!
                                  </span>
                                </div>
                                <Badge variant="emerald">
                                  <Sparkles className="h-3 w-3" aria-hidden="true" />+
                                  {currentWarmupEvaluation.xp_awarded} XP
                                </Badge>
                              </div>
                              <div className="flex flex-wrap items-center gap-2 text-xs font-semibold text-[#2B6B00]">
                                {currentWarmupEvaluation.new_stability_days !== null && (
                                  <span className="tabular-nums-strict">
                                    Nova estabilidade FSRS:{" "}
                                    {currentWarmupEvaluation.new_stability_days.toFixed(1)}{" "}
                                    dias
                                  </span>
                                )}
                                {currentWarmupEvaluation.new_memory_stage && (
                                  <Badge variant="emerald">
                                    {currentWarmupEvaluation.new_memory_stage ===
                                    "procedural"
                                      ? "Memória Procedimental"
                                      : "Memória Declarativa"}
                                  </Badge>
                                )}
                                {currentWarmupEvaluation.is_canonical_daily_review ===
                                  false && (
                                  <span className="text-ink-secondary">
                                    · Revisão extra de hoje (FSRS preservado)
                                  </span>
                                )}
                              </div>
                            </div>
                          ) : (
                            <div className="space-y-2.5">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex items-center gap-2">
                                  <Lightbulb
                                    className="h-5 w-5 text-brand-amber"
                                    aria-hidden="true"
                                  />
                                  <span className="font-display text-base font-extrabold text-[#9A5200]">
                                    Quase lá! Pista de autocorreção (Etapa 1)
                                  </span>
                                </div>
                                {currentWarmupEvaluation.xp_awarded > 0 && (
                                  <Badge variant="amber">
                                    +{currentWarmupEvaluation.xp_awarded} XP
                                  </Badge>
                                )}
                              </div>

                              {currentWarmupEvaluation.feedback_turn && (
                                <div className="space-y-2 rounded-xl border border-brand-amber/35 bg-white p-3.5">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <Badge
                                      variant="cobalt"
                                      data-hint-type={
                                        currentWarmupEvaluation.feedback_turn.hint_type
                                      }
                                    >
                                      {formatHintTypeLabel(
                                        currentWarmupEvaluation.feedback_turn.hint_type,
                                      )}
                                    </Badge>
                                    <Badge variant="neutral">
                                      {formatErrorCategoryLabel(
                                        currentWarmupEvaluation.feedback_turn
                                          .error_category,
                                      )}
                                    </Badge>
                                  </div>
                                  <p
                                    data-testid="warmup-stage1-hint-prompt"
                                    className="text-sm font-semibold leading-relaxed text-ink-primary"
                                  >
                                    {currentWarmupEvaluation.feedback_turn.hint_prompt}
                                  </p>
                                  <p className="text-[11px] font-medium text-ink-muted">
                                    Adicionado à fila do Bloco 3 para autocorreção ativa na Etapa 1.
                                  </p>
                                </div>
                              )}
                            </div>
                          )}

                          {!showInlineCelebrationAfterLastEval && (
                            <div className="flex justify-end pt-1">
                              <TactileButton
                                variant="primary"
                                size="md"
                                data-testid="warmup-continue-button"
                                onClick={handleAdvanceWarmup}
                                rightIcon={
                                  <ArrowRight className="h-4 w-4" aria-hidden="true" />
                                }
                              >
                                Próximo desafio
                              </TactileButton>
                            </div>
                          )}
                        </div>
                      )}

                      {currentWarmupEvaluation === null && (
                        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                          <span className="text-xs font-semibold text-ink-muted">
                            Recuperação ativa: produza em inglês antes de validar no FSRS.
                          </span>
                          <TactileButton
                            variant="primary"
                            size="md"
                            data-testid="warmup-submit-button"
                            isLoading={isSubmittingWarmup}
                            disabled={currentWarmupDraft.trim().length < 2}
                            onClick={() => void handleSubmitWarmupItem()}
                            rightIcon={<Send className="h-4 w-4" aria-hidden="true" />}
                          >
                            Verificar resposta
                          </TactileButton>
                        </div>
                      )}
                    </CardContent>
                  </Card>

                  {/* Micro-celebration banner immediately upon completing Block 1 */}
                  {showInlineCelebrationAfterLastEval && (
                    <Card
                      accent="emerald"
                      data-testid="warmup-celebration-card"
                      className="animate-pop-in"
                    >
                      <CardContent className="flex flex-wrap items-center justify-between gap-4 p-5">
                        <div className="flex items-center gap-3">
                          <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white">
                            <Trophy className="h-6 w-6" aria-hidden="true" />
                          </span>
                          <div>
                            <Badge variant="emerald">
                              Bloco 1 concluído · +{warmupXpEarned} XP
                            </Badge>
                            <h2 className="mt-1 font-display text-lg font-extrabold text-ink-primary">
                              Memória ativa aquecida com sucesso!
                            </h2>
                            <p className="text-xs font-medium text-ink-secondary">
                              Suas estruturas FSRS estão prontas para produção contextualizada em i+1.
                            </p>
                          </div>
                        </div>

                        <TactileButton
                          variant="primary"
                          size="lg"
                          data-testid="proceed-to-production-button"
                          onClick={() => {
                            setWarmupBlockCompleted(true);
                            setCurrentWarmupEvaluation(null);
                            switchBlock("production");
                          }}
                          rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
                        >
                          Avançar para Produção Ativa (60%)
                        </TactileButton>
                      </CardContent>
                    </Card>
                  )}
                </div>
              )
            )}

            {/* Compact preview card of Block 2 so the learner sees what comes next */}
            <Card accent="cobalt" elevated={false}>
              <CardContent className="flex flex-wrap items-center justify-between gap-4 p-4 sm:p-5">
                <div className="space-y-1">
                  <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wide text-[#0369A1]">
                    <Target className="h-4 w-4" aria-hidden="true" />
                    <span>A seguir no Bloco 2 (60%) · Cenário i+1</span>
                  </div>
                  <p className="font-display text-base font-extrabold text-ink-primary">
                    {session.production_scenario.topic_title}
                  </p>
                  <p className="text-xs text-ink-secondary">
                    {session.production_scenario.consolidated_ratio_pct}% vocabulário consolidado (i) ·{" "}
                    {session.production_scenario.target_ratio_pct}% estruturas alvo (+1) ·{" "}
                    Persona: {session.production_scenario.interviewer_persona}
                  </p>
                </div>

                <TactileButton
                  variant="outline"
                  size="sm"
                  onClick={() => switchBlock("production")}
                >
                  Ver cenário i+1
                </TactileButton>
              </CardContent>
            </Card>
          </section>
        )}

        {/* BLOCO 2 — PRODUÇÃO CONTEXTUALIZADA i+1 (60%) */}
        {activeBlock === "production" && (
          <section
            data-testid="block-production-panel"
            aria-label="Bloco 2: Produção Contextualizada i+1"
            className="space-y-5 animate-pop-in"
          >
            {isTabEnabled &&
              tabAdaptation?.enable_mindfulness_anchor &&
              !mindfulnessDismissed && (
                <MindfulnessAnchorCard
                  singleCategoryFocus={tabAdaptation.single_category_focus ?? null}
                  onComplete={() => setMindfulnessDismissed(true)}
                  onSkip={() => setMindfulnessDismissed(true)}
                />
              )}

            <Card>
              <CardHeader className="border-b border-slate-100 pb-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="cobalt">Bloco 2 · Produção Ativa (60%)</Badge>
                  <Badge variant="emerald">
                    {session.production_scenario.consolidated_ratio_pct}% i /{" "}
                    {session.production_scenario.target_ratio_pct}% +1
                  </Badge>
                  <Badge variant="neutral">
                    CEFR {session.production_scenario.cefr_target}
                  </Badge>
                </div>
                <CardTitle className="mt-2 text-xl">
                  {session.production_scenario.topic_title}
                </CardTitle>
                <CardDescription>
                  {session.production_scenario.context_brief}
                </CardDescription>
              </CardHeader>

              <CardContent className="space-y-4 pt-4">
                {session.production_scenario.target_structures.length > 0 && (
                  <div className="space-y-2">
                    <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
                      Estruturas-alvo (+1) para aplicar naturalmente (L2-only)
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {session.production_scenario.target_structures.map((target) => (
                        <Badge key={target.unit_id} variant="structural">
                          {target.structural_tag}
                        </Badge>
                      ))}
                    </div>
                  </div>
                )}

                {session.modality === "writing" &&
                  session.production_scenario.support_text.trim().length > 0 &&
                  session.production_scenario.noticing_annotations.spans.length > 0 && (
                    <NoticingTextPanel
                      title="Texto de apoio i+1 · Noticing L2-only"
                      text={session.production_scenario.support_text}
                      batch={session.production_scenario.noticing_annotations}
                      onConfirmSpan={handleConfirmNoticingSpan}
                      onActivateSpans={handleActivateNoticingSpans}
                    />
                  )}
              </CardContent>
            </Card>

            {session.modality === "writing" ? (
              <WritingEditorSurface
                sessionId={session.session_id}
                apiClient={client}
                promptHint={session.production_scenario.opening_prompt}
                minWords={session.production_scenario.word_count_target?.min_words ?? 100}
                maxWords={session.production_scenario.word_count_target?.max_words ?? 250}
                tabAdaptation={tabAdaptation}
                onTurnCompleted={handleProductionTurnCompleted}
                onProceedToFeedback={() => switchBlock("feedback")}
              />
            ) : (
              <SpeakingStudio
                sessionId={session.session_id}
                scenario={session.production_scenario}
                sessionTrack={session.session_track}
                apiClient={client}
                tabAdaptation={tabAdaptation}
                onTurnCompleted={handleProductionTurnCompleted}
                onProceedToFeedback={() => switchBlock("feedback")}
              />
            )}

            <div className="flex justify-end">
              <TactileButton
                variant={pendingErrorNodes.length > 0 ? "primary" : "outline"}
                size="md"
                data-testid="block2-go-feedback-button"
                onClick={() => switchBlock("feedback")}
                rightIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
              >
                {pendingErrorNodes.length > 0
                  ? `Ir para Bloco 3 — ${pendingErrorNodes.length} pista(s) Stage 1`
                  : "Ir para o Bloco 3 — Feedback 2 Etapas"}
              </TactileButton>
            </div>
          </section>
        )}

        {/* BLOCO 3 — FEEDBACK CORRETIVO EM 2 ETAPAS (20%) */}
        {activeBlock === "feedback" && (
          <section
            data-testid="block-feedback-panel"
            aria-label="Bloco 3: Feedback Corretivo em 2 Etapas"
            className="space-y-5 animate-pop-in"
          >
            <Card accent="emerald">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Badge variant="emerald">Bloco 3 · Feedback Corretivo (20%)</Badge>
                    <Badge variant="neutral">Lyster &amp; Saito + Swain</Badge>
                  </div>
                  <Badge
                    variant={remainingFeedbackCount > 0 ? "amber" : "emerald"}
                    className="tabular-nums-strict"
                  >
                    {remainingFeedbackCount > 0
                      ? `${remainingFeedbackCount} ${
                          remainingFeedbackCount === 1 ? "pista pendente" : "pistas pendentes"
                        }`
                      : "Ciclo concluído"}
                  </Badge>
                </div>
                <CardTitle className="mt-2 text-xl">
                  Pista antes da resposta
                </CardTitle>
                <CardDescription>
                  Você tenta corrigir primeiro, com pistas cada vez mais claras. A resposta aparece se as pistas não bastarem ou se você pedir.
                </CardDescription>
              </CardHeader>

              <CardContent className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-xl border-2 border-brand-amber/40 bg-white p-4">
                  <div className="flex items-center gap-2 font-display text-sm font-extrabold text-[#9A5200]">
                    <MessageSquareText
                      className="h-4 w-4 text-brand-amber"
                      aria-hidden="true"
                    />
                    <span>Pistas graduais</span>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
                    Primeiro um pedido de esclarecimento, depois uma pista mais direta. Se preferir, pode pedir para ver a resposta (com um aviso).
                  </p>
                </div>

                <div className="rounded-xl border-2 border-brand-cobalt/40 bg-white p-4">
                  <div className="flex items-center gap-2 font-display text-sm font-extrabold text-[#0369A1]">
                    <ShieldCheck
                      className="h-4 w-4 text-brand-cobalt"
                      aria-hidden="true"
                    />
                    <span>Forma natural + frase sua</span>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">
                    Depois da forma natural, o ciclo fecha com uma frase nova e sua. Se não der hoje, tudo bem: o ciclo volta na próxima sessão.
                  </p>
                </div>
              </CardContent>
            </Card>

            {/* Interactive 2-Step Corrective Feedback Drawer */}
            <FeedbackDrawer
              items={pendingErrorNodes}
              modality={session.modality}
              apiClient={client}
              onItemUpdated={handleFeedbackItemUpdated}
            />

            {completeError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-2xl border-2 border-brand-coral/40 bg-brand-coral-soft px-4 py-3 text-xs font-bold text-[#B91C1C]"
              >
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{completeError}</span>
              </div>
            )}

            <div className="flex flex-col gap-3 rounded-2xl border-2 border-slate-200 bg-white p-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <p className="font-display text-sm font-extrabold text-ink-primary">
                  {allFeedbackVerified
                    ? "Tudo verificado! Pronto para gerar seu Diagnóstico Diário."
                    : `${remainingFeedbackCount} ${
                        remainingFeedbackCount === 1
                          ? "pista em aberto"
                          : "pistas em aberto"
                      }. Pode encerrar quando quiser: elas voltam na próxima sessão.`}
                </p>
                <p className="text-xs font-medium text-ink-muted">
                  Sair antes não é abandono: tudo o que você praticou hoje conta.
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                <TactileButton
                  variant="ghost"
                  size="sm"
                  data-testid="early-exit-session-button"
                  disabled={isCompletingSession}
                  onClick={() => void handleCompleteSession(true)}
                  leftIcon={<Flag className="h-4 w-4" aria-hidden="true" />}
                >
                  Encerrar por hoje
                </TactileButton>

                <TactileButton
                  variant="primary"
                  size="md"
                  data-testid="complete-session-button"
                  disabled={!allFeedbackVerified || isCompletingSession}
                  isLoading={isCompletingSession}
                  onClick={() => void handleCompleteSession(false)}
                  rightIcon={<CheckCircle2 className="h-4 w-4" aria-hidden="true" />}
                >
                  Concluir Sessão e Ver Diagnóstico
                </TactileButton>
              </div>
            </div>
          </section>
        )}
          </>
        )}
      </main>
    </div>
  );
}
