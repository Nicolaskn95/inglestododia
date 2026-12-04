"use client";

import { useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  Award,
  CheckCircle2,
  Compass,
  Gauge,
  Layers,
  Target,
} from "lucide-react";
import type {
  CefrBand,
  CefrOnboardingResponse,
  CognitiveProfile,
} from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import {
  CEFR_BAND_DESCRIPTIONS,
  CEFR_CRITERION_LABELS,
  formatCefrErrorCategoryLabel,
  getNextCefrTarget,
  type CefrCriterionKey,
} from "@/shared/lib/cefr-labels";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  TactileButton,
} from "@/shared/ui";
import { TabProfileChoiceCard } from "./TabProfileChoiceCard";

export interface CefrResultCardProps {
  readonly result: CefrOnboardingResponse;
  readonly onEnterDashboard: (
    selectedProfile?: CognitiveProfile,
  ) => void | Promise<void>;
  readonly initialCognitiveProfile?: CognitiveProfile;
  readonly isNavigating?: boolean;
}

const CRITERION_ORDER: readonly CefrCriterionKey[] = [
  "lexical_range",
  "grammatical_accuracy",
  "syntactic_complexity",
  "coherence_and_cohesion",
] as const;

function getCefrBadgeVariant(band: CefrBand): "amber" | "cobalt" | "emerald" {
  if (band === "A1" || band === "A2") {
    return "amber";
  }
  if (band === "B1" || band === "B2") {
    return "cobalt";
  }
  return "emerald";
}

export function CefrResultCard({
  result,
  onEnterDashboard,
  initialCognitiveProfile = "standard",
  isNavigating = false,
}: CefrResultCardProps) {
  const [selectedProfile, setSelectedProfile] = useState<CognitiveProfile>(
    initialCognitiveProfile,
  );
  const { assessment } = result;
  const confidencePct = Math.round(assessment.confidence_score * 100);
  const nextTarget = getNextCefrTarget(assessment.cefr_level);

  return (
    <div data-testid="cefr-result-card" className="space-y-6 animate-pop-in">
      {/* Hero Summary Card */}
      <Card accent="emerald">
        <CardHeader className="border-b border-brand-emerald/25 pb-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-12 w-12 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white shadow-sm">
                <Award className="h-6 w-6" aria-hidden="true" />
              </div>
              <div>
                <Badge variant="emerald">Diagnóstico CEFR Concluído</Badge>
                <CardTitle className="mt-1 text-xl sm:text-2xl">
                  Seu perfil inicial foi calibrado
                </CardTitle>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Badge
                variant={getCefrBadgeVariant(assessment.cefr_level)}
                data-testid="cefr-detected-level"
                className="px-3.5 py-1 font-display text-base font-extrabold"
              >
                CEFR {assessment.cefr_level}
              </Badge>
              <Badge variant="cobalt">Meta → {nextTarget}</Badge>
            </div>
          </div>
          <CardDescription className="mt-1 font-medium text-ink-secondary">
            {CEFR_BAND_DESCRIPTIONS[assessment.cefr_level]} ·{" "}
            {assessment.word_count} palavras analisadas
            {result.persisted_error_nodes_count > 0
              ? ` · ${result.persisted_error_nodes_count} ${
                  result.persisted_error_nodes_count === 1
                    ? "ponto adicionado"
                    : "pontos adicionados"
                } à fila FSRS`
              : ""}
          </CardDescription>
        </CardHeader>

        <CardContent className="grid gap-4 pt-5 sm:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-ink-muted">
              <Gauge className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
              <span>Pontuação Geral</span>
            </div>
            <p
              data-testid="cefr-numeric-score"
              className="mt-1.5 font-display text-3xl font-extrabold text-ink-primary tabular-nums-strict"
            >
              {assessment.numeric_score}
              <span className="text-base font-bold text-ink-muted">/100</span>
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4">
            <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-ink-muted">
              <Compass className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
              <span>Confiança Estatística</span>
            </div>
            <p
              data-testid="cefr-confidence-score"
              className="mt-1.5 font-display text-3xl font-extrabold text-ink-primary tabular-nums-strict"
            >
              {confidencePct}%
            </p>
            <p className="mt-0.5 text-[11px] font-semibold text-ink-muted">
              Baseada em {assessment.word_count} palavras da amostra
            </p>
          </div>

          <div className="rounded-xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/55 p-4">
            <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
              <Target className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
              <span>Próximo Foco Prioritário</span>
            </div>
            <p
              data-testid="cefr-next-focus"
              className="mt-1.5 text-sm font-bold leading-snug text-ink-primary"
            >
              {assessment.next_focus_pt}
            </p>
          </div>
        </CardContent>
      </Card>

      {/* Gating Caps Triggered (if any) */}
      {assessment.gating_caps_triggered.length > 0 && (
        <Card accent="amber" data-testid="cefr-gating-caps">
          <CardContent className="space-y-2 p-4">
            <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-[#9A5200]">
              <AlertTriangle className="h-4 w-4 text-brand-amber" aria-hidden="true" />
              <span>Regras de Calibração Aplicadas (Anti-Inflação)</span>
            </div>
            <ul className="space-y-1 text-xs font-semibold text-ink-primary">
              {assessment.gating_caps_triggered.map((cap, idx) => (
                <li key={`${cap}-${idx}`} className="flex items-start gap-2">
                  <span aria-hidden="true" className="text-brand-amber">
                    &bull;
                  </span>
                  <span>{cap}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {/* 4 CEFR Criteria Breakdown */}
      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Layers className="h-5 w-5 text-brand-cobalt" aria-hidden="true" />
            <CardTitle className="text-base">
              Detalhamento pelos 4 Critérios CEFR
            </CardTitle>
          </div>
          <CardDescription>
            Avaliação independente de vocabulário, gramática, sintaxe e coesão discursiva.
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3.5 sm:grid-cols-2">
          {CRITERION_ORDER.map((criterionKey) => {
            const meta = CEFR_CRITERION_LABELS[criterionKey];
            const item = assessment.criteria_breakdown[criterionKey];
            const clampedScore = Math.min(100, Math.max(0, item.score));
            return (
              <div
                key={criterionKey}
                data-testid={`cefr-criterion-${criterionKey}`}
                className="space-y-2 rounded-xl border border-slate-200 bg-surface-canvas p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-display text-sm font-extrabold text-ink-primary">
                    {meta.title}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <Badge variant={getCefrBadgeVariant(item.level)}>
                      {item.level}
                    </Badge>
                    <span className="text-xs font-extrabold text-ink-secondary tabular-nums-strict">
                      {item.score}/100
                    </span>
                  </div>
                </div>

                <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
                  <div
                    className={cn(
                      "h-full rounded-full transition-all",
                      clampedScore >= 75
                        ? "bg-brand-emerald"
                        : clampedScore >= 45
                          ? "bg-brand-cobalt"
                          : "bg-brand-amber",
                    )}
                    style={{ width: `${Math.max(4, clampedScore)}%` }}
                  />
                </div>

                <p className="text-xs leading-relaxed text-ink-secondary">
                  {item.evidence}
                </p>
              </div>
            );
          })}
        </CardContent>
      </Card>

      {/* Detected Errors */}
      <Card data-testid="cefr-detected-errors">
        <CardHeader>
          <CardTitle className="text-base">
            Pontos de Atenção Detectados ({assessment.detected_errors.length})
          </CardTitle>
          <CardDescription>
            Desvios reais identificados na sua amostra para orientar suas próximas sessões.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {assessment.detected_errors.length === 0 ? (
            <div className="flex items-center gap-2.5 rounded-xl border border-brand-emerald/40 bg-brand-emerald-soft/60 p-4 text-sm font-bold text-[#2B6B00]">
              <CheckCircle2 className="h-5 w-5 shrink-0 text-brand-emerald" aria-hidden="true" />
              <span>
                Nenhum erro gramatical ou lexical crítico foi detectado nesta amostra.
              </span>
            </div>
          ) : (
            <ul className="space-y-3">
              {assessment.detected_errors.map((err, index) => (
                <li
                  key={`${err.category}-${index}-${err.original_span}`}
                  className="space-y-2 rounded-xl border border-slate-200 bg-surface-canvas p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Badge variant="amber">
                      {formatCefrErrorCategoryLabel(err.category)}
                    </Badge>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 text-sm">
                    <span className="rounded-lg bg-brand-coral-soft px-2.5 py-1 font-mono text-xs font-bold text-[#B91C1C] line-through">
                      {err.original_span}
                    </span>
                    <span aria-hidden="true" className="font-bold text-ink-muted">
                      &rarr;
                    </span>
                    <span className="rounded-lg bg-brand-emerald-soft px-2.5 py-1 font-mono text-xs font-bold text-[#2B6B00]">
                      {err.correction}
                    </span>
                  </div>

                  <p className="text-xs leading-relaxed text-ink-secondary">
                    {err.explanation_pt}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {/* Optional TAB Cognitive Profile Adaptation Choice */}
      <TabProfileChoiceCard
        selectedProfile={selectedProfile}
        onChange={setSelectedProfile}
      />

      {/* Primary CTA to Enter Dashboard */}
      <div className="flex flex-col items-center justify-between gap-4 rounded-2xl border-2 border-slate-200 bg-white p-5 shadow-card sm:flex-row">
        <div>
          <p className="font-display text-base font-extrabold text-ink-primary">
            Pronto para começar seu treino diário?
          </p>
          <p className="text-xs font-medium text-ink-secondary">
            Suas sessões i+1 e sua fila FSRS já estão calibradas para o nível{" "}
            <strong>{assessment.cefr_level}</strong>.
          </p>
        </div>

        <TactileButton
          type="button"
          variant="primary"
          size="lg"
          data-testid="enter-dashboard-button"
          isLoading={isNavigating}
          onClick={() => void onEnterDashboard(selectedProfile)}
          rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
          className="w-full sm:w-auto sm:min-w-[230px]"
        >
          Entrar no Dashboard
        </TactileButton>
      </div>
    </div>
  );
}
