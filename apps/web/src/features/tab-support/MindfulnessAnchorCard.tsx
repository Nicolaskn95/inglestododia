"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Play, SkipForward, Wind } from "lucide-react";
import { cn } from "@/shared/lib/cn";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent } from "@/shared/ui/Card";
import { TactileButton } from "@/shared/ui/TactileButton";

export interface MindfulnessAnchorCardProps {
  readonly singleCategoryFocus?: string | null;
  readonly onComplete?: () => void;
  readonly onSkip?: () => void;
  readonly className?: string;
}

const PRACTICE_DURATION_SEC = 60;

function getBreathingPhaseLabel(elapsedSec: number): string {
  const cycleSec = elapsedSec % 14;
  if (cycleSec < 4) {
    return "Inspire suavemente pelo nariz (4s)...";
  }
  if (cycleSec < 8) {
    return "Segure o ar com calma (4s)...";
  }
  return "Expire devagar pela boca (6s)...";
}

/**
 * Optional 1-minute breathing & single-stimulus anchor shown before Block 2 in tab_support mode.
 */
export function MindfulnessAnchorCard({
  singleCategoryFocus = null,
  onComplete,
  onSkip,
  className,
}: MindfulnessAnchorCardProps) {
  const [phase, setPhase] = useState<"idle" | "running" | "finished">("idle");
  const [elapsedSec, setElapsedSec] = useState<number>(0);

  useEffect(() => {
    if (phase !== "running") {
      return;
    }
    const interval = window.setInterval(() => {
      setElapsedSec((prev) => {
        const next = prev + 1;
        if (next >= PRACTICE_DURATION_SEC) {
          setPhase("finished");
          return PRACTICE_DURATION_SEC;
        }
        return next;
      });
    }, 1000);
    return () => window.clearInterval(interval);
  }, [phase]);

  const progressPct = Math.min(
    100,
    Math.round((elapsedSec / PRACTICE_DURATION_SEC) * 100),
  );

  return (
    <Card
      accent="emerald"
      data-testid="mindfulness-anchor-card"
      className={cn("animate-pop-in", className)}
    >
      <CardContent className="space-y-4 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-3">
            <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-brand-emerald text-white">
              <Wind className="h-5 w-5" aria-hidden="true" />
            </span>
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="emerald">Âncora de Calma · 1 min (Opcional)</Badge>
                {singleCategoryFocus && (
                  <Badge variant="cobalt">Foco único: {singleCategoryFocus}</Badge>
                )}
              </div>
              <h2 className="font-display text-base font-extrabold text-ink-primary">
                Respiração e foco em 1 estímulo antes de começar
              </h2>
              <p className="text-xs leading-relaxed text-ink-secondary">
                Acalme o ritmo por até 1 minuto e concentre-se em uma ideia por vez, sem pressa.
              </p>
            </div>
          </div>
        </div>

        {phase === "running" && (
          <div
            role="status"
            data-testid="mindfulness-active-guide"
            className="space-y-2.5 rounded-xl border border-brand-emerald/40 bg-white p-4"
          >
            <div className="flex items-center justify-between gap-2 text-xs font-extrabold text-[#2B6B00]">
              <span>{getBreathingPhaseLabel(elapsedSec)}</span>
              <span className="tabular-nums-strict">
                {elapsedSec}s / {PRACTICE_DURATION_SEC}s
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                style={{ width: `${Math.max(4, progressPct)}%` }}
                className="h-full rounded-full bg-brand-emerald transition-all duration-500"
              />
            </div>
          </div>
        )}

        {phase === "finished" && (
          <div
            role="status"
            data-testid="mindfulness-finished-banner"
            className="flex items-center gap-2 rounded-xl border border-brand-emerald/45 bg-white px-4 py-3 text-xs font-bold text-[#2B6B00]"
          >
            <CheckCircle2 className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
            <span>Âncora concluída. Você está pronto para produzir com tranquilidade.</span>
          </div>
        )}

        <div className="flex flex-wrap items-center justify-end gap-2.5">
          {phase === "idle" ? (
            <>
              <TactileButton
                type="button"
                variant="ghost"
                size="sm"
                data-testid="mindfulness-skip-button"
                onClick={onSkip}
                leftIcon={<SkipForward className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Pular
              </TactileButton>
              <TactileButton
                type="button"
                variant="primary"
                size="sm"
                data-testid="mindfulness-start-button"
                onClick={() => {
                  setElapsedSec(0);
                  setPhase("running");
                }}
                leftIcon={<Play className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Iniciar prática
              </TactileButton>
            </>
          ) : (
            <TactileButton
              type="button"
              variant="primary"
              size="sm"
              data-testid="mindfulness-finish-button"
              onClick={onComplete ?? onSkip}
              leftIcon={<CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              {phase === "finished" ? "Seguir para Produção" : "Concluir e seguir"}
            </TactileButton>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
