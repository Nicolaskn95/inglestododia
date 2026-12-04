"use client";

import { Clock, Pause, Play, Sparkles, X } from "lucide-react";
import type { SessionBlockId, TimeAllocation } from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";

export interface SegmentedSessionBarProps {
  readonly allocation: TimeAllocation;
  readonly mode?: "preview" | "live";
  readonly activeBlock?: SessionBlockId;
  /** 0 to 100 completion percentage inside the active block */
  readonly activeBlockProgressPct?: number;
  readonly remainingSeconds?: number;
  readonly isTimerPaused?: boolean;
  readonly calmProgressMode?: boolean;
  readonly onToggleTimer?: () => void;
  readonly onExit?: () => void;
  readonly className?: string;
}

interface SegmentDescriptor {
  readonly id: SessionBlockId;
  readonly label: string;
  readonly shortLabel: string;
  readonly pct: 20 | 60;
  readonly seconds: number;
  readonly flexStyle: { flexGrow: number; flexBasis: number };
  readonly previewBarColor: string;
  readonly dotColor: string;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function formatMinuteTag(seconds: number): string {
  const mins = Math.round(seconds / 60);
  return `${mins} min`;
}

function getBlockOrder(block: SessionBlockId): number {
  switch (block) {
    case "warmup":
      return 0;
    case "production":
      return 1;
    case "feedback":
      return 2;
  }
}

export function SegmentedSessionBar({
  allocation,
  mode = "preview",
  activeBlock = "warmup",
  activeBlockProgressPct = 0,
  remainingSeconds,
  isTimerPaused = false,
  calmProgressMode = false,
  onToggleTimer,
  onExit,
  className,
}: SegmentedSessionBarProps) {
  const clampedBlockPct = Math.min(100, Math.max(0, activeBlockProgressPct));
  const activeOrder = getBlockOrder(activeBlock);

  const segments: readonly SegmentDescriptor[] = [
    {
      id: "warmup",
      label: "Aquecimento FSRS",
      shortLabel: "Aquecimento",
      pct: allocation.warmup_pct,
      seconds: allocation.warmup_seconds,
      flexStyle: { flexGrow: allocation.warmup_pct, flexBasis: 0 },
      previewBarColor: "bg-brand-amber",
      dotColor: "bg-brand-amber",
    },
    {
      id: "production",
      label: "Produção Ativa",
      shortLabel: "Produção",
      pct: allocation.production_pct,
      seconds: allocation.production_seconds,
      flexStyle: { flexGrow: allocation.production_pct, flexBasis: 0 },
      previewBarColor: "bg-brand-cobalt",
      dotColor: "bg-brand-cobalt",
    },
    {
      id: "feedback",
      label: "Feedback Corretivo",
      shortLabel: "Feedback",
      pct: allocation.feedback_pct,
      seconds: allocation.feedback_seconds,
      flexStyle: { flexGrow: allocation.feedback_pct, flexBasis: 0 },
      previewBarColor: "bg-brand-emerald",
      dotColor: "bg-brand-emerald",
    },
  ];

  const overallPct =
    mode === "preview"
      ? 100
      : Math.round(
          segments.reduce((acc, seg) => {
            const segOrder = getBlockOrder(seg.id);
            if (segOrder < activeOrder) {
              return acc + seg.pct;
            }
            if (segOrder === activeOrder) {
              return acc + (seg.pct * clampedBlockPct) / 100;
            }
            return acc;
          }, 0),
        );

  const timerDisplay =
    remainingSeconds !== undefined
      ? formatClock(remainingSeconds)
      : `${allocation.duration_minutes}:00`;

  return (
    <div
      data-testid="segmented-session-bar"
      className={cn("w-full space-y-2.5", className)}
    >
      <div className="flex items-center gap-3">
        {mode === "live" && onExit && (
          <button
            type="button"
            onClick={onExit}
            aria-label="Sair da sessão e voltar ao início"
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border-2 border-slate-200 bg-white text-ink-muted transition-colors hover:border-slate-300 hover:bg-slate-50 hover:text-ink-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}

        <div
          role="progressbar"
          aria-label={`Progresso da sessão (${allocation.warmup_pct}% aquecimento, ${allocation.production_pct}% produção, ${allocation.feedback_pct}% feedback)`}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={overallPct}
          className="flex flex-1 items-center gap-1.5"
        >
          {segments.map((seg) => {
            const segOrder = getBlockOrder(seg.id);
            const isCompleted = mode === "live" && segOrder < activeOrder;
            const isActive = mode === "live" && segOrder === activeOrder;

            const fillWidthPct =
              mode === "preview"
                ? 100
                : isCompleted
                  ? 100
                  : isActive
                    ? Math.max(8, clampedBlockPct)
                    : 0;

            const fillColor =
              mode === "preview"
                ? seg.previewBarColor
                : isCompleted
                  ? "bg-brand-emerald"
                  : isActive
                    ? "bg-brand-emerald"
                    : "bg-transparent";

            return (
              <div
                key={seg.id}
                data-testid={`segment-${seg.id}`}
                data-proportion={seg.pct}
                style={seg.flexStyle}
                className={cn(
                  "relative h-3.5 overflow-hidden rounded-full bg-slate-200/90 transition-all",
                  isActive && "ring-2 ring-brand-emerald/30 ring-offset-1",
                )}
              >
                <div
                  style={{ width: `${fillWidthPct}%` }}
                  className={cn(
                    "relative h-full rounded-full transition-all duration-300 ease-out",
                    fillColor,
                  )}
                >
                  {fillWidthPct > 0 && (
                    <span
                      aria-hidden="true"
                      className="pointer-events-none absolute inset-x-2 top-0.5 h-1 rounded-full bg-white/35"
                    />
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {calmProgressMode ? (
          <div
            data-testid="calm-progress-indicator"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full border-2 border-brand-emerald/45 bg-brand-emerald-soft px-3 py-1 text-xs font-extrabold text-[#2B6B00] tabular-nums-strict"
          >
            <Sparkles className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
            <span>Ritmo calmo · {overallPct}%</span>
          </div>
        ) : (
          <div
            data-testid="session-timer-pill"
            className="inline-flex shrink-0 items-center gap-1.5 rounded-full border-2 border-slate-200 bg-white px-3 py-1 text-xs font-extrabold text-ink-primary tabular-nums-strict"
          >
            <Clock className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
            <span>{timerDisplay}</span>
            {mode === "live" && onToggleTimer && (
              <button
                type="button"
                onClick={onToggleTimer}
                aria-label={isTimerPaused ? "Retomar cronômetro" : "Pausar cronômetro"}
                className="ml-0.5 inline-flex h-5 w-5 items-center justify-center rounded-full bg-slate-100 text-ink-secondary hover:bg-slate-200 hover:text-ink-primary"
              >
                {isTimerPaused ? (
                  <Play className="h-3 w-3 fill-current" aria-hidden="true" />
                ) : (
                  <Pause className="h-3 w-3 fill-current" aria-hidden="true" />
                )}
              </button>
            )}
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        {segments.map((seg) => {
          const isActive = mode === "live" && seg.id === activeBlock;
          return (
            <div
              key={seg.id}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg px-1.5 py-0.5 transition-colors",
                isActive
                  ? "bg-brand-emerald-soft font-extrabold text-[#2B6B00]"
                  : "font-semibold text-ink-secondary",
              )}
            >
              <span
                aria-hidden="true"
                className={cn("h-2 w-2 rounded-full", seg.dotColor)}
              />
              <span>
                {seg.pct}% {seg.shortLabel}
              </span>
              <span className="text-ink-muted tabular-nums-strict">
                ({formatMinuteTag(seg.seconds)})
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
