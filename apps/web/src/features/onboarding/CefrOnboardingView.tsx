"use client";

import { useCallback, useMemo, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Brain,
  CheckCircle2,
  FastForward,
  LogOut,
  PenLine,
  Send,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useOptionalAuth } from "@/features/auth/AuthContext";
import { countEnglishWords } from "@/features/writing-editor/WritingEditorSurface";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import type {
  CefrBand,
  CefrOnboardingResponse,
  CognitiveProfile,
} from "@/shared/api/contracts";
import { CEFR_BAND_DESCRIPTIONS, formatCefrBandLabel } from "@/shared/lib/cefr-labels";
import { cn } from "@/shared/lib/cn";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  TactileButton,
} from "@/shared/ui";
import { CefrResultCard } from "./CefrResultCard";
import { TabProfileChoiceCard } from "./TabProfileChoiceCard";
import {
  DEFAULT_ONBOARDING_TASK_PROMPT,
  ONBOARDING_PROMPT_GUIDANCE_PT,
} from "./onboarding-prompts";

export interface CefrOnboardingViewProps {
  readonly apiClient?: ApiClientPort;
}

const TARGET_HIGH_CONFIDENCE_WORDS = 50;
const MIN_ONBOARDING_WORDS = 5;
const MIN_ONBOARDING_CHARS = 10;
const CEFR_BAND_OPTIONS: readonly CefrBand[] = [
  "pre_A1",
  "A1",
  "A2",
  "B1",
  "B2",
  "C1",
  "C2",
] as const;

export function CefrOnboardingView({ apiClient }: CefrOnboardingViewProps) {
  const router = useRouter();
  const auth = useOptionalAuth();
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);

  const [responseText, setResponseText] = useState<string>("");
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [assessmentResult, setAssessmentResult] =
    useState<CefrOnboardingResponse | null>(null);
  const [isEnteringDashboard, setIsEnteringDashboard] = useState<boolean>(false);
  const [enterError, setEnterError] = useState<string | null>(null);
  const [isLoggingOut, setIsLoggingOut] = useState<boolean>(false);

  const [showSkipPanel, setShowSkipPanel] = useState<boolean>(false);
  const [skipBand, setSkipBand] = useState<CefrBand>("B1");
  const [skipProfile, setSkipProfile] = useState<CognitiveProfile>(
    auth?.user?.cognitive_profile ?? "standard",
  );
  const [isSkipping, setIsSkipping] = useState<boolean>(false);
  const [skipError, setSkipError] = useState<string | null>(null);

  const trimmedResponse = responseText.trim();
  const wordCount = countEnglishWords(responseText);
  const canSubmit =
    (wordCount >= MIN_ONBOARDING_WORDS ||
      trimmedResponse.length >= MIN_ONBOARDING_CHARS) &&
    !isSubmitting;

  const progressPct = Math.min(
    100,
    Math.round((wordCount / TARGET_HIGH_CONFIDENCE_WORDS) * 100),
  );

  const confidenceTier: "low" | "medium" | "high" =
    wordCount < 20 ? "low" : wordCount < 50 ? "medium" : "high";

  const handleSubmit = useCallback(
    async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      if (!canSubmit) {
        return;
      }

      setIsSubmitting(true);
      setSubmitError(null);

      try {
        const result = await client.submitCefrOnboarding({
          input_modality: "text",
          task_prompt: DEFAULT_ONBOARDING_TASK_PROMPT,
          user_response: trimmedResponse,
        });
        // Keep the result card visible until the user explicitly clicks "Entrar no Dashboard".
        setAssessmentResult(result);
      } catch (error: unknown) {
        if (error instanceof ApiClientError) {
          setSubmitError(error.message);
        } else if (error instanceof Error) {
          setSubmitError(error.message);
        } else {
          setSubmitError(
            "Não foi possível concluir seu diagnóstico CEFR neste momento. Tente novamente.",
          );
        }
      } finally {
        setIsSubmitting(false);
      }
    },
    [canSubmit, client, trimmedResponse],
  );

  const handleEnterDashboard = useCallback(
    async (selectedProfile: CognitiveProfile = "standard") => {
      if (isEnteringDashboard) {
        return;
      }
      setIsEnteringDashboard(true);
      setEnterError(null);
      try {
        if (auth && typeof auth.updatePreferences === "function") {
          await auth.updatePreferences(selectedProfile);
        } else {
          await client.updatePreferences({ cognitive_profile: selectedProfile });
        }
        if (auth) {
          await auth.refreshMe();
        }
        router.push("/");
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível atualizar sua sessão antes de entrar no dashboard.";
        setEnterError(message);
      } finally {
        setIsEnteringDashboard(false);
      }
    },
    [auth, client, isEnteringDashboard, router],
  );

  const handleLogout = useCallback(async () => {
    if (!auth || isLoggingOut) {
      return;
    }
    setIsLoggingOut(true);
    try {
      await auth.logout();
      router.replace("/login");
    } finally {
      setIsLoggingOut(false);
    }
  }, [auth, isLoggingOut, router]);

  const handleConfirmSkip = useCallback(async () => {
    if (isSkipping) {
      return;
    }
    setIsSkipping(true);
    setSkipError(null);
    const req = {
      cefr_band: skipBand,
      cognitive_profile: skipProfile,
    };
    try {
      if (auth && typeof auth.skipOnboarding === "function") {
        await auth.skipOnboarding(req);
      } else if (typeof client.skipCefrOnboarding === "function") {
        await client.skipCefrOnboarding(req);
      } else {
        throw new Error("Endpoint de pular nivelamento indisponível.");
      }
      router.push("/");
    } catch (error: unknown) {
      const message =
        error instanceof ApiClientError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Não foi possível pular o nivelamento agora. Tente novamente.";
      setSkipError(message);
    } finally {
      setIsSkipping(false);
    }
  }, [auth, client, isSkipping, router, skipBand, skipProfile]);

  return (
    <div
      data-testid="cefr-onboarding-view"
      className="min-h-screen bg-surface-canvas pb-14"
    >
      <header className="border-b-2 border-slate-200/80 bg-white/95 backdrop-blur-sm">
        <div className="mx-auto flex max-w-4xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl border-b-4 border-brand-emerald-dark bg-brand-emerald text-white shadow-sm">
              <Brain className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-lg font-extrabold tracking-tight text-ink-primary sm:text-xl">
                  Nivelamento CEFR Inicial
                </h1>
                <Badge variant="cobalt">Diagnóstico Único</Badge>
              </div>
              <p className="text-xs font-semibold text-ink-muted">
                Calibração inicial para personalizar seu plano FSRS e cenários i+1
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            {!assessmentResult && !showSkipPanel && (
              <TactileButton
                type="button"
                variant="outline"
                size="sm"
                data-testid="skip-onboarding-header-button"
                disabled={isSubmitting}
                onClick={() => {
                  setSkipError(null);
                  setShowSkipPanel(true);
                }}
                leftIcon={<FastForward className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Pular nivelamento
              </TactileButton>
            )}
            {auth?.status === "authenticated" && auth.user && (
              <>
                <span className="text-xs font-bold text-ink-secondary">
                  {auth.user.display_name || auth.user.username}
                </span>
                <TactileButton
                  type="button"
                  variant="outline"
                  size="sm"
                  data-testid="logout-button"
                  isLoading={isLoggingOut}
                  onClick={() => void handleLogout()}
                  leftIcon={<LogOut className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  Sair
                </TactileButton>
              </>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-3xl space-y-6 px-4 pt-6 sm:px-6 sm:pt-8">
        {assessmentResult ? (
          <>
            {enterError && (
              <div
                role="alert"
                data-testid="onboarding-enter-error-banner"
                className="flex items-start gap-2.5 rounded-2xl border-2 border-brand-coral/50 bg-brand-coral-soft px-4 py-3 text-xs font-bold text-[#B91C1C]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{enterError}</span>
              </div>
            )}
            <CefrResultCard
              result={assessmentResult}
              initialCognitiveProfile={auth?.user?.cognitive_profile ?? "standard"}
              onEnterDashboard={handleEnterDashboard}
              isNavigating={isEnteringDashboard}
            />
          </>
        ) : showSkipPanel ? (
          <div data-testid="onboarding-skip-panel" className="space-y-6 animate-pop-in">
            <Card accent="amber">
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <Badge variant="amber">Entrada Direta</Badge>
                    <CardTitle className="mt-1 text-lg sm:text-xl">
                      Pular Nivelamento Escrito
                    </CardTitle>
                  </div>
                </div>
                <CardDescription>
                  Você pode entrar direto no painel escolhendo um nível inicial aproximado — o sistema ajustará sua fila FSRS e cenários i+1 naturalmente conforme suas sessões.
                </CardDescription>
              </CardHeader>

              <CardContent className="space-y-4">
                <div className="space-y-2">
                  <p className="text-xs font-extrabold uppercase tracking-wider text-ink-muted">
                    Qual nível melhor descreve seu ponto de partida hoje?
                  </p>
                  <div
                    role="radiogroup"
                    aria-label="Nível inicial aproximado"
                    className="grid grid-cols-2 gap-2.5 sm:grid-cols-3"
                  >
                    {CEFR_BAND_OPTIONS.map((band) => {
                      const selected = skipBand === band;
                      return (
                        <button
                          key={band}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          data-testid={`skip-band-option-${band}`}
                          onClick={() => setSkipBand(band)}
                          className={cn(
                            "rounded-2xl border-2 border-b-4 p-3 text-left transition-all duration-100",
                            "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                            selected
                              ? "border-brand-cobalt bg-white shadow-card-cobalt"
                              : "border-slate-200 border-b-slate-300 bg-white/80 hover:border-slate-300",
                          )}
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-display text-sm font-extrabold text-ink-primary">
                              {formatCefrBandLabel(band)}
                            </span>
                            {band === "B1" && (
                              <Badge variant="neutral">Padrão</Badge>
                            )}
                          </div>
                          <p className="mt-1 text-[11px] font-medium leading-snug text-ink-secondary">
                            {CEFR_BAND_DESCRIPTIONS[band]}
                          </p>
                        </button>
                      );
                    })}
                  </div>
                </div>
              </CardContent>
            </Card>

            <TabProfileChoiceCard
              selectedProfile={skipProfile}
              onChange={setSkipProfile}
            />

            {skipError && (
              <div
                role="alert"
                data-testid="onboarding-skip-error-banner"
                className="flex items-start gap-2.5 rounded-2xl border-2 border-brand-coral/50 bg-brand-coral-soft px-4 py-3 text-xs font-bold text-[#B91C1C]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{skipError}</span>
              </div>
            )}

            <div className="flex flex-col-reverse items-stretch justify-between gap-3 rounded-2xl border-2 border-slate-200 bg-white p-5 shadow-card sm:flex-row sm:items-center">
              <TactileButton
                type="button"
                variant="outline"
                size="md"
                data-testid="cancel-skip-onboarding-button"
                disabled={isSkipping}
                onClick={() => setShowSkipPanel(false)}
                leftIcon={<ArrowLeft className="h-4 w-4" aria-hidden="true" />}
              >
                Voltar para o teste
              </TactileButton>

              <TactileButton
                type="button"
                variant="primary"
                size="lg"
                data-testid="confirm-skip-onboarding-button"
                isLoading={isSkipping}
                onClick={() => void handleConfirmSkip()}
                rightIcon={<ArrowRight className="h-5 w-5" aria-hidden="true" />}
              >
                Confirmar e ir para o Dashboard
              </TactileButton>
            </div>
          </div>
        ) : (
          <form onSubmit={handleSubmit} noValidate className="space-y-6">
            {/* Prompt Card */}
            <Card accent="cobalt">
              <CardHeader className="pb-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Sparkles className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
                    <CardTitle className="text-base">
                      Desafio de Produção Escrita em Inglês
                    </CardTitle>
                  </div>
                  <Badge variant="amber" className="gap-1">
                    <ShieldAlert className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Sem corretor automático</span>
                  </Badge>
                </div>
                <CardDescription>
                  Escreva diretamente em inglês sem usar tradutores ou corretores. Isso revela seu nível real para calibrar seu treino.
                </CardDescription>
              </CardHeader>

              <CardContent className="space-y-4">
                <div
                  data-testid="onboarding-task-prompt"
                  className="rounded-xl border-2 border-brand-cobalt/35 bg-white p-4 text-[15px] font-bold leading-relaxed text-ink-primary"
                >
                  {DEFAULT_ONBOARDING_TASK_PROMPT}
                </div>

                <div className="rounded-xl border border-slate-200/80 bg-white/80 p-3.5">
                  <p className="text-xs font-extrabold uppercase tracking-wide text-ink-muted">
                    O que incluir na sua resposta (em inglês):
                  </p>
                  <ul className="mt-2 space-y-1 text-xs font-semibold text-ink-secondary">
                    {ONBOARDING_PROMPT_GUIDANCE_PT.map((tip) => (
                      <li key={tip} className="flex items-start gap-2">
                        <span aria-hidden="true" className="text-brand-cobalt">
                          &bull;
                        </span>
                        <span>{tip}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </CardContent>
            </Card>

            {/* Writing Area */}
            <Card>
              <CardHeader className="border-b border-slate-100 pb-3.5">
                <div className="flex items-center gap-2">
                  <span className="inline-flex h-8 w-8 items-center justify-center rounded-xl bg-brand-cobalt-soft text-brand-cobalt">
                    <PenLine className="h-4 w-4" aria-hidden="true" />
                  </span>
                  <div>
                    <CardTitle className="text-base">Sua Amostra em Inglês</CardTitle>
                    <CardDescription className="text-xs">
                      Recomendamos entre 40 e 80 palavras (mínimo de 5 palavras para iniciantes A1).
                    </CardDescription>
                  </div>
                </div>
              </CardHeader>

              <CardContent className="space-y-4 pt-4">
                <label htmlFor="onboarding-response-textarea" className="sr-only">
                  Escreva sua apresentação em inglês para o nivelamento CEFR
                </label>
                <textarea
                  id="onboarding-response-textarea"
                  data-testid="onboarding-response-textarea"
                  value={responseText}
                  disabled={isSubmitting}
                  onChange={(event) => {
                    setResponseText(event.target.value);
                    setSubmitError(null);
                  }}
                  spellCheck={false}
                  autoCorrect="off"
                  autoCapitalize="off"
                  autoComplete="off"
                  rows={8}
                  placeholder="Write directly in English about yourself, your daily routine, and your goals for the next six months..."
                  className={cn(
                    "w-full resize-y rounded-2xl border-2 border-slate-200 bg-white p-4 text-[15px] leading-relaxed text-ink-primary placeholder:text-slate-400",
                    "focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15",
                    "disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-ink-muted",
                  )}
                />

                {/* Live Word Count & Statistical Confidence Indicator */}
                <div className="space-y-2">
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      style={{ width: `${progressPct}%` }}
                      className={cn(
                        "h-full rounded-full transition-all duration-200",
                        confidenceTier === "high"
                          ? "bg-brand-emerald"
                          : confidenceTier === "medium"
                            ? "bg-brand-cobalt"
                            : "bg-brand-amber",
                      )}
                    />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                    <span
                      data-testid="onboarding-word-count"
                      className="font-bold text-ink-secondary tabular-nums-strict"
                    >
                      <strong className="text-ink-primary">{wordCount}</strong>{" "}
                      {wordCount === 1 ? "palavra" : "palavras"} (meta ideal: 50+)
                    </span>

                    <div data-testid="onboarding-confidence-indicator">
                      {confidenceTier === "low" && (
                        <Badge variant="amber">
                          Confiança reduzida · tente escrever 40–50+ palavras
                        </Badge>
                      )}
                      {confidenceTier === "medium" && (
                        <Badge variant="cobalt">
                          Quase lá · 50+ palavras garantem alta confiança
                        </Badge>
                      )}
                      {confidenceTier === "high" && (
                        <Badge variant="emerald">
                          <CheckCircle2 className="h-3.5 w-3.5" aria-hidden="true" />
                          <span>Amostra ideal para diagnóstico preciso!</span>
                        </Badge>
                      )}
                    </div>
                  </div>
                </div>

                {isSubmitting && (
                  <div
                    role="status"
                    data-testid="onboarding-loading-banner"
                    className="flex items-center gap-3 rounded-xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/55 px-4 py-3 text-xs font-bold text-[#0369A1]"
                  >
                    <div className="h-4 w-4 shrink-0 animate-spin rounded-full border-2 border-brand-cobalt/30 border-t-brand-cobalt" />
                    <span>
                      Analisando sua amostra linguística pelos 4 critérios CEFR e calibrando seu plano...
                    </span>
                  </div>
                )}

                {submitError && (
                  <div
                    role="alert"
                    data-testid="onboarding-error-banner"
                    className="flex items-start gap-2.5 rounded-xl border-2 border-brand-coral/50 bg-brand-coral-soft px-3.5 py-2.5 text-xs font-bold text-[#B91C1C]"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{submitError}</span>
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                  <TactileButton
                    type="button"
                    variant="outline"
                    size="md"
                    data-testid="skip-onboarding-button"
                    disabled={isSubmitting}
                    onClick={() => {
                      setSkipError(null);
                      setShowSkipPanel(true);
                    }}
                    leftIcon={<FastForward className="h-4 w-4" aria-hidden="true" />}
                  >
                    Pular nivelamento por enquanto
                  </TactileButton>

                  <TactileButton
                    type="submit"
                    variant="primary"
                    size="lg"
                    data-testid="onboarding-submit-button"
                    isLoading={isSubmitting}
                    disabled={!canSubmit}
                    rightIcon={<Send className="h-4 w-4" aria-hidden="true" />}
                  >
                    {isSubmitting
                      ? "Avaliando meu nível..."
                      : "Concluir Nivelamento CEFR"}
                  </TactileButton>
                </div>
              </CardContent>
            </Card>
          </form>
        )}
      </main>
    </div>
  );
}
