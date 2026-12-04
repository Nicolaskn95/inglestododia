"use client";

import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
} from "react";
import {
  AlertCircle,
  ArrowRight,
  CheckCircle2,
  Gauge,
  Lightbulb,
  MessageSquareText,
  PenLine,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import type {
  NoticingConfirmResponse,
  ProductionTurnResponse,
  TabSessionAdaptationDTO,
} from "@/shared/api/contracts";
import { CognitiveAidPanel } from "@/features/tab-support";
import { cn } from "@/shared/lib/cn";
import {
  formatErrorCategoryLabel,
  formatHintTypeLabel,
} from "@/shared/lib/pedagogy-labels";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/Card";
import { NoticingTextPanel } from "@/shared/ui/NoticingTextPanel";
import { TactileButton } from "@/shared/ui/TactileButton";

const DELETE_BURST_GAP_MS = 1500;

export interface WritingDraftMetrics {
  readonly text: string;
  readonly wordCount: number;
  readonly editBacktrackCount: number;
}

export interface WritingEditorSurfaceProps {
  readonly sessionId?: string;
  readonly apiClient?: ApiClientPort;
  readonly promptHint?: string;
  readonly placeholder?: string;
  readonly minWords?: number;
  readonly maxWords?: number;
  readonly initialValue?: string;
  readonly disabled?: boolean;
  readonly onChangeMetrics?: (metrics: WritingDraftMetrics) => void;
  readonly onSubmitDraft?: (metrics: WritingDraftMetrics) => void;
  readonly onTurnCompleted?: (turn: ProductionTurnResponse) => void;
  readonly onProceedToFeedback?: () => void;
  readonly submitLabel?: string;
  readonly tabAdaptation?: TabSessionAdaptationDTO | null;
  readonly className?: string;
}

export function countEnglishWords(text: string): number {
  const trimmed = text.trim();
  if (trimmed.length === 0) {
    return 0;
  }
  return trimmed.split(/\s+/).length;
}

function extractProducedTargetWords(
  text: string,
  adaptation?: TabSessionAdaptationDTO | null,
): readonly string[] {
  if (!adaptation?.enabled || adaptation.semantic_clusters.length === 0) {
    return [];
  }
  const normalized = text.toLowerCase();
  const seen = new Set<string>();
  const matches: string[] = [];
  for (const cluster of adaptation.semantic_clusters) {
    for (const item of cluster.items.slice(0, 4)) {
      const candidate = item.trim();
      if (!candidate || seen.has(candidate.toLowerCase())) {
        continue;
      }
      if (normalized.includes(candidate.toLowerCase())) {
        seen.add(candidate.toLowerCase());
        matches.push(candidate);
      }
    }
  }
  return matches;
}

/**
 * Clean distraction-free writing surface grounded in Output Hypothesis (Swain).
 * Strictly enforces spellCheck={false}, autoCorrect="off", autoCapitalize="off",
 * autoComplete="off" so real procedural memory gaps surface without browser spellcheck masking.
 */
export function WritingEditorSurface({
  sessionId,
  apiClient,
  promptHint,
  placeholder = "Write your response directly in English without relying on mental translation...",
  minWords = 100,
  maxWords = 250,
  initialValue = "",
  disabled = false,
  onChangeMetrics,
  onSubmitDraft,
  onTurnCompleted,
  onProceedToFeedback,
  submitLabel = "Enviar para Análise Cognitiva",
  tabAdaptation = null,
  className,
}: WritingEditorSurfaceProps) {
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [value, setValue] = useState<string>(initialValue);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [completedTurns, setCompletedTurns] = useState<readonly ProductionTurnResponse[]>([]);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Silent cognitive friction telemetry (no stressful counter exposed while typing)
  const startedAtRef = useRef<number>(Date.now());
  const firstKeyLatencyMsRef = useRef<number | null>(null);
  const editBacktrackCountRef = useRef<number>(0);
  const inDeleteBurstRef = useRef<boolean>(false);
  const lastDeleteAtRef = useRef<number>(0);

  const wordCount = countEnglishWords(value);
  const progressPct = Math.min(100, Math.round((wordCount / Math.max(minWords, 1)) * 100));
  const isInTargetBand = wordCount >= minWords && wordCount <= maxWords;
  const isOverBand = wordCount > maxWords;

  const handleKeyDown = useCallback((event: KeyboardEvent<HTMLTextAreaElement>) => {
    const now = Date.now();
    if (
      firstKeyLatencyMsRef.current === null &&
      !["Shift", "Control", "Alt", "Meta", "Tab", "CapsLock"].includes(event.key)
    ) {
      firstKeyLatencyMsRef.current = Math.max(0, now - startedAtRef.current);
    }

    if (event.key === "Backspace" || event.key === "Delete") {
      const isNewBurst =
        !inDeleteBurstRef.current || now - lastDeleteAtRef.current > DELETE_BURST_GAP_MS;
      if (isNewBurst) {
        editBacktrackCountRef.current += 1;
        inDeleteBurstRef.current = true;
      }
      lastDeleteAtRef.current = now;
    } else if (event.key.length === 1 || event.key === "Enter") {
      inDeleteBurstRef.current = false;
    }
  }, []);

  const handleChange = useCallback(
    (nextText: string) => {
      setValue(nextText);
      setSubmitError(null);

      onChangeMetrics?.({
        text: nextText,
        wordCount: countEnglishWords(nextText),
        editBacktrackCount: editBacktrackCountRef.current,
      });
    },
    [onChangeMetrics],
  );

  const handleSubmit = useCallback(async () => {
    const trimmed = value.trim();
    if (trimmed.length === 0 || disabled || isSubmitting) {
      return;
    }

    const backtracks = editBacktrackCountRef.current;
    const latencyMs =
      firstKeyLatencyMsRef.current ?? Math.max(0, Date.now() - startedAtRef.current);

    if (!sessionId) {
      onSubmitDraft?.({
        text: value,
        wordCount,
        editBacktrackCount: backtracks,
      });
      return;
    }

    setIsSubmitting(true);
    setSubmitError(null);

    try {
      const turn = await client.submitProductionTextTurn(sessionId, {
        submission_text: trimmed,
        response_latency_ms: latencyMs,
        edit_backtrack_count: backtracks,
      });

      setCompletedTurns((prev) => [...prev, turn]);
      onTurnCompleted?.(turn);
      onSubmitDraft?.({
        text: value,
        wordCount,
        editBacktrackCount: backtracks,
      });

      // Reset editor for an optional follow-up turn
      setValue("");
      editBacktrackCountRef.current = 0;
      inDeleteBurstRef.current = false;
      lastDeleteAtRef.current = 0;
      firstKeyLatencyMsRef.current = null;
      startedAtRef.current = Date.now();
    } catch (error: unknown) {
      const message =
        error instanceof ApiClientError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Não foi possível analisar sua produção escrita neste momento.";
      setSubmitError(message);
    } finally {
      setIsSubmitting(false);
    }
  }, [
    client,
    disabled,
    isSubmitting,
    onSubmitDraft,
    onTurnCompleted,
    sessionId,
    value,
    wordCount,
  ]);

  const handleConfirmNoticingSpan = useCallback(
    (spanId: string, userResponse: string): Promise<NoticingConfirmResponse> => {
      return client.confirmNoticingSpan(spanId, { user_response: userResponse });
    },
    [client],
  );

  const latestTurn =
    completedTurns.length > 0 ? completedTurns[completedTurns.length - 1] : null;
  const activePrompt = latestTurn ? latestTurn.interlocutor_followup : promptHint;
  const canSubmit =
    wordCount >= 1 &&
    (Boolean(sessionId) || Boolean(onSubmitDraft)) &&
    !disabled &&
    !isSubmitting;

  const producedTargetWords = useMemo(() => {
    const combined = `${completedTurns.map((t) => t.transcript).join(" ")} ${value}`;
    return extractProducedTargetWords(combined, tabAdaptation);
  }, [completedTurns, tabAdaptation, value]);

  const handleInsertSentenceStarter = useCallback(
    (starter: string) => {
      if (disabled || isSubmitting) {
        return;
      }
      const nextText =
        value.trim().length === 0
          ? `${starter} `
          : /\s$/.test(value)
            ? `${value}${starter} `
            : `${value} ${starter} `;
      handleChange(nextText);
      textareaRef.current?.focus();
    },
    [disabled, handleChange, isSubmitting, value],
  );

  return (
    <div className={cn("space-y-5", className)}>
      {tabAdaptation?.enabled && (
        <CognitiveAidPanel
          adaptation={tabAdaptation}
          producedTargetWords={producedTargetWords}
          onSelectSentenceStarter={handleInsertSentenceStarter}
          modality="writing"
        />
      )}

      <Card className="overflow-hidden">
        <CardHeader className="border-b border-slate-100 bg-slate-50/70 pb-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-cobalt-soft text-brand-cobalt">
                <PenLine className="h-4 w-4" aria-hidden="true" />
              </span>
              <div>
                <CardTitle className="text-base">Writing Editor</CardTitle>
                <p className="text-xs font-medium text-ink-muted">
                  Meta de produção: {minWords}–{maxWords} palavras em inglês
                </p>
              </div>
            </div>

            <Badge variant="amber" className="gap-1">
              <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Sem corretor automático</span>
            </Badge>
          </div>

          {activePrompt && (
            <p className="mt-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm font-medium text-ink-primary">
              {activePrompt}
            </p>
          )}
        </CardHeader>

        <CardContent className="space-y-3.5 pt-4">
          <label htmlFor="writing-editor-textarea" className="sr-only">
            Editor de produção escrita em inglês sem corretor ortográfico
          </label>
          <textarea
            ref={textareaRef}
            id="writing-editor-textarea"
            data-testid="writing-editor-textarea"
            value={value}
            disabled={disabled || isSubmitting}
            onKeyDown={handleKeyDown}
            onChange={(event) => handleChange(event.target.value)}
            spellCheck={false}
            autoCorrect="off"
            autoCapitalize="off"
            autoComplete="off"
            rows={8}
            placeholder={placeholder}
            className={cn(
              "w-full resize-y rounded-2xl border-2 border-slate-200 bg-white p-4 text-[15px] leading-relaxed text-ink-primary placeholder:text-slate-400",
              "focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15",
              "disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-ink-muted",
            )}
          />

          <div className="space-y-2">
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                style={{ width: `${progressPct}%` }}
                className={cn(
                  "h-full rounded-full transition-all duration-200",
                  isOverBand
                    ? "bg-brand-amber"
                    : isInTargetBand
                      ? "bg-brand-emerald"
                      : "bg-brand-cobalt",
                )}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <span
                data-testid="writing-word-count"
                className="font-semibold text-ink-secondary tabular-nums-strict"
              >
                <strong className="text-ink-primary">{wordCount}</strong> / {minWords}–
                {maxWords} palavras
              </span>

              {isInTargetBand ? (
                <span className="inline-flex items-center gap-1 font-bold text-[#2B6B00]">
                  <CheckCircle2 className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
                  Faixa ideal atingida
                </span>
              ) : isOverBand ? (
                <span className="font-bold text-[#9A5200]">
                  Acima de {maxWords} palavras — mantenha foco e concisão
                </span>
              ) : (
                <span className="font-medium text-ink-muted">
                  Meta recomendada: {minWords}–{maxWords} palavras em inglês
                </span>
              )}
            </div>
          </div>

          {submitError && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border-2 border-brand-coral/40 bg-brand-coral-soft px-3.5 py-2.5 text-xs font-semibold text-[#B91C1C]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{submitError}</span>
            </div>
          )}

          <div className="flex items-center justify-end pt-1">
            <TactileButton
              variant="cobalt"
              size="md"
              data-testid="writing-submit-button"
              isLoading={isSubmitting}
              disabled={!canSubmit}
              onClick={() => void handleSubmit()}
              rightIcon={<Send className="h-4 w-4" aria-hidden="true" />}
            >
              {submitLabel}
            </TactileButton>
          </div>
        </CardContent>
      </Card>

      {/* Post-Submission Cognitive Analysis Timeline */}
      {completedTurns.length > 0 && (
        <div data-testid="writing-turns-results" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-base font-extrabold text-ink-primary">
              Análise Cognitiva da Produção ({completedTurns.length}{" "}
              {completedTurns.length === 1 ? "turno" : "turnos"})
            </h3>
            {onProceedToFeedback && (
              <TactileButton
                variant={latestTurn?.ready_for_feedback_block ? "primary" : "outline"}
                size="sm"
                data-testid="writing-proceed-feedback-button"
                onClick={onProceedToFeedback}
                rightIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
              >
                Avançar para Bloco 3 — Feedback
              </TactileButton>
            )}
          </div>

          {completedTurns.map((turn) => (
            <Card
              key={turn.turn_id}
              data-testid={`writing-turn-card-${turn.turn_number}`}
              className="animate-pop-in"
            >
              <CardHeader className="border-b border-slate-100 pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="cobalt">Turno #{turn.turn_number}</Badge>
                    <Badge variant="emerald">
                      <Sparkles className="h-3 w-3" aria-hidden="true" />+{turn.xp_awarded} XP
                    </Badge>
                    <Badge variant="neutral" className="tabular-nums-strict">
                      {turn.word_count} palavras
                    </Badge>
                    {turn.chunks_noticed_count > 0 && (
                      <Badge variant="structural">
                        {turn.chunks_noticed_count} chunks notados
                      </Badge>
                    )}
                  </div>

                  <Badge variant="amber" className="tabular-nums-strict">
                    {turn.pending_error_nodes.length}{" "}
                    {turn.pending_error_nodes.length === 1
                      ? "pista Stage 1"
                      : "pistas Stage 1"}
                  </Badge>
                </div>
              </CardHeader>

              <CardContent className="space-y-4 pt-4">
                <NoticingTextPanel
                  title="Seu texto com Noticing Estrutural (L2-only)"
                  text={turn.transcript}
                  batch={turn.noticing_annotations}
                  onConfirmSpan={handleConfirmNoticingSpan}
                />

                {/* Fluency Metrics */}
                <div className="space-y-2 rounded-xl border border-slate-200 bg-surface-canvas p-3.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1 text-xs font-extrabold text-ink-secondary">
                      <Gauge className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
                      Métricas de Fluidez:
                    </span>
                    <Badge
                      variant={
                        turn.fluency_metrics.edit_backtrack_count >= 3 ? "amber" : "emerald"
                      }
                      className="tabular-nums-strict"
                    >
                      Backtracks: {turn.fluency_metrics.edit_backtrack_count}
                    </Badge>
                    <Badge variant="neutral" className="tabular-nums-strict">
                      Latência: {(turn.fluency_metrics.response_latency_ms / 1000).toFixed(1)}s
                    </Badge>
                  </div>
                  {turn.fluency_metrics.fluency_summary && (
                    <p className="text-xs font-medium leading-relaxed text-ink-secondary">
                      {turn.fluency_metrics.fluency_summary}
                    </p>
                  )}
                </div>

                {/* Interlocutor Follow-up */}
                <div className="rounded-xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/45 p-3.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                    <MessageSquareText className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
                    <span>Follow-up do interlocutor</span>
                  </div>
                  <p className="mt-1 text-sm font-semibold text-ink-primary">
                    &ldquo;{turn.interlocutor_followup}&rdquo;
                  </p>
                </div>

                {/* Pending Stage 1 Error Nodes — strictly NO target_correction */}
                {turn.pending_error_nodes.length > 0 && (
                  <div
                    data-testid={`writing-pending-hints-${turn.turn_number}`}
                    className="space-y-2.5 rounded-xl border-2 border-brand-amber/40 bg-brand-amber-soft/55 p-3.5"
                  >
                    <div className="flex items-center gap-1.5 text-xs font-extrabold text-[#9A5200]">
                      <Lightbulb className="h-4 w-4 text-brand-amber" aria-hidden="true" />
                      <span>
                        Pistas Stage 1 reservadas para o Bloco 3 ({turn.pending_error_nodes.length})
                      </span>
                    </div>
                    <ul className="space-y-2">
                      {turn.pending_error_nodes.map((node) => (
                        <li
                          key={node.error_node_id}
                          className="rounded-xl border border-brand-amber/30 bg-white p-3 text-xs"
                        >
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant="cobalt" data-hint-type={node.hint_type}>
                              {formatHintTypeLabel(node.hint_type)}
                            </Badge>
                            <Badge variant="neutral">
                              {formatErrorCategoryLabel(node.error_category)}
                            </Badge>
                          </div>
                          <p className="mt-1.5 font-semibold text-ink-primary">
                            {node.hint_prompt}
                          </p>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
