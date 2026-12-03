import type { HTMLAttributes } from "react";
import { cn } from "@/shared/lib/cn";

export type BadgeVariant =
  | "neutral"
  | "emerald"
  | "cobalt"
  | "amber"
  | "coral"
  | "structural";

export interface BadgeProps extends HTMLAttributes<HTMLSpanElement> {
  readonly variant?: BadgeVariant;
}

const BADGE_CLASSES: Record<BadgeVariant, string> = {
  neutral: "bg-slate-100 text-ink-secondary border-slate-200",
  emerald: "bg-brand-emerald-soft text-[#2B6B00] border-brand-emerald/40",
  cobalt: "bg-brand-cobalt-soft text-[#0369A1] border-brand-cobalt/40",
  amber: "bg-brand-amber-soft text-[#9A5200] border-brand-amber/40",
  coral: "bg-brand-coral-soft text-[#B91C1C] border-brand-coral/40",
  structural:
    "bg-brand-cobalt-soft/80 text-[#0369A1] border-brand-cobalt/50 font-mono text-[11px] font-semibold tracking-tight",
};

export function Badge({ variant = "neutral", className, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-bold leading-5",
        BADGE_CLASSES[variant],
        className,
      )}
      {...props}
    />
  );
}
