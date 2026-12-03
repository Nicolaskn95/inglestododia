import type { HTMLAttributes } from "react";
import { cn } from "@/shared/lib/cn";

export type CardAccent = "none" | "emerald" | "cobalt" | "amber" | "coral";

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  readonly accent?: CardAccent;
  readonly elevated?: boolean;
}

const ACCENT_CLASSES: Record<CardAccent, string> = {
  none: "border-slate-200 bg-white",
  emerald: "border-brand-emerald/45 bg-brand-emerald-soft/45",
  cobalt: "border-brand-cobalt/45 bg-brand-cobalt-soft/45",
  amber: "border-brand-amber/45 bg-brand-amber-soft/55",
  coral: "border-brand-coral/45 bg-brand-coral-soft/55",
};

export function Card({
  accent = "none",
  elevated = true,
  className,
  ...props
}: CardProps) {
  return (
    <div
      className={cn(
        "rounded-2xl border-2 transition-colors",
        ACCENT_CLASSES[accent],
        elevated && "shadow-card",
        className,
      )}
      {...props}
    />
  );
}

export function CardHeader({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("flex flex-col gap-1.5 p-5 pb-3", className)} {...props} />;
}

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3
      className={cn(
        "font-display text-lg font-extrabold leading-snug tracking-tight text-ink-primary",
        className,
      )}
      {...props}
    />
  );
}

export function CardDescription({
  className,
  ...props
}: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-sm leading-relaxed text-ink-secondary", className)} {...props} />;
}

export function CardContent({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("p-5 pt-2", className)} {...props} />;
}

export function CardFooter({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("flex items-center justify-between gap-3 px-5 pb-5 pt-2", className)}
      {...props}
    />
  );
}
