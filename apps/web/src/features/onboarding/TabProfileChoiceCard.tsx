"use client";

import { Check, HeartHandshake } from "lucide-react";
import type { CognitiveProfile } from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/ui";

export interface TabProfileChoiceCardProps {
  readonly selectedProfile: CognitiveProfile;
  readonly onChange: (profile: CognitiveProfile) => void;
}

/**
 * Shared accessible selector allowing the learner to opt into TAB cognitive-load adaptations
 * either after CEFR placement or when skipping initial placement.
 */
export function TabProfileChoiceCard({
  selectedProfile,
  onChange,
}: TabProfileChoiceCardProps) {
  return (
    <Card accent="cobalt" data-testid="tab-onboarding-choice-card">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-cobalt text-white">
              <HeartHandshake className="h-5 w-5" aria-hidden="true" />
            </span>
            <div>
              <Badge variant="cobalt">Adaptação Opcional</Badge>
              <CardTitle className="mt-1 text-base sm:text-lg">
                Adaptação Opcional — Perfil TAB (Transtorno Afetivo Bipolar)
              </CardTitle>
            </div>
          </div>
        </div>
        <CardDescription>
          Você convive com TAB ou gostaria de ativar adaptações adicionais para reduzir sobrecarga cognitiva e pressão de tempo? Você pode mudar essa escolha depois no painel.
        </CardDescription>
      </CardHeader>

      <CardContent className="space-y-4">
        <div
          role="radiogroup"
          aria-label="Escolha de adaptação cognitiva para perfil TAB"
          className="grid gap-3 sm:grid-cols-2"
        >
          <button
            type="button"
            role="radio"
            aria-checked={selectedProfile === "standard"}
            data-testid="tab-profile-option-standard"
            onClick={() => onChange("standard")}
            className={cn(
              "flex items-start justify-between gap-3 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
              "active:translate-y-[2px] active:border-b-2",
              selectedProfile === "standard"
                ? "border-brand-cobalt bg-white shadow-card-cobalt"
                : "border-slate-200 border-b-slate-300 bg-white/80 hover:border-slate-300",
            )}
          >
            <div className="space-y-1">
              <p className="font-display text-sm font-extrabold text-ink-primary">
                Não, seguir no fluxo padrão
              </p>
              <p className="text-xs leading-relaxed text-ink-secondary">
                Sessões de 10 a 30 min com cronômetro visível e dinâmica padrão do sistema.
              </p>
            </div>
            {selectedProfile === "standard" && (
              <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-cobalt text-white">
                <Check className="h-3.5 w-3.5 stroke-[3]" aria-hidden="true" />
              </span>
            )}
          </button>

          <button
            type="button"
            role="radio"
            aria-checked={selectedProfile === "tab_support"}
            data-testid="tab-profile-option-tab_support"
            onClick={() => onChange("tab_support")}
            className={cn(
              "flex items-start justify-between gap-3 rounded-2xl border-2 border-b-4 p-4 text-left transition-all duration-100",
              "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt focus-visible:ring-offset-2",
              "active:translate-y-[2px] active:border-b-2",
              selectedProfile === "tab_support"
                ? "border-brand-emerald bg-brand-emerald-soft shadow-card-emerald"
                : "border-slate-200 border-b-slate-300 bg-white/80 hover:border-slate-300",
            )}
          >
            <div className="space-y-1">
              <p className="font-display text-sm font-extrabold text-ink-primary">
                Sim, tenho TAB — ativar suporte adaptado
              </p>
              <p className="text-xs leading-relaxed text-ink-secondary">
                Adiciona ritmo calmo, apoio de memória de trabalho e prevenção de sobrecarga.
              </p>
            </div>
            {selectedProfile === "tab_support" && (
              <span className="inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-brand-emerald text-white">
                <Check className="h-3.5 w-3.5 stroke-[3]" aria-hidden="true" />
              </span>
            )}
          </button>
        </div>

        <div className="rounded-xl border border-brand-cobalt/25 bg-white/90 p-3.5">
          <p className="text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
            O que muda quando o suporte TAB está ativo:
          </p>
          <ul className="mt-2 grid gap-1.5 text-xs font-medium text-ink-secondary sm:grid-cols-2">
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="font-bold text-brand-emerald">&bull;</span>
              <span>Micro-sessões de 5 min como entrada suave nos dias difíceis</span>
            </li>
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="font-bold text-brand-emerald">&bull;</span>
              <span>Check-in diário de energia em 1 clique (sem precisar digitar)</span>
            </li>
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="font-bold text-brand-emerald">&bull;</span>
              <span>Foco único por bloco, iniciadores de frase e apoio visual</span>
            </li>
            <li className="flex items-start gap-2">
              <span aria-hidden="true" className="font-bold text-brand-emerald">&bull;</span>
              <span>Sem penalidade por pausas/demora e proteção contra sobrecarga</span>
            </li>
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}
