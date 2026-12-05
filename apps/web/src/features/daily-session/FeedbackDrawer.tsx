"use client";

import { useCallback, useRef, useState, type KeyboardEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Eye,
  HeartHandshake,
  Lightbulb,
  Mic,
  Send,
  ShieldCheck,
  Sparkles,
  Upload,
} from "lucide-react";
import { ApiClientError, createApiClient, type ApiClientPort } from "@/shared/api/client";
import {
  isReformulationVerifiedResponse,
  isStage1PromptResponse,
  isStage2RecastResponse,
  type FeedbackTurnResponse,
  type Modality,
} from "@/shared/api/contracts";
import {
  formatErrorCategoryLabel,
  formatHintTypeLabel,
} from "@/shared/lib/pedagogy-labels";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent } from "@/shared/ui/Card";
import { TactileButton } from "@/shared/ui/TactileButton";

export interface FeedbackDrawerProps {
  readonly items: readonly FeedbackTurnResponse[];
  readonly modality: Modality;
  readonly apiClient?: ApiClientPort;
  readonly onItemUpdated: (updated: FeedbackTurnResponse) => void;
}

const DELETE_BURST_GAP_MS = 900;

export function FeedbackDrawer({
  items,
  modality,
  apiClient,
  onItemUpdated,
}: FeedbackDrawerProps) {
  const client = apiClient ?? createApiClient();

  const [drafts, setDrafts] = useState<Readonly<Record<string, string>>>({});
  const [audioFiles, setAudioFiles] = useState<Readonly<Record<string, File | null>>>({});
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [errorsById, setErrorsById] = useState<Readonly<Record<string, string>>>({});
  const [revealConfirmId, setRevealConfirmId] = useState<string | null>(null);

  const handleExplicitReveal = useCallback(
    async (errorNodeId: string) => {
      setSubmittingId(errorNodeId);
      setErrorsById((prev) => ({ ...prev, [errorNodeId]: "" }));
      try {
        const revealed = await client.requestExplicitReveal(errorNodeId);
        onItemUpdated(revealed);
        setDrafts((prev) => ({ ...prev, [errorNodeId]: "" }));
        shownAtByIdRef.current[errorNodeId] = Date.now();
        firstKeyLatencyByIdRef.current[errorNodeId] = null;
        backtrackCountByIdRef.current[errorNodeId] = 0;
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível mostrar a resposta agora.";
        setErrorsById((prev) => ({ ...prev, [errorNodeId]: message }));
      } finally {
        setSubmittingId(null);
        setRevealConfirmId(null);
      }
    },
    [client, onItemUpdated],
  );

  const shownAtByIdRef = useRef<Record<string, number>>({});
  const firstKeyLatencyByIdRef = useRef<Record<string, number | null>>({});
  const backtrackCountByIdRef = useRef<Record<string, number>>({});
  const inDeleteBurstByIdRef = useRef<Record<string, boolean>>({});
  const lastDeleteAtByIdRef = useRef<Record<string, number>>({});

  const ensureShownTimestamp = (errorNodeId: string): number => {
    if (shownAtByIdRef.current[errorNodeId] === undefined) {
      shownAtByIdRef.current[errorNodeId] = Date.now();
    }
    return shownAtByIdRef.current[errorNodeId];
  };

  const handleKeyDown = useCallback(
    (errorNodeId: string, event: KeyboardEvent<HTMLTextAreaElement>) => {
      const shownAt = ensureShownTimestamp(errorNodeId);
      const now = Date.now();
      if (
        firstKeyLatencyByIdRef.current[errorNodeId] === undefined &&
        !["Shift", "Control", "Alt", "Meta", "Tab", "CapsLock"].includes(event.key)
      ) {
        firstKeyLatencyByIdRef.current[errorNodeId] = Math.max(0, now - shownAt);
      }

      if (event.key === "Backspace" || event.key === "Delete") {
        const lastDel = lastDeleteAtByIdRef.current[errorNodeId] ?? 0;
        const isNewBurst =
          !inDeleteBurstByIdRef.current[errorNodeId] || now - lastDel > DELETE_BURST_GAP_MS;
        if (isNewBurst) {
          backtrackCountByIdRef.current[errorNodeId] =
            (backtrackCountByIdRef.current[errorNodeId] ?? 0) + 1;
          inDeleteBurstByIdRef.current[errorNodeId] = true;
        }
        lastDeleteAtByIdRef.current[errorNodeId] = now;
      } else if (event.key.length === 1 || event.key === "Enter") {
        inDeleteBurstByIdRef.current[errorNodeId] = false;
      }
    },
    [],
  );

  const handleSubmitText = useCallback(
    async (item: FeedbackTurnResponse) => {
      if (isReformulationVerifiedResponse(item)) {
        return;
      }
      const wasStage1 = isStage1PromptResponse(item);
      const errorNodeId = item.error_node_id;
      const draft = (drafts[errorNodeId] ?? "").trim();
      if (!draft) {
        setErrorsById((prev) => ({
          ...prev,
          [errorNodeId]: "Escreva sua tentativa de reformulação em inglês antes de enviar.",
        }));
        return;
      }

      const shownAt = ensureShownTimestamp(errorNodeId);
      const latencyMs =
        firstKeyLatencyByIdRef.current[errorNodeId] ?? Math.max(0, Date.now() - shownAt);
      const backtracks = backtrackCountByIdRef.current[errorNodeId] ?? 0;

      setSubmittingId(errorNodeId);
      setErrorsById((prev) => ({ ...prev, [errorNodeId]: "" }));

      try {
        const updated = await client.submitFeedbackAttempt(errorNodeId, {
          submission: draft,
          modality,
          response_latency_ms: latencyMs,
          hesitation_ratio: 0.0,
          edit_backtrack_count: backtracks,
        });

        onItemUpdated(updated);
        if (isStage1PromptResponse(updated)) {
          // v2: a new, more explicit hint round — keep the draft so the learner can adjust it.
          setErrorsById((prev) => ({
            ...prev,
            [errorNodeId]: updated.feedback_note?.trim() || "Ainda não foi. Veja a nova pista.",
          }));
        }
        if (isStage2RecastResponse(updated)) {
          if (wasStage1) {
            // Clear Stage 1 draft only when entering Stage 2 so retries preserve learner text
            setDrafts((prev) => ({ ...prev, [errorNodeId]: "" }));
          }
          shownAtByIdRef.current[errorNodeId] = Date.now();
          firstKeyLatencyByIdRef.current[errorNodeId] = null;
          backtrackCountByIdRef.current[errorNodeId] = 0;
          if (!wasStage1 || updated.attempt_count > 2) {
            setErrorsById((prev) => ({
              ...prev,
              [errorNodeId]:
                updated.feedback_note?.trim() ||
                "A frase ainda ficou muito próxima do exemplo corrigido ou não aplicou a estrutura. Crie uma frase original inédita (>= 5 palavras).",
            }));
          }
        }
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível validar sua tentativa.";
        setErrorsById((prev) => ({ ...prev, [errorNodeId]: message }));
      } finally {
        setSubmittingId(null);
      }
    },
    [client, drafts, modality, onItemUpdated],
  );

  const handleSubmitAudio = useCallback(
    async (item: FeedbackTurnResponse) => {
      if (isReformulationVerifiedResponse(item)) {
        return;
      }
      const wasStage1 = isStage1PromptResponse(item);
      const errorNodeId = item.error_node_id;
      const file = audioFiles[errorNodeId];
      if (!file) {
        return;
      }
      const shownAt = ensureShownTimestamp(errorNodeId);
      const latencyMs = Math.max(0, Date.now() - shownAt);

      const formData = new FormData();
      formData.append("audio", file, file.name);
      formData.append("response_latency_ms", String(latencyMs));

      setSubmittingId(errorNodeId);
      setErrorsById((prev) => ({ ...prev, [errorNodeId]: "" }));
      try {
        const updated = await client.submitFeedbackAudioAttempt(errorNodeId, formData);
        onItemUpdated(updated);
        setAudioFiles((prev) => ({ ...prev, [errorNodeId]: null }));
        if (isStage2RecastResponse(updated) && (!wasStage1 || updated.attempt_count > 2)) {
          setErrorsById((prev) => ({
            ...prev,
            [errorNodeId]:
              updated.feedback_note?.trim() ||
              "A frase falada ainda ficou muito próxima do exemplo corrigido ou não aplicou a estrutura. Tente outra frase original (>= 5 palavras).",
          }));
        }
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Erro ao enviar áudio corretivo.";
        setErrorsById((prev) => ({ ...prev, [errorNodeId]: message }));
      } finally {
        setSubmittingId(null);
      }
    },
    [audioFiles, client, onItemUpdated],
  );

  if (items.length === 0) {
    return (
      <Card data-testid="feedback-empty-card">
        <CardContent className="flex items-start gap-3 p-5">
          <CheckCircle2
            className="mt-0.5 h-5 w-5 shrink-0 text-brand-emerald"
            aria-hidden="true"
          />
          <div className="space-y-1">
            <p className="font-display text-sm font-extrabold text-ink-primary">
              Nenhuma pista pendente nesta sessão
            </p>
            <p className="text-xs leading-relaxed text-ink-secondary">
              Você pode concluir a sessão agora para registrar seu resumo episódico e ver seu diagnóstico diário.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <div data-testid="feedback-drawer-list" className="space-y-4">
      {items.map((item) => {
        const nodeId = item.error_node_id;
        const isBusy = submittingId === nodeId;
        const itemError = errorsById[nodeId];

        if (isReformulationVerifiedResponse(item)) {
          return (
            <Card
              key={nodeId}
              accent="emerald"
              data-testid={`feedback-item-verified-${nodeId}`}
              className="animate-pop-in"
            >
              <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4 sm:p-5">
                <div className="flex items-start gap-3">
                  <CheckCircle2
                    className="mt-0.5 h-5 w-5 shrink-0 text-brand-emerald"
                    aria-hidden="true"
                  />
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-display text-sm font-extrabold text-[#2B6B00]">
                        {item.self_repaired
                          ? "Você se corrigiu com a pista!"
                          : "Frase original validada!"}
                      </span>
                      <Badge variant="emerald">
                        {item.self_repaired ? "FSRS Hard (+25 XP)" : "FSRS Again (Consolidando)"}
                      </Badge>
                    </div>
                    <p className="text-xs text-ink-secondary">
                      Este erro agora está em consolidação: ele volta em revisões nos
                      próximos dias até ficar firme.
                    </p>
                  </div>
                </div>
                <Badge variant="emerald">
                  <Sparkles className="h-3 w-3" aria-hidden="true" />
                  Verificado
                </Badge>
              </CardContent>
            </Card>
          );
        }

        const isStage1 = isStage1PromptResponse(item);
        const isStage2 = isStage2RecastResponse(item);
        const draftValue = drafts[nodeId] ?? "";
        const selectedFile = audioFiles[nodeId] ?? null;

        return (
          <Card
            key={nodeId}
            accent={isStage2 ? "cobalt" : "amber"}
            data-testid={`feedback-item-${isStage2 ? "stage2" : "stage1"}-${nodeId}`}
          >
            <CardContent className="space-y-3.5 p-4 sm:p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={isStage2 ? "cobalt" : "amber"}>
                    {isStage2
                      ? `Forma natural · tentativa ${item.attempt_count}`
                      : `Pista ${item.hint_round ?? 1} de ${item.max_hint_rounds ?? 2}`}
                  </Badge>
                  {isStage1 && (
                    <Badge variant="cobalt" data-hint-type={item.hint_type}>
                      {formatHintTypeLabel(item.hint_type)}
                    </Badge>
                  )}
                  <Badge variant="neutral">
                    {formatErrorCategoryLabel(item.error_category)}
                  </Badge>
                </div>
              </div>

              <div className="rounded-xl border border-brand-amber/35 bg-white p-3">
                <p className="text-[11px] font-extrabold uppercase tracking-wider text-ink-muted">
                  Trecho original sinalizado
                </p>
                <p className="mt-1 text-sm font-semibold text-ink-primary">
                  <span className="noticing-amber-gap">{item.original_span}</span>
                </p>
              </div>

              {isStage1 && (
                <div className="rounded-xl border border-brand-cobalt/30 bg-white p-3.5">
                  <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                    <Lightbulb
                      className="h-3.5 w-3.5 text-brand-amber"
                      aria-hidden="true"
                    />
                    <span>Pista de Autocorreção (resposta oculta)</span>
                  </div>
                  <p
                    data-testid={`feedback-hint-prompt-${nodeId}`}
                    className="mt-1 text-sm font-semibold leading-relaxed text-ink-primary"
                  >
                    {item.hint_prompt}
                  </p>
                  {revealConfirmId === nodeId ? (
                    <div
                      role="alertdialog"
                      data-testid={`feedback-reveal-warning-${nodeId}`}
                      className="mt-3 space-y-2 rounded-xl border border-brand-amber/45 bg-brand-amber-soft/60 p-3 text-xs font-semibold text-ink-primary"
                    >
                      <p>
                        Tentar sozinho com a pista costuma fixar melhor. Quer mesmo ver a
                        resposta agora? Depois você ainda cria uma frase sua com ela.
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <TactileButton
                          variant="cobalt"
                          size="sm"
                          isLoading={isBusy}
                          data-testid={`feedback-reveal-confirm-${nodeId}`}
                          onClick={() => void handleExplicitReveal(nodeId)}
                        >
                          Sim, mostrar a resposta
                        </TactileButton>
                        <TactileButton
                          variant="outline"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => setRevealConfirmId(null)}
                        >
                          Vou tentar mais
                        </TactileButton>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      disabled={isBusy}
                      data-testid={`feedback-reveal-${nodeId}`}
                      onClick={() => setRevealConfirmId(nodeId)}
                      className="mt-2 inline-flex items-center gap-1 text-[11px] font-bold text-ink-muted underline-offset-2 hover:underline disabled:opacity-50"
                    >
                      <Eye className="h-3.5 w-3.5" aria-hidden="true" />
                      Prefiro ver a resposta
                    </button>
                  )}
                </div>
              )}

              {isStage2 && (
                <div
                  data-testid={`feedback-recast-box-${nodeId}`}
                  className="space-y-2.5 rounded-xl border-2 border-brand-cobalt/40 bg-white p-4"
                >
                  <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
                    <ShieldCheck className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
                    <span>Forma Natural (Recast)</span>
                  </div>
                  <p
                    data-testid={`feedback-target-correction-${nodeId}`}
                    className="font-display text-base font-extrabold text-[#2B6B00]"
                  >
                    {item.target_correction}
                  </p>
                  <p className="text-xs leading-relaxed text-ink-secondary">
                    {item.contrastive_explanation}
                  </p>
                  {item.explicit_choice_warning && (
                    <p
                      data-testid={`feedback-explicit-warning-${nodeId}`}
                      className="rounded-lg bg-brand-amber-soft/60 px-2.5 py-1.5 text-[11px] font-semibold text-ink-primary"
                    >
                      {item.explicit_choice_warning}
                    </p>
                  )}
                </div>
              )}

              {item.supportive_note_pt && (
                <div
                  data-testid={`feedback-supportive-note-${nodeId}`}
                  className="flex items-start gap-2 rounded-xl border border-brand-emerald/40 bg-brand-emerald-soft/55 px-3.5 py-2.5 text-xs font-semibold text-[#2B6B00]"
                >
                  <HeartHandshake
                    className="mt-0.5 h-4 w-4 shrink-0 text-brand-emerald"
                    aria-hidden="true"
                  />
                  <span>{item.supportive_note_pt}</span>
                </div>
              )}

              {item.word_bank_cues && item.word_bank_cues.length > 0 && (
                <div
                  data-testid={`feedback-word-bank-${nodeId}`}
                  className="space-y-1.5 rounded-xl border border-brand-cobalt/30 bg-brand-cobalt-soft/45 p-3"
                >
                  <p className="text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                    Inícios de frase de apoio (clique para inserir no campo)
                  </p>
                  <div className="flex flex-wrap gap-1.5">
                    {item.word_bank_cues.map((cue, idx) => (
                      <button
                        key={`${cue}-${idx}`}
                        type="button"
                        disabled={isBusy}
                        data-testid={`feedback-word-cue-${nodeId}-${idx}`}
                        onClick={() => {
                          const currentDraft = drafts[nodeId] ?? "";
                          const nextDraft =
                            currentDraft.trim().length === 0
                              ? `${cue} `
                              : /\s$/.test(currentDraft)
                                ? `${currentDraft}${cue} `
                                : `${currentDraft} ${cue} `;
                          setDrafts((prev) => ({ ...prev, [nodeId]: nextDraft }));
                          setErrorsById((prev) => ({ ...prev, [nodeId]: "" }));
                        }}
                        className="rounded-lg border border-brand-cobalt/40 bg-white px-2.5 py-1 text-xs font-bold text-[#0369A1] transition-colors hover:bg-brand-cobalt-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt disabled:opacity-50"
                      >
                        {cue}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="space-y-2">
                <label
                  htmlFor={`feedback-input-${nodeId}`}
                  className="block text-xs font-extrabold text-ink-primary"
                >
                  {isStage2
                    ? "Obrigatório: crie uma frase ORIGINAL inédita (>= 5 palavras) aplicando esta estrutura:"
                    : "Reescreva ou reformule corrigindo a lacuna acima:"}
                </label>
                <textarea
                  id={`feedback-input-${nodeId}`}
                  data-testid={`feedback-attempt-textarea-${nodeId}`}
                  rows={2}
                  spellCheck={false}
                  autoCorrect="off"
                  autoCapitalize="off"
                  autoComplete="off"
                  disabled={isBusy}
                  value={draftValue}
                  onKeyDown={(evt) => handleKeyDown(nodeId, evt)}
                  onChange={(evt) => {
                    const nextVal = evt.target.value;
                    setDrafts((prev) => ({ ...prev, [nodeId]: nextVal }));
                    setErrorsById((prev) => ({ ...prev, [nodeId]: "" }));
                  }}
                  placeholder={
                    isStage2
                      ? "Write a brand new original sentence (avoid copying the example)..."
                      : "Type your corrected version in English..."
                  }
                  className="w-full rounded-xl border-2 border-slate-200 bg-white p-3 text-sm font-medium text-ink-primary placeholder:text-slate-400 focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15 disabled:bg-slate-50"
                />
              </div>

              {itemError && (
                <div
                  role="alert"
                  data-testid={`feedback-error-${nodeId}`}
                  className="flex items-center gap-2 rounded-xl border-2 border-brand-coral/40 bg-brand-coral-soft px-3.5 py-2 text-xs font-semibold text-[#B91C1C]"
                >
                  <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{itemError}</span>
                </div>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3">
                {modality === "speaking" ? (
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-ink-secondary hover:border-slate-300">
                      <Mic className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
                      <span>
                        {selectedFile ? selectedFile.name : "Ou enviar áudio (.webm/.wav)"}
                      </span>
                      <input
                        type="file"
                        accept="audio/webm,audio/wav,audio/*"
                        className="sr-only"
                        onChange={(evt) => {
                          const f = evt.target.files?.[0] ?? null;
                          setAudioFiles((prev) => ({ ...prev, [nodeId]: f }));
                        }}
                      />
                    </label>
                    {selectedFile && (
                      <TactileButton
                        variant="cobalt"
                        size="sm"
                        isLoading={isBusy}
                        onClick={() => void handleSubmitAudio(item)}
                        leftIcon={<Upload className="h-3.5 w-3.5" aria-hidden="true" />}
                      >
                        Enviar áudio
                      </TactileButton>
                    )}
                  </div>
                ) : (
                  <span className="text-[11px] font-semibold text-ink-muted">
                    {isStage2
                      ? "Cópia literal é bloqueada pelo motor pedagógico."
                      : "Corrigir sozinho com a pista fixa melhor na memória."}
                  </span>
                )}

                <TactileButton
                  variant="primary"
                  size="md"
                  data-testid={`feedback-submit-${nodeId}`}
                  isLoading={isBusy}
                  disabled={!draftValue.trim() || isBusy}
                  onClick={() => void handleSubmitText(item)}
                  rightIcon={<Send className="h-4 w-4" aria-hidden="true" />}
                >
                  {isStage2 ? "Verificar frase original" : "Enviar tentativa"}
                </TactileButton>
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
