"use client";

import { useCallback, useEffect, useState } from "react";
import { Compass, Flag, Heart, TrendingUp } from "lucide-react";
import { ApiClientError, type ApiClientPort } from "@/shared/api/client";
import type {
  CefrBand,
  GoalStatus,
  LearnerProfileResponse,
} from "@/shared/api/contracts";
import { CEFR_BAND_DESCRIPTIONS, formatCefrBandLabel } from "@/shared/lib/cefr-labels";
import { Card, CardContent, TactileButton } from "@/shared/ui";

const LEVEL_OPTIONS: readonly CefrBand[] = ["pre_A1", "A1", "A2", "B1", "B2", "C1", "C2"];

export interface LearnerProfilePanelProps {
  readonly client: ApiClientPort;
  readonly isTabSupport: boolean;
}

/**
 * v2 learner profile (pedagogy-engine §7.3-§7.4): only pending questions stand out
 * (level proposal, goal check, motivations); settings stay folded in "Meu perfil".
 */
export function LearnerProfilePanel({ client, isTabSupport }: LearnerProfilePanelProps) {
  const [profile, setProfile] = useState<LearnerProfileResponse | null>(null);
  const [busy, setBusy] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [motivationsDraft, setMotivationsDraft] = useState<string>("");
  const [goalDraft, setGoalDraft] = useState<string>("");
  const [goalDateDraft, setGoalDateDraft] = useState<string>("");

  useEffect(() => {
    const controller = new AbortController();
    Promise.resolve(client.fetchLearnerProfile({ signal: controller.signal }))
      .then((loaded) => {
        if (!loaded) {
          return;
        }
        setProfile(loaded);
        setMotivationsDraft(loaded.motivations.join("\n"));
      })
      .catch(() => {
        // The profile is optional: the session setup works without it.
      });
    return () => controller.abort();
  }, [client]);

  const run = useCallback(async (action: () => Promise<LearnerProfileResponse>) => {
    setBusy(true);
    setError(null);
    try {
      const updated = await action();
      setProfile(updated);
      setMotivationsDraft(updated.motivations.join("\n"));
    } catch (err: unknown) {
      setError(
        err instanceof ApiClientError || err instanceof Error
          ? err.message
          : "Não foi possível salvar agora.",
      );
    } finally {
      setBusy(false);
    }
  }, []);

  if (profile === null) {
    return null;
  }

  const motivationList = motivationsDraft
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length >= 2)
    .slice(0, 5);
  const proposal = profile.level_change_proposal;

  const answerGoal = (status: GoalStatus) =>
    void run(() => client.answerGoalCheck({ status }));

  return (
    <div data-testid="learner-profile-panel" className="space-y-3">
      {proposal && (
        <Card data-testid="level-proposal-card">
          <CardContent className="space-y-3 p-4">
            <div className="flex items-start gap-2 text-sm font-bold text-ink-primary">
              <TrendingUp className="mt-0.5 h-4 w-4 shrink-0 text-brand-cobalt" aria-hidden="true" />
              <p>
                {proposal.direction === "up"
                  ? `Suas últimas semanas mostram que você pode estar pronto para o nível ${formatCefrBandLabel(proposal.to_level)}.`
                  : `Talvez praticar no nível ${formatCefrBandLabel(proposal.to_level)} por um tempo deixe tudo mais confortável.`}{" "}
                Quer mudar? Só muda se você confirmar.
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <TactileButton
                size="sm"
                variant="cobalt"
                isLoading={busy}
                data-testid="level-proposal-accept"
                onClick={() => void run(() => client.answerLevelProposal(true))}
              >
                Sim, mudar para {formatCefrBandLabel(proposal.to_level)}
              </TactileButton>
              <TactileButton
                size="sm"
                variant="outline"
                disabled={busy}
                data-testid="level-proposal-decline"
                onClick={() => void run(() => client.answerLevelProposal(false))}
              >
                Agora não
              </TactileButton>
            </div>
          </CardContent>
        </Card>
      )}

      {profile.goal_check && (
        <Card data-testid="goal-check-card">
          <CardContent className="space-y-3 p-4">
            <div className="flex items-start gap-2 text-sm font-bold text-ink-primary">
              <Flag className="mt-0.5 h-4 w-4 shrink-0 text-brand-emerald" aria-hidden="true" />
              <p>{profile.goal_check.message_pt}</p>
            </div>
            <div className="flex flex-wrap gap-2">
              <TactileButton size="sm" variant="primary" isLoading={busy} onClick={() => answerGoal("achieved")}>
                Alcancei
              </TactileButton>
              <TactileButton size="sm" variant="outline" disabled={busy} onClick={() => answerGoal("active")}>
                Ainda vale
              </TactileButton>
              <TactileButton size="sm" variant="ghost" disabled={busy} onClick={() => answerGoal("changed")}>
                Mudou
              </TactileButton>
            </div>
          </CardContent>
        </Card>
      )}

      {profile.motivation_prompt_due && (
        <Card data-testid="motivations-prompt-card">
          <CardContent className="space-y-3 p-4">
            <div className="flex items-start gap-2 text-sm font-bold text-ink-primary">
              <Heart className="mt-0.5 h-4 w-4 shrink-0 text-brand-coral" aria-hidden="true" />
              <p>Por que você quer aprender inglês? (opcional, uma razão por linha)</p>
            </div>
            <textarea
              rows={2}
              value={motivationsDraft}
              disabled={busy}
              data-testid="motivations-input"
              onChange={(evt) => setMotivationsDraft(evt.target.value)}
              placeholder="Ex.: conversar com colegas no trabalho"
              className="w-full rounded-xl border-2 border-slate-200 bg-white p-2.5 text-sm focus:border-brand-cobalt focus:outline-none"
            />
            <div className="flex flex-wrap gap-2">
              <TactileButton
                size="sm"
                variant="primary"
                isLoading={busy}
                disabled={motivationList.length === 0}
                data-testid="motivations-save"
                onClick={() => void run(() => client.updateMotivations(motivationList))}
              >
                Salvar
              </TactileButton>
              <TactileButton
                size="sm"
                variant="ghost"
                disabled={busy}
                data-testid="motivations-skip"
                onClick={() => void run(() => client.skipMotivations())}
              >
                Agora não
              </TactileButton>
            </div>
          </CardContent>
        </Card>
      )}

      {(profile.preference_reminder_pt || profile.explicit_choice_warning) && (
        <p
          data-testid="preference-note"
          className="rounded-xl border border-brand-amber/40 bg-brand-amber-soft/60 px-3.5 py-2 text-xs font-semibold text-ink-primary"
        >
          {profile.explicit_choice_warning ?? profile.preference_reminder_pt}
        </p>
      )}

      {error && (
        <p role="alert" className="text-xs font-semibold text-[#B91C1C]">
          {error}
        </p>
      )}

      <details className="rounded-2xl border-2 border-slate-200 bg-white px-4 py-3">
        <summary className="flex cursor-pointer items-center gap-2 text-sm font-extrabold text-ink-primary">
          <Compass className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
          Meu perfil
          {profile.personal_goal && (
            <span className="truncate text-xs font-semibold text-ink-muted">
              · objetivo: {profile.personal_goal.description}
            </span>
          )}
        </summary>

        <div className="mt-3 space-y-4 text-sm">
          <section className="space-y-2">
            <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
              Objetivo pessoal
            </p>
            <div className="grid gap-2 sm:grid-cols-[1fr_auto_auto]">
              <input
                value={goalDraft}
                disabled={busy}
                data-testid="goal-input"
                onChange={(evt) => setGoalDraft(evt.target.value)}
                placeholder={profile.personal_goal?.description ?? "Ex.: passar na entrevista em inglês"}
                className="rounded-xl border-2 border-slate-200 p-2 text-sm focus:border-brand-cobalt focus:outline-none"
              />
              <input
                type="date"
                value={goalDateDraft}
                disabled={busy}
                aria-label="Data-alvo (opcional)"
                onChange={(evt) => setGoalDateDraft(evt.target.value)}
                className="rounded-xl border-2 border-slate-200 p-2 text-sm"
              />
              <TactileButton
                size="sm"
                variant="cobalt"
                disabled={busy || goalDraft.trim().length < 3}
                data-testid="goal-save"
                onClick={() =>
                  void run(async () => {
                    const updated = await client.setPersonalGoal({
                      description: goalDraft.trim(),
                      target_date: goalDateDraft || null,
                    });
                    setGoalDraft("");
                    setGoalDateDraft("");
                    return updated;
                  })
                }
              >
                Definir
              </TactileButton>
            </div>
          </section>

          {!profile.motivation_prompt_due && (
            <section className="space-y-2">
              <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
                Minhas motivações
              </p>
              <textarea
                rows={2}
                value={motivationsDraft}
                disabled={busy}
                onChange={(evt) => setMotivationsDraft(evt.target.value)}
                className="w-full rounded-xl border-2 border-slate-200 p-2 text-sm focus:border-brand-cobalt focus:outline-none"
              />
              <TactileButton
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => void run(() => client.updateMotivations(motivationList))}
              >
                Salvar motivações
              </TactileButton>
            </section>
          )}

          <section className="space-y-2">
            <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
              Meu nível (você pode ajustar quando quiser)
            </p>
            <select
              value={profile.cefr_band ?? "B1"}
              disabled={busy}
              data-testid="level-select"
              onChange={(evt) =>
                void run(() => client.setLearnerLevel(evt.target.value as CefrBand))
              }
              className="w-full rounded-xl border-2 border-slate-200 bg-white p-2 text-sm"
            >
              {LEVEL_OPTIONS.map((band) => (
                <option key={band} value={band}>
                  {formatCefrBandLabel(band)} — {CEFR_BAND_DESCRIPTIONS[band]}
                </option>
              ))}
            </select>
          </section>

          <section className="space-y-2">
            <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
              Preferências
            </p>
            <label className="flex items-start gap-2 text-xs font-semibold text-ink-secondary">
              <input
                type="checkbox"
                className="mt-0.5"
                checked={profile.preferences.multiple_choice_only}
                disabled={busy}
                data-testid="pref-multiple-choice-only"
                onChange={(evt) =>
                  void run(() =>
                    client.updateLearnerPreferences({ multiple_choice_only: evt.target.checked }),
                  )
                }
              />
              Prefiro exercícios de escolha (sem precisar escrever uma frase minha)
            </label>
            {isTabSupport && (
              <label className="flex items-start gap-2 text-xs font-semibold text-ink-secondary">
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={profile.preferences.adaptations_disabled}
                  disabled={busy}
                  data-testid="pref-adaptations-disabled"
                  onChange={(evt) =>
                    void run(() =>
                      client.updateLearnerPreferences({ adaptations_disabled: evt.target.checked }),
                    )
                  }
                />
                Desligar as adaptações de apoio (você pode religar a qualquer momento)
              </label>
            )}
          </section>
        </div>
      </details>
    </div>
  );
}
