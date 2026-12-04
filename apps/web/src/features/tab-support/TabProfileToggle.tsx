"use client";

import { HeartHandshake, Loader2, SlidersHorizontal } from "lucide-react";
import type { CognitiveProfile } from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";

export interface TabProfileToggleProps {
  readonly currentProfile: CognitiveProfile;
  readonly onChangeProfile: (nextProfile: CognitiveProfile) => Promise<void> | void;
  readonly isUpdating?: boolean;
  readonly error?: string | null;
  readonly className?: string;
}

/**
 * Respectful, compact cognitive profile switcher in the QuickSetupView header.
 * Keeps standard profile visually calm while allowing immediate toggle to tab_support.
 */
export function TabProfileToggle({
  currentProfile,
  onChangeProfile,
  isUpdating = false,
  error = null,
  className,
}: TabProfileToggleProps) {
  const isTabActive = currentProfile === "tab_support";
  const nextProfile: CognitiveProfile = isTabActive ? "standard" : "tab_support";

  return (
    <div className={cn("inline-flex flex-col items-end gap-1", className)}>
      <button
        type="button"
        role="switch"
        aria-checked={isTabActive}
        aria-busy={isUpdating}
        aria-label={
          isTabActive
            ? "Suporte TAB Ativo — clique para alternar para Fluxo Padrão"
            : "Fluxo Padrão — clique para ativar Suporte TAB Ativo"
        }
        title={
          isTabActive
            ? "Alternar para Fluxo Padrão"
            : "Ativar Suporte TAB (adaptações de ritmo e carga cognitiva)"
        }
        data-testid="tab-profile-toggle"
        disabled={isUpdating}
        onClick={() => void onChangeProfile(nextProfile)}
        className={cn(
          "inline-flex items-center gap-1.5 rounded-xl border-2 px-3 py-2 text-xs font-extrabold transition-colors",
          "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-1",
          "disabled:cursor-not-allowed disabled:opacity-60",
          isTabActive
            ? "border-brand-emerald/55 bg-brand-emerald-soft text-[#2B6B00] hover:bg-brand-emerald-soft/80"
            : "border-slate-200 bg-surface-canvas text-ink-secondary hover:border-brand-cobalt hover:text-[#0369A1]",
        )}
      >
        {isUpdating ? (
          <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
        ) : isTabActive ? (
          <HeartHandshake className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
        ) : (
          <SlidersHorizontal className="h-3.5 w-3.5 text-ink-muted" aria-hidden="true" />
        )}
        <span>{isTabActive ? "Suporte TAB Ativo" : "Fluxo Padrão"}</span>
      </button>

      {error && (
        <span
          role="alert"
          data-testid="tab-profile-toggle-error"
          className="text-[11px] font-bold text-[#B91C1C]"
        >
          {error}
        </span>
      )}
    </div>
  );
}
