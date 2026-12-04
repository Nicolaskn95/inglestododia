"use client";

import { BatteryLow, Check, HeartHandshake, Sun, Zap } from "lucide-react";
import type { EnergyMoodState } from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent } from "@/shared/ui/Card";

export interface MoodEnergyCheckInProps {
  readonly value: EnergyMoodState;
  readonly onChange: (nextState: EnergyMoodState) => void;
  readonly guidanceMessagePt?: string | null;
  readonly disabled?: boolean;
  readonly className?: string;
}

interface EnergyOptionMeta {
  readonly state: EnergyMoodState;
  readonly label: string;
  readonly helper: string;
  readonly icon: typeof Sun;
  readonly activeBorderClass: string;
  readonly activeIconClass: string;
}

const ENERGY_OPTIONS: readonly EnergyOptionMeta[] = [
  {
    state: "low_energy",
    label: "Baixa energia / Cansaço",
    helper: "Entrada leve (5 min), foco único e ritmo sem pressão.",
    icon: BatteryLow,
    activeBorderClass: "border-brand-amber bg-brand-amber-soft/75",
    activeIconClass: "bg-brand-amber text-white",
  },
  {
    state: "stable",
    label: "Estável",
    helper: "Equilíbrio confortável com apoio gradual quando precisar.",
    icon: Sun,
    activeBorderClass: "border-brand-emerald bg-brand-emerald-soft/75",
    activeIconClass: "bg-brand-emerald text-white",
  },
  {
    state: "accelerated",
    label: "Acelerado / Muita energia",
    helper: "Âncora de respiração, canal único e pausas para consolidar.",
    icon: Zap,
    activeBorderClass: "border-brand-cobalt bg-brand-cobalt-soft/80",
    activeIconClass: "bg-brand-cobalt text-white",
  },
] as const;

/**
 * 1-click visual energy/mood check-in (BrainSci R07 — avoids free-text emotional labeling).
 */
export function MoodEnergyCheckIn({
  value,
  onChange,
  guidanceMessagePt = null,
  disabled = false,
  className,
}: MoodEnergyCheckInProps) {
  return (
    <Card
      accent="cobalt"
      data-testid="mood-energy-checkin"
      className={cn("animate-pop-in", className)}
    >
      <CardContent className="space-y-4 p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-cobalt text-white">
              <HeartHandshake className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h2 className="font-display text-base font-extrabold text-ink-primary">
                Como está sua energia hoje?
              </h2>
              <p className="text-xs font-medium text-ink-secondary">
                Check-in rápido em 1 clique para ajustar ritmo e suporte cognitivo (sem digitar).
              </p>
            </div>
          </div>
          <Badge variant="emerald">Suporte TAB</Badge>
        </div>

        <div
          role="radiogroup"
          aria-label="Estado atual de energia"
          className="grid gap-3 sm:grid-cols-3"
        >
          {ENERGY_OPTIONS.map((option) => {
            const Icon = option.icon;
            const isSelected = value === option.state;
            return (
              <button
                key={option.state}
                type="button"
                role="radio"
                aria-checked={isSelected}
                disabled={disabled}
                data-testid={`energy-mood-${option.state}`}
                onClick={() => onChange(option.state)}
                className={cn(
                  "flex items-start gap-3 rounded-2xl border-2 border-b-4 p-3.5 text-left transition-all duration-100",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
                  "active:translate-y-[2px] active:border-b-2 disabled:opacity-60",
                  isSelected
                    ? option.activeBorderClass
                    : "border-slate-200 border-b-slate-300 bg-white hover:border-slate-300 hover:bg-slate-50/70",
                )}
              >
                <span
                  className={cn(
                    "inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl",
                    isSelected
                      ? option.activeIconClass
                      : "bg-slate-100 text-ink-secondary",
                  )}
                >
                  <Icon className="h-4 w-4" aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-display text-sm font-extrabold leading-tight text-ink-primary">
                      {option.label}
                    </span>
                    {isSelected && (
                      <Check
                        className="h-4 w-4 shrink-0 text-[#2B6B00] stroke-[3]"
                        aria-hidden="true"
                      />
                    )}
                  </div>
                  <p className="text-xs leading-snug text-ink-secondary">
                    {option.helper}
                  </p>
                </div>
              </button>
            );
          })}
        </div>

        {guidanceMessagePt && (
          <p
            data-testid="tab-guidance-message"
            className="rounded-xl border border-brand-cobalt/30 bg-white/90 px-3.5 py-2.5 text-xs font-semibold text-ink-secondary"
          >
            {guidanceMessagePt}
          </p>
        )}
      </CardContent>
    </Card>
  );
}
