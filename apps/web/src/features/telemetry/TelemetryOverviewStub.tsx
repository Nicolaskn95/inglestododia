import { Activity, BrainCircuit, Flame, TrendingUp } from "lucide-react";
import type {
  FsrsReadinessSnapshot,
  GamificationSnapshot,
} from "@/shared/api/contracts";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/Card";

export interface TelemetryOverviewStubProps {
  readonly fsrsReadiness?: FsrsReadinessSnapshot | null;
  readonly gamification?: GamificationSnapshot | null;
}

/**
 * Vertical slice scaffold for Cognitive Telemetry (Milestone 4 — PRD RF-05).
 * Surfaces neuroplasticity indicators: procedural migration, recurring gap map, and streak volume.
 */
export function TelemetryOverviewStub({
  fsrsReadiness,
  gamification,
}: TelemetryOverviewStubProps) {
  const proceduralPct = fsrsReadiness?.procedural_memory_pct ?? 0;
  const dueToday = fsrsReadiness?.due_reviews_today ?? 0;
  const streakDays = gamification?.current_streak_days ?? 0;

  return (
    <Card data-testid="telemetry-overview-stub">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-emerald-soft text-[#2B6B00]">
              <Activity className="h-4 w-4" aria-hidden="true" />
            </span>
            <CardTitle className="text-base">Telemetria Cognitiva</CardTitle>
          </div>
          <Badge variant="neutral">Painel completo na Fatia 4</Badge>
        </div>
      </CardHeader>

      <CardContent>
        <div className="grid gap-3 sm:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-surface-canvas p-3.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-ink-secondary">
              <BrainCircuit className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
              <span>Memória Procedimental</span>
            </div>
            <p className="mt-1.5 font-display text-2xl font-extrabold text-ink-primary tabular-nums-strict">
              {proceduralPct}%
            </p>
            <p className="mt-0.5 text-[11px] text-ink-muted">
              Unidades com stability &ge; 21 dias e 0 lapsos
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-surface-canvas p-3.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-ink-secondary">
              <TrendingUp className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
              <span>Fila FSRS de Hoje</span>
            </div>
            <p className="mt-1.5 font-display text-2xl font-extrabold text-ink-primary tabular-nums-strict">
              {dueToday}
            </p>
            <p className="mt-0.5 text-[11px] text-ink-muted">
              Unidades atômicas com retenção alvo de 90%
            </p>
          </div>

          <div className="rounded-xl border border-slate-200 bg-surface-canvas p-3.5">
            <div className="flex items-center gap-1.5 text-xs font-bold text-ink-secondary">
              <Flame className="h-3.5 w-3.5 text-brand-amber" aria-hidden="true" />
              <span>Consistência Ativa</span>
            </div>
            <p className="mt-1.5 font-display text-2xl font-extrabold text-ink-primary tabular-nums-strict">
              {streakDays} {streakDays === 1 ? "dia" : "dias"}
            </p>
            <p className="mt-0.5 text-[11px] text-ink-muted">
              Sequência de produção ativa em fala e escrita
            </p>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
