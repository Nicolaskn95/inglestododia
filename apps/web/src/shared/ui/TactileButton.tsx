"use client";

import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/shared/lib/cn";

export type TactileButtonVariant =
  | "primary"
  | "cobalt"
  | "amber"
  | "coral"
  | "outline"
  | "ghost";

export type TactileButtonSize = "sm" | "md" | "lg";

export interface TactileButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  readonly variant?: TactileButtonVariant;
  readonly size?: TactileButtonSize;
  readonly isLoading?: boolean;
  readonly fullWidth?: boolean;
  readonly leftIcon?: ReactNode;
  readonly rightIcon?: ReactNode;
}

const VARIANT_CLASSES: Record<TactileButtonVariant, string> = {
  primary:
    "bg-brand-emerald text-white border-2 border-brand-emerald-dark border-b-4 hover:bg-brand-emerald-hover active:border-b-2 active:translate-y-[2px]",
  cobalt:
    "bg-brand-cobalt text-white border-2 border-brand-cobalt-dark border-b-4 hover:bg-brand-cobalt-hover active:border-b-2 active:translate-y-[2px]",
  amber:
    "bg-brand-amber text-white border-2 border-brand-amber-dark border-b-4 hover:brightness-105 active:border-b-2 active:translate-y-[2px]",
  coral:
    "bg-brand-coral text-white border-2 border-brand-coral-dark border-b-4 hover:brightness-105 active:border-b-2 active:translate-y-[2px]",
  outline:
    "bg-white text-ink-primary border-2 border-slate-200 border-b-4 border-b-slate-300 hover:bg-slate-50 active:border-b-2 active:translate-y-[2px]",
  ghost:
    "bg-transparent text-ink-secondary border-2 border-transparent hover:bg-slate-100 hover:text-ink-primary",
};

const SIZE_CLASSES: Record<TactileButtonSize, string> = {
  sm: "h-9 px-3.5 text-sm rounded-xl gap-1.5",
  md: "h-11 px-5 text-sm rounded-2xl gap-2",
  lg: "h-14 px-7 text-base rounded-2xl gap-2.5",
};

export function TactileButton({
  variant = "primary",
  size = "md",
  isLoading = false,
  fullWidth = false,
  leftIcon,
  rightIcon,
  disabled,
  className,
  type = "button",
  children,
  ...props
}: TactileButtonProps) {
  const isDisabled = Boolean(disabled || isLoading);

  return (
    <button
      type={type}
      disabled={isDisabled}
      className={cn(
        "inline-flex items-center justify-center font-display font-extrabold tracking-wide transition-all duration-100 select-none",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
        "disabled:opacity-55 disabled:pointer-events-none disabled:active:translate-y-0",
        VARIANT_CLASSES[variant],
        SIZE_CLASSES[size],
        fullWidth && "w-full",
        className,
      )}
      {...props}
    >
      {isLoading ? (
        <Loader2 className="h-4 w-4 animate-spin shrink-0" aria-hidden="true" />
      ) : (
        leftIcon && <span className="shrink-0">{leftIcon}</span>
      )}
      <span>{children}</span>
      {!isLoading && rightIcon && <span className="shrink-0">{rightIcon}</span>}
    </button>
  );
}
