"use client";

import { useState } from "react";
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Layers,
  MessageSquareQuote,
  PauseCircle,
  Sparkles,
  Volume2,
} from "lucide-react";
import type { Modality, TabSessionAdaptationDTO } from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent } from "@/shared/ui/Card";

export interface CognitiveAidPanelProps {
  readonly adaptation: TabSessionAdaptationDTO;
  readonly producedTargetWords?: readonly string[];
  readonly onSelectSentenceStarter?: (starter: string) => void;
  readonly onSpeakText?: (text: string) => void;
  readonly speakingText?: string | null;
  readonly modality?: Modality;
  readonly className?: string;
}

const MAX_CLUSTER_ITEMS = 4;

function extractSpeakablePhrase(phrase: string, hintText?: string): string {
  if (hintText) {
    const exampleMatch = hintText.match(/Ex(?:\.[^:]*?)?:\s*"([^"]+)"/);
    if (exampleMatch && exampleMatch[1]) {
      return exampleMatch[1].trim();
    }
  }
  return phrase.replace(/\.\.\./g, "").replace(/\s+/g, " ").trim();
}

function speakWithBrowserFallback(text: string): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) {
    return;
  }
  try {
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "en-US";
    utterance.rate = 0.9;
    window.speechSynthesis.cancel();
    window.speechSynthesis.speak(utterance);
  } catch {
    // Graceful no-op in headless/restricted environments
  }
}

/**
 * Collapsible/docked TAB Cognitive Aid Panel for Block 2 (Speaking / Writing):
 * - Semantic clusters (Ha R04, <= 4 items per group; Sweller expertise-reversal & split-attention)
 * - Clickable sentence starters calibrated to CEFR level + PT-BR support & TTS audio for A1/A2
 * - Visual working-memory tracker of target words already produced (BrainSci R04)
 * - Gentle metacognitive reminder (Rotenberg R03)
 */
export function CognitiveAidPanel({
  adaptation,
  producedTargetWords = [],
  onSelectSentenceStarter,
  onSpeakText,
  speakingText = null,
  modality = "writing",
  className,
}: CognitiveAidPanelProps) {
  const [isExpanded, setIsExpanded] = useState<boolean>(true);
  const [revealedItemKey, setRevealedItemKey] = useState<string | null>(null);
  const [lastPickedStarter, setLastPickedStarter] = useState<string | null>(null);

  if (!adaptation.enabled) {
    return null;
  }

  const isBeginnerGloss =
    adaptation.show_l1_gloss ??
    (adaptation.cefr_band === "A1" || adaptation.cefr_band === "A2");

  const handleToggleItemCue = (clusterLabel: string, item: string) => {
    const key = `${clusterLabel}::${item}`;
    setRevealedItemKey((prev) => (prev === key ? null : key));
  };

  const handleStarterClick = (starter: string) => {
    setLastPickedStarter(starter);
    onSelectSentenceStarter?.(starter);
    if (
      modality === "speaking" &&
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      void navigator.clipboard.writeText(starter).catch(() => undefined);
    }
  };

  const triggerSpeak = (textToSpeak: string) => {
    if (!textToSpeak) {
      return;
    }
    if (onSpeakText) {
      onSpeakText(textToSpeak);
      return;
    }
    speakWithBrowserFallback(textToSpeak);
  };

  const activeStarterHint = lastPickedStarter
    ? adaptation.item_hints?.[lastPickedStarter]
    : undefined;
  const activeSpeakableStarter = lastPickedStarter
    ? extractSpeakablePhrase(lastPickedStarter, activeStarterHint)
    : "";

  return (
    <Card
      accent="cobalt"
      data-testid="cognitive-aid-panel"
      className={cn("overflow-hidden", className)}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-brand-cobalt/25 bg-white/80 px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-center gap-2">
          <Sparkles className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
          <h3 className="font-display text-sm font-extrabold text-ink-primary">
            Painel de Apoio Cognitivo (TAB)
          </h3>
          {adaptation.single_category_focus && (
            <Badge variant="cobalt">Foco único: {adaptation.single_category_focus}</Badge>
          )}
          {adaptation.single_channel_recommended && (
            <Badge variant="neutral">Canal único recomendado</Badge>
          )}
        </div>

        <button
          type="button"
          data-testid="cognitive-aid-toggle"
          aria-expanded={isExpanded}
          onClick={() => setIsExpanded((prev) => !prev)}
          className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-2.5 py-1 text-xs font-bold text-ink-secondary hover:border-brand-cobalt hover:text-[#0369A1] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt"
        >
          <span>{isExpanded ? "Recolher apoio" : "Mostrar apoio"}</span>
          {isExpanded ? (
            <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </button>
      </div>

      {isExpanded && (
        <CardContent className="space-y-4 pt-4">
          {adaptation.guidance_message_pt && (
            <p className="text-xs font-semibold leading-relaxed text-ink-secondary">
              {adaptation.guidance_message_pt}
            </p>
          )}

          {/* Metacognitive pause reminder (Rotenberg R03) */}
          <div
            data-testid="tab-metacognitive-reminder"
            className="flex items-center gap-2 rounded-xl border border-brand-amber/40 bg-brand-amber-soft/70 px-3.5 py-2.5 text-xs font-bold text-[#9A5200]"
          >
            <PauseCircle className="h-4 w-4 shrink-0 text-brand-amber" aria-hidden="true" />
            <span>Pausar e revisar evidências antes de enviar</span>
          </div>

          {/* Clickable Sentence Starters (BrainSci R02/R05) */}
          {adaptation.sentence_starters.length > 0 && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
                  <MessageSquareQuote className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>
                    Iniciadores de frase ({modality === "writing" ? "clique para inserir" : "clique para usar"})
                  </span>
                </span>
                {lastPickedStarter && (
                  <span
                    data-testid="starter-picked-feedback"
                    className="text-[11px] font-bold text-[#2B6B00]"
                  >
                    {modality === "writing"
                      ? "Inserido no rascunho"
                      : "Iniciador selecionado"}
                  </span>
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                {adaptation.sentence_starters.map((starter, index) => (
                  <button
                    key={`${starter}-${index}`}
                    type="button"
                    data-testid={`sentence-starter-${index}`}
                    onClick={() => handleStarterClick(starter)}
                    className={cn(
                      "rounded-xl border-2 px-3 py-1.5 text-left text-xs font-bold transition-colors",
                      "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                      lastPickedStarter === starter
                        ? "border-brand-emerald bg-brand-emerald-soft text-[#2B6B00]"
                        : "border-brand-cobalt/35 bg-white text-ink-primary hover:border-brand-cobalt hover:bg-brand-cobalt-soft/50",
                    )}
                  >
                    {starter}
                  </button>
                ))}
              </div>

              {lastPickedStarter && (modality === "speaking" || activeStarterHint) && (
                <div
                  data-testid="speaking-starter-card"
                  className="flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-brand-emerald/45 bg-white px-3.5 py-2.5"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <p className="text-[11px] font-extrabold uppercase tracking-wider text-[#2B6B00]">
                      {modality === "speaking"
                        ? "Modelo pronto para falar"
                        : "Significado e exemplo de apoio"}
                    </p>
                    <p className="text-xs font-bold text-ink-primary">
                      {activeStarterHint ??
                        `Complete com uma ideia curta após "${lastPickedStarter}"`}
                    </p>
                  </div>

                  {modality === "speaking" && activeSpeakableStarter && (
                    <button
                      type="button"
                      data-testid="speak-starter-button"
                      onClick={() => triggerSpeak(activeSpeakableStarter)}
                      className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border-2 border-brand-cobalt/40 bg-brand-cobalt-soft/60 px-3 py-1.5 text-xs font-extrabold text-[#0369A1] hover:border-brand-cobalt hover:bg-brand-cobalt-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt"
                    >
                      <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>
                        {speakingText === activeSpeakableStarter
                          ? "Ouvindo..."
                          : "Ouvir modelo"}
                      </span>
                    </button>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Semantic Clusters (Ha R04 <= 4 per group, Sweller split-attention click-to-reveal + L1 gloss for A1/A2) */}
          {adaptation.semantic_clusters.length > 0 && (
            <div className="space-y-2.5">
              <div className="flex items-center gap-1.5 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
                <Layers className="h-3.5 w-3.5" aria-hidden="true" />
                <span>
                  {isBeginnerGloss
                    ? "Grupos semânticos (toque em um termo para ver tradução e exemplo)"
                    : "Grupos semânticos (toque em um termo para ver exemplo e dica de uso)"}
                </span>
              </div>

              <div className="grid gap-3 sm:grid-cols-2">
                {adaptation.semantic_clusters.map((cluster) => {
                  const boundedItems = cluster.items.slice(0, MAX_CLUSTER_ITEMS);
                  const revealedForCluster = boundedItems.find(
                    (item) => revealedItemKey === `${cluster.category_label}::${item}`,
                  );
                  const revealedHint = revealedForCluster
                    ? adaptation.item_hints?.[revealedForCluster]
                    : undefined;
                  const speakableClusterItem = revealedForCluster
                    ? extractSpeakablePhrase(revealedForCluster, revealedHint)
                    : "";

                  return (
                    <div
                      key={cluster.category_label}
                      data-testid={`semantic-cluster-${cluster.category_label}`}
                      className="space-y-2 rounded-xl border border-slate-200 bg-white p-3"
                    >
                      <p className="text-xs font-extrabold text-ink-primary">
                        {cluster.category_label}
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {boundedItems.map((item) => {
                          const key = `${cluster.category_label}::${item}`;
                          const isRevealed = revealedItemKey === key;
                          const isUsed = producedTargetWords.some(
                            (word) => word.toLowerCase() === item.toLowerCase(),
                          );
                          return (
                            <button
                              key={item}
                              type="button"
                              aria-pressed={isRevealed}
                              data-testid={`cluster-item-${item}`}
                              onClick={() => handleToggleItemCue(cluster.category_label, item)}
                              className={cn(
                                "inline-flex items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-bold transition-colors",
                                "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                                isRevealed
                                  ? "border-brand-cobalt bg-brand-cobalt-soft text-[#0369A1]"
                                  : isUsed
                                    ? "border-brand-emerald/60 bg-brand-emerald-soft text-[#2B6B00]"
                                    : "border-slate-200 bg-surface-canvas text-ink-primary hover:border-brand-cobalt/60",
                              )}
                            >
                              {isUsed && (
                                <CheckCircle2
                                  className="h-3 w-3 text-brand-emerald"
                                  aria-hidden="true"
                                />
                              )}
                              <span>{item}</span>
                            </button>
                          );
                        })}
                      </div>

                      {revealedForCluster && (
                        <div
                          data-testid="semantic-cluster-contextual-hint"
                          className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-brand-cobalt/25 bg-brand-cobalt-soft/45 px-2.5 py-1.5 text-[11px] font-semibold text-[#0369A1]"
                        >
                          <span className="min-w-0 flex-1">
                            {revealedHint ??
                              (isBeginnerGloss ? (
                                <>
                                  Apoio ({cluster.category_label}): tente montar uma frase curta com{" "}
                                  <strong className="font-mono">&ldquo;{revealedForCluster}&rdquo;</strong>.
                                </>
                              ) : (
                                <>
                                  Use <strong className="font-mono">&ldquo;{revealedForCluster}&rdquo;</strong>{" "}
                                  ({cluster.category_label}) in a short, clear sentence.
                                </>
                              ))}
                          </span>

                          {modality === "speaking" && speakableClusterItem && (
                            <button
                              type="button"
                              data-testid="speak-cluster-item-button"
                              onClick={() => triggerSpeak(speakableClusterItem)}
                              className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-brand-cobalt/40 bg-white px-2 py-0.5 text-[11px] font-bold text-[#0369A1] hover:border-brand-cobalt"
                            >
                              <Volume2 className="h-3 w-3" aria-hidden="true" />
                              <span>Ouvir</span>
                            </button>
                          )}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* External working-memory support: target words already produced (BrainSci R04) */}
          <div
            data-testid="tab-produced-words-list"
            className="space-y-1.5 rounded-xl border border-slate-200 bg-white p-3"
          >
            <p className="text-[11px] font-extrabold uppercase tracking-wider text-ink-muted">
              Palavras-alvo já produzidas na sessão ({producedTargetWords.length})
            </p>
            {producedTargetWords.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {producedTargetWords.map((word) => (
                  <Badge key={word} variant="emerald">
                    <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                    <span>{word}</span>
                  </Badge>
                ))}
              </div>
            ) : (
              <p className="text-xs font-medium text-ink-muted">
                As palavras-alvo que você usar aparecerão aqui como registro visual de apoio.
              </p>
            )}
          </div>
        </CardContent>
      )}
    </Card>
  );
}
