"use client";

import { useEffect, useMemo, useState, type FormEvent } from "react";
import { AlertCircle, CheckCircle2, Clock, Eye, Sparkles, X } from "lucide-react";
import type {
  HighlightStyle,
  NoticingAnnotationBatch,
  NoticingConfirmResponse,
  NoticingSpan,
} from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import { formatSalienceLevelL2Label } from "@/shared/lib/pedagogy-labels";
import { Badge } from "./Badge";
import { TactileButton } from "./TactileButton";

const SCHMIDT_WINDOW_SECONDS = 120;

export interface NoticingTextPanelProps {
  readonly text: string;
  readonly batch: NoticingAnnotationBatch;
  readonly onConfirmSpan?: (
    spanId: string,
    userResponse: string,
  ) => Promise<NoticingConfirmResponse>;
  readonly onActivateSpans?: () => Promise<Readonly<Record<string, number>> | undefined>;
  readonly title?: string;
  readonly className?: string;
}

type TextSegment =
  | { readonly kind: "plain"; readonly key: string; readonly value: string }
  | {
      readonly kind: "span";
      readonly key: string;
      readonly value: string;
      readonly span: NoticingSpan;
    };

function getHighlightStyleClasses(style: HighlightStyle): string {
  switch (style) {
    case "underline_dotted_bold":
      return "noticing-underline-dotted rounded px-0.5 transition-colors hover:bg-brand-amber-soft/70";
    case "pill_outline_structural":
      return "noticing-pill-structural transition-colors hover:bg-brand-cobalt/15";
    case "highlight_amber_gap":
      return "noticing-amber-gap transition-colors hover:bg-brand-amber/20";
  }
}

function buildTextSegments(
  text: string,
  spans: readonly NoticingSpan[],
): readonly TextSegment[] {
  if (spans.length === 0 || text.length === 0) {
    return [{ kind: "plain", key: "plain-0", value: text }];
  }

  const ordered = [...spans]
    .map((span) => ({
      span,
      start: Math.max(0, Math.min(span.start_char, text.length)),
      end: Math.max(0, Math.min(span.end_char, text.length)),
    }))
    .filter((entry) => entry.end > entry.start)
    .sort((a, b) => a.start - b.start || b.end - a.end);

  const segments: TextSegment[] = [];
  let cursor = 0;

  for (const entry of ordered) {
    if (entry.start < cursor) {
      continue;
    }
    if (entry.start > cursor) {
      segments.push({
        kind: "plain",
        key: `plain-${cursor}`,
        value: text.slice(cursor, entry.start),
      });
    }
    segments.push({
      kind: "span",
      key: `span-${entry.span.span_id}`,
      value: text.slice(entry.start, entry.end),
      span: entry.span,
    });
    cursor = entry.end;
  }

  if (cursor < text.length) {
    segments.push({
      kind: "plain",
      key: `plain-${cursor}`,
      value: text.slice(cursor),
    });
  }

  return segments;
}

/**
 * Schmidt Noticing Panel — renders structural highlights strictly in L2-only mode
 * (allow_direct_translation === false, <= 15% highlighted tokens) with immediate
 * 120s noticing confirmation gating FSRS entry.
 */
export function NoticingTextPanel({
  text,
  batch,
  onConfirmSpan,
  onActivateSpans,
  title = "Noticing Estrutural (L2-only)",
  className,
}: NoticingTextPanelProps) {
  const [selectedSpanId, setSelectedSpanId] = useState<string | null>(null);
  const [draftBySpanId, setDraftBySpanId] = useState<Readonly<Record<string, string>>>({});
  const [confirmedBySpanId, setConfirmedBySpanId] = useState<
    Readonly<Record<string, NoticingConfirmResponse>>
  >({});
  const [isConfirming, setIsConfirming] = useState<boolean>(false);
  const [confirmError, setConfirmError] = useState<string | null>(null);
  const [windowSecondsLeft, setWindowSecondsLeft] = useState<number>(SCHMIDT_WINDOW_SECONDS);
  const [windowSecondsBySpanId, setWindowSecondsBySpanId] = useState<
    Readonly<Record<string, number>>
  >({});

  const segments = useMemo(() => buildTextSegments(text, batch.spans), [batch.spans, text]);

  const selectedSpan = useMemo(
    () => batch.spans.find((span) => span.span_id === selectedSpanId) ?? null,
    [batch.spans, selectedSpanId],
  );

  const allConfirmed =
    batch.spans.length > 0 &&
    batch.spans.every((span) => Boolean(confirmedBySpanId[span.span_id]));

  // Activate unstarted scenario spans and sync remaining 120s window on Block 2 presentation.
  useEffect(() => {
    setWindowSecondsLeft(SCHMIDT_WINDOW_SECONDS);
    setWindowSecondsBySpanId({});
    setSelectedSpanId(null);
    setConfirmError(null);

    if (batch.spans.length === 0 || !onActivateSpans) {
      return;
    }

    let cancelled = false;
    void onActivateSpans()
      .then((serverRemaining) => {
        if (cancelled || !serverRemaining) {
          return;
        }
        setWindowSecondsBySpanId(serverRemaining);
        const batchValues = batch.spans
          .map((span) => serverRemaining[span.span_id])
          .filter((secs): secs is number => typeof secs === "number");
        if (batchValues.length > 0) {
          setWindowSecondsLeft(Math.max(0, Math.min(...batchValues)));
        }
      })
      .catch(() => undefined);

    return () => {
      cancelled = true;
    };
  }, [batch, onActivateSpans]);

  useEffect(() => {
    if (batch.spans.length === 0 || allConfirmed) {
      return;
    }
    const timer = window.setInterval(() => {
      setWindowSecondsLeft((prev) => Math.max(0, prev - 1));
      setWindowSecondsBySpanId((prev) => {
        const entries = Object.entries(prev);
        if (entries.length === 0) {
          return prev;
        }
        const next: Record<string, number> = {};
        for (const [id, secs] of entries) {
          next[id] = Math.max(0, secs - 1);
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [allConfirmed, batch.spans.length]);

  const handleToggleSpan = (spanId: string) => {
    setConfirmError(null);
    setSelectedSpanId((prev) => (prev === spanId ? null : spanId));
  };

  const handleConfirmSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!selectedSpan || !onConfirmSpan || isConfirming) {
      return;
    }
    const userResponse = (draftBySpanId[selectedSpan.span_id] ?? "").trim();
    if (userResponse.length < 2) {
      setConfirmError("Write at least 2 characters in English (L2) to confirm noticing.");
      return;
    }

    setIsConfirming(true);
    setConfirmError(null);
    try {
      const confirmation = await onConfirmSpan(selectedSpan.span_id, userResponse);
      setConfirmedBySpanId((prev) => ({
        ...prev,
        [selectedSpan.span_id]: confirmation,
      }));
    } catch (error: unknown) {
      const message =
        error instanceof Error
          ? error.message
          : "Não foi possível confirmar o Noticing neste momento.";
      setConfirmError(message);
    } finally {
      setIsConfirming(false);
    }
  };

  const selectedConfirmation = selectedSpan
    ? confirmedBySpanId[selectedSpan.span_id] ?? null
    : null;
  const selectedDraft = selectedSpan ? (draftBySpanId[selectedSpan.span_id] ?? "") : "";
  const activeSpanWindowLeft =
    (selectedSpan ? windowSecondsBySpanId[selectedSpan.span_id] : undefined) ??
    windowSecondsLeft;
  const isSelectedWindowExpired =
    Boolean(selectedSpan?.requires_noticing_check) &&
    !selectedConfirmation &&
    activeSpanWindowLeft <= 0;

  return (
    <div
      data-testid="noticing-text-panel"
      className={cn(
        "space-y-3 rounded-2xl border-2 border-slate-200 bg-white p-4",
        className,
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Eye className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
          <span className="font-display text-xs font-extrabold uppercase tracking-wider text-ink-secondary">
            {title}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {batch.spans.length > 0 && !allConfirmed && onConfirmSpan && (
            <Badge
              variant={windowSecondsLeft > 0 ? "amber" : "neutral"}
              data-testid="noticing-window-badge"
              className="tabular-nums-strict"
            >
              <Clock className="h-3 w-3" aria-hidden="true" />
              {windowSecondsLeft > 0 ? `Janela ${windowSecondsLeft}s` : "Janela 120s encerrada"}
            </Badge>
          )}
          <Badge variant="cobalt" className="tabular-nums-strict">
            {batch.spans.length} {batch.spans.length === 1 ? "destaque" : "destaques"} · &le;{" "}
            {batch.max_highlighted_token_pct}%
          </Badge>
          <Badge variant="neutral">L2-only · Sem tradução</Badge>
        </div>
      </div>

      <p
        data-testid="noticing-annotated-text"
        className="text-[15px] leading-8 text-ink-primary"
      >
        {segments.map((segment) => {
          if (segment.kind === "plain") {
            return <span key={segment.key}>{segment.value}</span>;
          }

          const { span } = segment;
          const isSelected = selectedSpanId === span.span_id;
          const isConfirmed = Boolean(confirmedBySpanId[span.span_id]);

          return (
            <button
              key={segment.key}
              type="button"
              data-testid={`noticing-span-${span.span_id}`}
              data-highlight-style={span.highlight_style}
              data-salience-level={span.salience_level}
              aria-expanded={isSelected}
              aria-pressed={isSelected}
              title={span.structural_tag}
              onClick={() => handleToggleSpan(span.span_id)}
              className={cn(
                "mx-0.5 inline cursor-pointer align-baseline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-1",
                getHighlightStyleClasses(span.highlight_style),
                isSelected && "ring-2 ring-brand-cobalt ring-offset-1",
                isConfirmed && "ring-2 ring-brand-emerald/60",
              )}
            >
              <span>{segment.value}</span>
              {isConfirmed && (
                <CheckCircle2
                  className="ml-1 inline h-3.5 w-3.5 text-brand-emerald align-text-bottom"
                  aria-label="Notado"
                />
              )}
            </button>
          );
        })}
      </p>

      {batch.spans.length > 0 && !selectedSpan && (
        <p className="text-xs font-medium text-ink-muted">
          Clique em um trecho destacado para inspecionar a estrutura em L2 e confirmar o Noticing.
        </p>
      )}

      {selectedSpan && (
        <div
          data-testid="noticing-detail-card"
          className="animate-pop-in space-y-3 rounded-2xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/40 p-3.5"
        >
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-display text-sm font-extrabold text-ink-primary">
                &ldquo;{selectedSpan.surface_text}&rdquo;
              </span>
              <Badge variant="structural" data-testid="noticing-structural-tag">
                {selectedSpan.structural_tag}
              </Badge>
              <Badge variant="neutral">
                {formatSalienceLevelL2Label(selectedSpan.salience_level)}
              </Badge>
            </div>

            <div className="flex items-center gap-2">
              {!selectedConfirmation && selectedSpan.requires_noticing_check && (
                <span className="inline-flex items-center gap-1 rounded-full border border-brand-amber/40 bg-brand-amber-soft px-2 py-0.5 text-[11px] font-bold text-[#9A5200] tabular-nums-strict">
                  <Clock className="h-3 w-3 text-brand-amber" aria-hidden="true" />
                  <span>{activeSpanWindowLeft}s</span>
                </span>
              )}
              <button
                type="button"
                onClick={() => setSelectedSpanId(null)}
                aria-label="Fechar inspeção estrutural"
                className="inline-flex h-6 w-6 items-center justify-center rounded-lg text-ink-muted hover:bg-white hover:text-ink-primary"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          </div>

          {selectedSpan.contrastive_l2_pair && (
            <div
              data-testid="noticing-contrastive-pair"
              className="rounded-xl border border-brand-cobalt/25 bg-white px-3 py-2 text-xs"
            >
              <span className="font-bold uppercase tracking-wider text-[#0369A1]">
                Contrastive L2:{" "}
              </span>
              <span className="font-mono font-semibold text-ink-primary">
                {selectedSpan.contrastive_l2_pair}
              </span>
            </div>
          )}

          {selectedConfirmation ? (
            <div
              data-testid="noticing-confirmed-badge"
              className="flex flex-wrap items-center justify-between gap-2 rounded-xl border-2 border-brand-emerald/45 bg-brand-emerald-soft px-3.5 py-2.5"
            >
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
                <Badge variant="emerald">
                  {selectedConfirmation.fsrs_eligible
                    ? "Notado · FSRS ativo"
                    : "Notado · Confirmado"}
                </Badge>
              </div>
              <span className="text-xs font-semibold text-[#2B6B00]">
                Attention registered in L2 memory
              </span>
            </div>
          ) : selectedSpan.requires_noticing_check && onConfirmSpan ? (
            <form onSubmit={handleConfirmSubmit} className="space-y-2">
              <label
                htmlFor={`noticing-confirm-${selectedSpan.span_id}`}
                className="block text-xs font-extrabold text-ink-primary"
              >
                Schmidt Noticing Check (L2): distinguish or apply this form in English
              </label>
              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  id={`noticing-confirm-${selectedSpan.span_id}`}
                  data-testid="noticing-confirm-input"
                  type="text"
                  spellCheck={false}
                  autoCorrect="off"
                  autoCapitalize="off"
                  autoComplete="off"
                  disabled={isConfirming || isSelectedWindowExpired}
                  value={selectedDraft}
                  onChange={(event) => {
                    const nextVal = event.target.value;
                    setDraftBySpanId((prev) => ({
                      ...prev,
                      [selectedSpan.span_id]: nextVal,
                    }));
                    setConfirmError(null);
                  }}
                  placeholder="Type a short English (L2) example or distinction..."
                  className="flex-1 rounded-xl border-2 border-slate-200 bg-white px-3 py-2 text-xs font-medium text-ink-primary placeholder:text-slate-400 focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15 disabled:bg-slate-100 disabled:text-ink-muted"
                />
                <TactileButton
                  type="submit"
                  variant="primary"
                  size="sm"
                  data-testid="noticing-confirm-button"
                  isLoading={isConfirming}
                  disabled={selectedDraft.trim().length < 2 || isSelectedWindowExpired}
                >
                  Confirmar Noticing
                </TactileButton>
              </div>

              {isSelectedWindowExpired && !confirmError && (
                <div
                  role="status"
                  data-testid="noticing-window-expired-hint"
                  className="flex items-center gap-1.5 rounded-xl border border-brand-amber/50 bg-brand-amber-soft px-3 py-2 text-xs font-semibold text-[#9A5200]"
                >
                  <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>
                    Janela de 120s encerrada (memória imediata de Schmidt). Envie um novo turno para confirmar novos destaques.
                  </span>
                </div>
              )}

              {confirmError && (
                <div
                  role="alert"
                  className="flex items-center gap-1.5 rounded-xl border border-brand-coral/40 bg-brand-coral-soft px-3 py-2 text-xs font-semibold text-[#B91C1C]"
                >
                  <AlertCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                  <span>{confirmError}</span>
                </div>
              )}
            </form>
          ) : (
            <p className="text-xs font-semibold text-ink-secondary">
              Structural pattern noticed in context (L2-only).
            </p>
          )}
        </div>
      )}
    </div>
  );
}
