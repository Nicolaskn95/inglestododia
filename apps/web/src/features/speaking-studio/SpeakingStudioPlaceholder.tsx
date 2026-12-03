"use client";

import { AudioLines, Mic, Volume2 } from "lucide-react";
import type { ProductionScenarioDTO } from "@/shared/api/contracts";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/Card";
import { TactileButton } from "@/shared/ui/TactileButton";

export interface SpeakingStudioPlaceholderProps {
  readonly scenario: ProductionScenarioDTO;
}

/**
 * Vertical slice shell for Speaking Studio (Milestone 2: Web Audio API capture
 * + Gemini 3.8 Flash-Lite TTS interviewer turns + multimodal fluency scoring).
 */
export function SpeakingStudioPlaceholder({
  scenario,
}: SpeakingStudioPlaceholderProps) {
  const minSec = scenario.turn_duration_target_sec?.min_sec ?? 30;
  const maxSec = scenario.turn_duration_target_sec?.max_sec ?? 90;

  return (
    <Card data-testid="speaking-studio-placeholder" accent="cobalt">
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-brand-cobalt text-white">
              <Mic className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <CardTitle className="text-base">Speaking Studio</CardTitle>
              <p className="text-xs font-semibold text-ink-secondary">
                Interlocutor: {scenario.interviewer_persona}
              </p>
            </div>
          </div>

          <Badge variant="cobalt">Turnos de {minSec}–{maxSec}s · Fatia 2</Badge>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="rounded-2xl border-2 border-white/80 bg-white p-4">
          <div className="mb-2 flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-brand-cobalt">
            <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Prompt de voz do interlocutor (TTS)</span>
          </div>
          <p className="text-[15px] font-semibold leading-relaxed text-ink-primary">
            &ldquo;{scenario.opening_prompt}&rdquo;
          </p>
          <p className="mt-2 text-xs text-ink-muted">
            Estilo vocal previsto: {scenario.tts_style}
          </p>
        </div>

        <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed border-brand-cobalt/35 bg-white/75 p-6 text-center">
          <div className="inline-flex h-14 w-14 items-center justify-center rounded-full bg-brand-cobalt-soft text-brand-cobalt">
            <AudioLines className="h-7 w-7" aria-hidden="true" />
          </div>
          <div className="space-y-1">
            <p className="font-display text-sm font-extrabold text-ink-primary">
              Captura Web Audio API pronta para a Fatia Vertical 2
            </p>
            <p className="mx-auto max-w-md text-xs leading-relaxed text-ink-secondary">
              Na Fatia 2, seu turno em áudio (.webm/.wav) será enviado diretamente ao{" "}
              <code className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[11px]">
                gemini-4-hydrogen
              </code>{" "}
              para avaliar transcrição fiel, pausas de hesitação e lacunas reais sem correção direta na 1ª tentativa.
            </p>
          </div>
          <TactileButton
            variant="cobalt"
            size="md"
            disabled
            leftIcon={<Mic className="h-4 w-4" aria-hidden="true" />}
          >
            Gravar resposta em áudio (Fatia 2)
          </TactileButton>
        </div>
      </CardContent>
    </Card>
  );
}
