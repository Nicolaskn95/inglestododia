import { Zap } from "lucide-react";
import { cn } from "@/shared/lib/cn";

export interface XpCounterPillProps {
  readonly totalXp: number;
  readonly dailyXp?: number;
  readonly dailyGoal?: number;
  readonly compact?: boolean;
  readonly className?: string;
}

export function XpCounterPill({
  totalXp,
  dailyXp,
  dailyGoal,
  compact = false,
  className,
}: XpCounterPillProps) {
  const formattedTotal = new Intl.NumberFormat("pt-BR").format(totalXp);
  const showDailyGoal = !compact && dailyXp !== undefined && dailyGoal !== undefined && dailyGoal > 0;

  return (
    <div
      data-testid="xp-counter-pill"
      aria-label={`Total acumulado de ${totalXp} pontos de experiência`}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-2xl border-2 border-brand-cobalt/40 bg-brand-cobalt-soft px-3 py-1.5 font-display font-extrabold text-[#0369A1] tabular-nums-strict",
        compact && "px-2.5 py-1 text-xs",
        className,
      )}
    >
      <Zap
        aria-hidden="true"
        className={cn(
          compact ? "h-4 w-4" : "h-5 w-5",
          "fill-brand-cobalt text-brand-cobalt",
        )}
      />
      <span className={cn(compact ? "text-xs" : "text-sm")}>{formattedTotal} XP</span>
      {showDailyGoal && (
        <span className="ml-1 rounded-full bg-white/80 px-2 py-0.5 text-[11px] font-bold text-ink-secondary">
          +{dailyXp}/{dailyGoal} hoje
        </span>
      )}
    </div>
  );
}
