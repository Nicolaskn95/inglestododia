"use client";

import Link from "next/link";
import {
  Activity,
  Award,
  CalendarClock,
  CheckCircle2,
  Flame,
  RotateCcw,
  Sparkles,
  Target,
  TrendingUp,
} from "lucide-react";
import type {
  DailyDiagnosticSummaryResponse,
  ImprovementDimension,
} from "@/shared/api/contracts";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/shared/ui/Card";
import { StreakFlameBadge } from "@/shared/ui/StreakFlameBadge";
import { TactileButton } from "@/shared/ui/TactileButton";
import { XpCounterPill } from "@/shared/ui/XpCounterPill";
import {
  formatSecondsAsClock,
  formatSessionModeLabel,
  formatSessionTrackLabel,
} from "./setup-rules";

export interface DailyDiagnosticSummaryProps {
  readonly summary: DailyDiagnosticSummaryResponse;
  readonly onStartNewSession: () => void;
}

const DIMENSION_META: Readonly<
  Record<
    ImprovementDimension,
    { readonly label: string; readonly variant: "amber" | "cobalt" | "emerald" }
  >
> = {
  grammar: { label: "Gramática", variant: "amber" },
  collocation: { label: "Colocação Lexical", variant: "cobalt" },
  fluency_hesitation: { label: "Fluidez & Hesitação", variant: "emerald" },
};

export function DailyDiagnosticSummary({
  summary,
  onStartNewSession,
}: DailyDiagnosticSummaryProps) {
  const isCompleted = summary.status === "completed";

  return (
    <div
      data-testid="daily-diagnostic-summary"
      className="mx-auto max-w-3xl space-y-6 px-4 py-8 sm:px-6 animate-pop-in"
    >
      {/* Celebratory Hero Card */}
      <Card accent={isCompleted ? "emerald" : "amber"}>
        <CardContent className="space-y-4 p-6">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3.5">
              <span className="inline-flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white shadow-sm">
                <Award className="h-7 w-7" aria-hidden="true" />
              </span>
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={isCompleted ? "emerald" : "amber"}>
                    {isCompleted ? "Sessão Concluída!" : "Sessão Encerrada Cedo"}
                  </Badge>
                  <Badge variant="cobalt">
                    {formatSessionModeLabel(summary.session_mode)} ·{" "}
                    {formatSessionTrackLabel(summary.session_track)}
                  </Badge>
                </div>
                <h1 className="font-display text-2xl font-extrabold text-ink-primary">
                  {isCompleted
                    ? "Ótimo treino diário! Seu cérebro consolidou novas conexões."
                    : "Diagnóstico parcial registrado."}
                </h1>
                <p className="text-xs font-semibold text-ink-secondary">
                  {summary.word_count} palavras produzidas ·{" "}
                  {Math.round(summary.active_production_seconds)}s de produção ativa
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <StreakFlameBadge
                streakDays={summary.gamification.current_streak_days}
                completedToday={summary.gamification.completed_today}
              />
              <XpCounterPill
                totalXp={summary.gamification.total_xp}
                dailyXp={summary.gamification.daily_xp_today}
                dailyGoal={summary.gamification.daily_goal_xp}
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-brand-emerald/30 bg-white/90 px-4 py-3 text-xs font-bold text-[#2B6B00]">
            <Sparkles className="h-4 w-4 text-brand-emerald" aria-hidden="true" />
            <span>+{summary.xp_earned_session} XP ganhos nesta sessão</span>
            <span className="text-slate-300">&middot;</span>
            <span>
              {summary.ingestion_report.active_chunks_created} chunks novos ·{" "}
              {summary.ingestion_report.error_nodes_merged} erros recorrentes mesclados
            </span>
          </div>
        </CardContent>
      </Card>

      {/* (a) Structures migrated to stable procedural memory today */}
      <Card data-testid="summary-migrated-section">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <TrendingUp className="h-5 w-5 text-brand-emerald" aria-hidden="true" />
              <CardTitle className="text-lg">
                Memória Procedimental Estável Hoje
              </CardTitle>
            </div>
            <Badge variant="emerald">
              {summary.migrated_to_procedural.length} migrada(s)
            </Badge>
          </div>
          <CardDescription>
            Unidades com estabilidade &ge; 21 dias e zero lapsos recentes no FSRS.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {summary.migrated_to_procedural.length === 0 ? (
            <p className="rounded-xl border border-slate-200 bg-surface-canvas px-4 py-3 text-xs font-medium text-ink-secondary">
              Nenhuma unidade atingiu a fronteira de 21 dias hoje ainda — cada revisão ativa desta sessão elevou sua estabilidade rumo à automatização.
            </p>
          ) : (
            <div className="grid gap-2.5 sm:grid-cols-2">
              {summary.migrated_to_procedural.map((unit) => (
                <div
                  key={unit.unit_id}
                  className="flex items-start justify-between gap-2 rounded-xl border-2 border-brand-emerald/35 bg-brand-emerald-soft/60 p-3.5"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-1.5">
                      <CheckCircle2
                        className="h-4 w-4 text-brand-emerald"
                        aria-hidden="true"
                      />
                      <span className="font-display text-sm font-extrabold text-ink-primary">
                        {unit.canonical_text}
                      </span>
                    </div>
                    <p className="text-[11px] font-semibold text-[#2B6B00]">
                      Estabilidade: {unit.stability_days.toFixed(1)} dias · {unit.lapses} lapsos
                    </p>
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* (b) Exact 1..3 improvement points */}
      <Card data-testid="summary-improvement-section">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Target className="h-5 w-5 text-brand-cobalt" aria-hidden="true" />
              <CardTitle className="text-lg">
                Pontos Exatos de Melhoria ({summary.top_improvement_points.length})
              </CardTitle>
            </div>
            <Badge variant="cobalt">Diagnóstico Focal</Badge>
          </div>
        </CardHeader>
        <CardContent className="space-y-3">
          {summary.top_improvement_points.map((point, idx) => {
            const meta = DIMENSION_META[point.dimension];
            return (
              <div
                key={`${point.dimension}-${idx}`}
                className="space-y-2 rounded-xl border-2 border-slate-200 bg-surface-canvas p-4"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant={meta.variant}>{meta.label}</Badge>
                  <span className="font-display text-sm font-extrabold text-ink-primary">
                    {point.title}
                  </span>
                </div>
                <p className="text-xs leading-relaxed text-ink-secondary">
                  {point.detail}
                </p>
                {point.example_span && (
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded bg-brand-amber-soft px-2 py-0.5 font-semibold text-[#9A5200]">
                      {point.example_span}
                    </span>
                    {point.target_form && (
                      <>
                        <span className="text-ink-muted">&rarr;</span>
                        <span className="rounded bg-brand-emerald-soft px-2 py-0.5 font-bold text-[#2B6B00]">
                          {point.target_form}
                        </span>
                      </>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </CardContent>
      </Card>

      {/* (c) Tomorrow's FSRS review plan */}
      <Card data-testid="summary-tomorrow-section">
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <CalendarClock className="h-5 w-5 text-brand-amber" aria-hidden="true" />
              <CardTitle className="text-lg">Plano FSRS de Amanhã</CardTitle>
            </div>
            <Badge variant="amber">
              {summary.tomorrows_fsrs_plan.due_tomorrow_count} revisão(ões) ·{" "}
              {formatSecondsAsClock(summary.tomorrows_fsrs_plan.estimated_duration_seconds)}
            </Badge>
          </div>
          <CardDescription>
            Estruturas priorizadas para manter sua retenção real em 90%.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {summary.tomorrows_fsrs_plan.priority_items.length === 0 ? (
            <p className="rounded-xl border border-slate-200 bg-surface-canvas px-4 py-3 text-xs font-medium text-ink-secondary">
              Nenhuma revisão crítica vence amanhã — você terá espaço para novos tópicos i+1!
            </p>
          ) : (
            <ul className="space-y-2">
              {summary.tomorrows_fsrs_plan.priority_items.map((item) => (
                <li
                  key={item.unit_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
                >
                  <div className="flex items-center gap-2">
                    <Flame className="h-3.5 w-3.5 text-brand-amber" aria-hidden="true" />
                    <span className="font-bold text-ink-primary">{item.label}</span>
                  </div>
                  <div className="flex items-center gap-2 text-ink-muted tabular-nums-strict">
                    <Badge variant="neutral">Retenção ~{item.retrievability_pct}%</Badge>
                    <span>~{item.estimated_seconds}s</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {/* Final CTAs */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
        <Link
          href="/telemetry"
          className="inline-flex items-center gap-2 rounded-2xl border-2 border-b-4 border-slate-300 bg-white px-4 py-2.5 text-sm font-extrabold text-ink-primary hover:bg-slate-50"
        >
          <Activity className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
          <span>Ver Telemetria Cognitiva</span>
        </Link>

        <TactileButton
          variant="primary"
          size="lg"
          data-testid="summary-new-session-button"
          onClick={onStartNewSession}
          leftIcon={<RotateCcw className="h-4 w-4" aria-hidden="true" />}
        >
          Treinar Nova Sessão
        </TactileButton>
      </div>
    </div>
  );
}
