import { Flame } from "lucide-react";
import { cn } from "@/shared/lib/cn";

export interface StreakFlameBadgeProps {
  readonly streakDays: number;
  readonly completedToday?: boolean;
  readonly compact?: boolean;
  readonly className?: string;
}

export function StreakFlameBadge({
  streakDays,
  completedToday = false,
  compact = false,
  className,
}: StreakFlameBadgeProps) {
  const isActive = streakDays > 0 || completedToday;

  return (
    <div
      data-testid="streak-flame-badge"
      aria-label={`Sequência atual de ${streakDays} ${streakDays === 1 ? "dia" : "dias"}`}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-2xl border-2 px-3 py-1.5 font-display font-extrabold tabular-nums-strict transition-colors",
        isActive
          ? "border-brand-amber/45 bg-brand-amber-soft text-[#B45309]"
          : "border-slate-200 bg-white text-ink-muted",
        compact && "px-2.5 py-1 text-xs",
        className,
      )}
    >
      <Flame
        aria-hidden="true"
        className={cn(
          compact ? "h-4 w-4" : "h-5 w-5",
          isActive
            ? "fill-brand-amber text-brand-amber animate-flame-pulse"
            : "text-slate-400",
        )}
      />
      <span className={cn(compact ? "text-xs" : "text-sm")}>
        {streakDays}
        {compact ? "d" : streakDays === 1 ? " dia" : " dias"}
      </span>
    </div>
  );
}
