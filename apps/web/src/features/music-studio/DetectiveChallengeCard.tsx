"use client";

import { useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Lightbulb,
  Mic,
  Search,
  Send,
  Sparkles,
  Volume2,
} from "lucide-react";
import { ApiClientError, type ApiClientPort } from "@/shared/api/client";
import type {
  GamificationSnapshot,
  MusicAttemptResponse,
  MusicExcerptViewDTO,
  MusicTargetType,
} from "@/shared/api/contracts";
import { cn } from "@/shared/lib/cn";
import { Badge, Card, CardContent, TactileButton } from "@/shared/ui";

const TARGET_TYPE_LABELS: Readonly<Record<MusicTargetType, string>> = {
  phrasal_verb: "Phrasal Verb",
  idiom: "Expressão Idiomática",
  slang: "Gíria / Informal",
  collocation: "Colocação Natural",
};

export interface DetectiveChallengeCardProps {
  readonly excerpt: MusicExcerptViewDTO;
  readonly activeTimeSec?: number | null;
  readonly replaysCount?: number;
  readonly tabModeActive?: boolean;
  readonly apiClient: ApiClientPort;
  readonly onAttemptResolved: (
    excerptId: string,
    result: MusicAttemptResponse,
  ) => void;
  readonly onPracticeCompleted?: (
    excerptId: string,
    gamification: GamificationSnapshot,
    sentence: string,
  ) => void;
}

export function DetectiveChallengeCard({
  excerpt,
  activeTimeSec = null,
  replaysCount = 0,
  tabModeActive = false,
  apiClient,
  onAttemptResolved,
  onPracticeCompleted,
}: DetectiveChallengeCardProps) {
  const [selectedIndex, setSelectedIndex] = useState<number | null>(
    excerpt.completed && excerpt.challenge.correctIndex !== undefined
      ? (excerpt.challenge.correctIndex ?? null)
      : null,
  );
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [attemptResult, setAttemptResult] = useState<MusicAttemptResponse | null>(
    excerpt.completed &&
      excerpt.challenge.correctIndex !== null &&
      excerpt.challenge.correctIndex !== undefined
      ? {
          excerpt_id: excerpt.excerpt_id,
          is_correct: Boolean(excerpt.last_is_correct),
          selected_index: excerpt.challenge.correctIndex,
          correct_index: excerpt.challenge.correctIndex,
          context_clue: excerpt.challenge.contextClue ?? "",
          form_note: excerpt.challenge.formNote ?? "",
          spoken_to_standard: excerpt.spokenToStandard,
          xp_awarded: 0,
          fsrs_unit_id: excerpt.saved_fsrs_unit_id,
          fsrs_skipped_reason: null,
          gamification: {
            current_streak_days: 0,
            longest_streak_days: 0,
            total_xp: 0,
            daily_xp_today: 0,
            daily_goal_xp: 100,
            completed_today: false,
            last_active_local_date: null,
          },
        }
      : null,
  );

  const [practiceSentence, setPracticeSentence] = useState<string>(
    excerpt.practice_sentence || "",
  );
  const [isSubmittingPractice, setIsSubmittingPractice] = useState<boolean>(false);
  const [practiceFeedback, setPracticeFeedback] = useState<{
    readonly accepted: boolean;
    readonly message: string;
  } | null>(
    excerpt.practice_completed
      ? {
          accepted: true,
          message: "Prática opcional registrada para este trecho!",
        }
      : null,
  );

  const lastExcerptIdRef = useRef<string>(excerpt.excerpt_id);

  useEffect(() => {
    setSelectedIndex(
      excerpt.completed && excerpt.challenge.correctIndex !== undefined
        ? (excerpt.challenge.correctIndex ?? null)
        : null,
    );
    setAttemptResult(
      excerpt.completed &&
        excerpt.challenge.correctIndex !== null &&
        excerpt.challenge.correctIndex !== undefined
        ? {
            excerpt_id: excerpt.excerpt_id,
            is_correct: Boolean(excerpt.last_is_correct),
            selected_index: excerpt.challenge.correctIndex,
            correct_index: excerpt.challenge.correctIndex,
            context_clue: excerpt.challenge.contextClue ?? "",
            form_note: excerpt.challenge.formNote ?? "",
            spoken_to_standard: excerpt.spokenToStandard,
            xp_awarded: 0,
            fsrs_unit_id: excerpt.saved_fsrs_unit_id,
            fsrs_skipped_reason: null,
            gamification: {
              current_streak_days: 0,
              longest_streak_days: 0,
              total_xp: 0,
              daily_xp_today: 0,
              daily_goal_xp: 100,
              completed_today: false,
              last_active_local_date: null,
            },
          }
        : null,
    );
    const sameExcerpt = lastExcerptIdRef.current === excerpt.excerpt_id;
    lastExcerptIdRef.current = excerpt.excerpt_id;
    setPracticeSentence(excerpt.practice_sentence || "");
    // Keep the server's feedback when the parent only refreshed the same excerpt.
    setPracticeFeedback((prev) =>
      sameExcerpt && prev !== null
        ? prev
        : excerpt.practice_completed
          ? { accepted: true, message: "Prática opcional registrada para este trecho!" }
          : null,
    );
    setSubmitError(null);
  }, [excerpt]);

  const handleSubmitChoice = async (optionIdx: number) => {
    setSelectedIndex(optionIdx);
    if (!apiClient.submitMusicAttempt) {
      return;
    }
    setIsSubmitting(true);
    setSubmitError(null);
    try {
      const response = await apiClient.submitMusicAttempt(excerpt.excerpt_id, {
        selected_index: optionIdx,
        replays_count: replaysCount,
        save_to_fsrs: true,
      });
      setAttemptResult(response);
      onAttemptResolved(excerpt.excerpt_id, response);
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Não foi possível validar sua resposta agora.";
      setSubmitError(msg);
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleShadowingDone = async () => {
    if (!apiClient.submitMusicPractice) {
      return;
    }
    setIsSubmittingPractice(true);
    try {
      const resp = await apiClient.submitMusicPractice(excerpt.excerpt_id, {
        mode: "shadowing",
      });
      setPracticeFeedback({ accepted: resp.accepted, message: resp.feedback_pt });
      onPracticeCompleted?.(excerpt.excerpt_id, resp.gamification, practiceSentence);
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : "Não foi possível registrar a repetição.";
      setPracticeFeedback({ accepted: false, message: msg });
    } finally {
      setIsSubmittingPractice(false);
    }
  };

  const handleSubmitPracticeSentence = async () => {
    if (!apiClient.submitMusicPractice || !practiceSentence.trim()) {
      return;
    }
    setIsSubmittingPractice(true);
    try {
      const resp = await apiClient.submitMusicPractice(excerpt.excerpt_id, {
        mode: "written",
        sentence: practiceSentence.trim(),
      });
      setPracticeFeedback({ accepted: resp.accepted, message: resp.feedback_pt });
      if (resp.accepted) {
        onPracticeCompleted?.(excerpt.excerpt_id, resp.gamification, practiceSentence.trim());
      }
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : "Erro ao validar sua frase opcional.";
      setPracticeFeedback({ accepted: false, message: msg });
    } finally {
      setIsSubmittingPractice(false);
    }
  };

  const revealed = attemptResult !== null;

  return (
    <div className="space-y-4" data-testid={`detective-challenge-${excerpt.excerpt_id}`}>
      {/* Isolated Excerpt Lyrics Window (Sweller: only 2-4 lines, zero full-song overload) */}
      <Card accent="cobalt">
        <CardContent className="space-y-3 p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="cobalt">{TARGET_TYPE_LABELS[excerpt.target_type]}</Badge>
              <Badge variant="neutral">CEFR {excerpt.cefr_band}</Badge>
              <Badge variant="amber" data-testid="music-target-phrase">
                Alvo: &ldquo;{excerpt.target_phrase}&rdquo;
              </Badge>
            </div>
            {tabModeActive && (
              <span className="text-[11px] font-bold text-ink-muted">
                Foco único · 2–4 versos por vez
              </span>
            )}
          </div>

          <div
            data-testid="music-excerpt-lines"
            className="space-y-2 rounded-2xl border-2 border-slate-200/80 bg-surface-canvas p-4"
          >
            {excerpt.lines.map((line, idx) => {
              const nextLine = excerpt.lines[idx + 1];
              const isSungNow =
                activeTimeSec !== null &&
                activeTimeSec >= line.time - 0.3 &&
                (nextLine ? activeTimeSec < nextLine.time - 0.2 : activeTimeSec <= excerpt.endSeconds);
              return (
                <div
                  key={`${line.time}-${idx}`}
                  className={cn(
                    "flex items-baseline gap-2.5 rounded-xl px-2.5 py-1.5 transition-colors",
                    isSungNow
                      ? "bg-brand-cobalt-soft font-bold text-[#0369A1]"
                      : "text-ink-primary",
                  )}
                >
                  <span className="shrink-0 font-mono text-[11px] font-bold text-ink-muted tabular-nums-strict">
                    {line.time.toFixed(1)}s
                  </span>
                  <span className="font-display text-base font-bold leading-snug">
                    {line.text}
                  </span>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {/* Detective Context-Inference Challenge (Slamecka & Graf + Hulstijn) */}
      <Card>
        <CardContent className="space-y-4 p-4 sm:p-5">
          <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
            <Search className="h-4 w-4" aria-hidden="true" />
            <span>Detetive de Contexto — Infira antes da resposta</span>
          </div>

          <p
            data-testid="music-challenge-question"
            className="font-display text-base font-extrabold leading-snug text-ink-primary"
          >
            {excerpt.challenge.question}
          </p>

          <div className="grid gap-2.5" role="group" aria-label="Alternativas do desafio">
            {excerpt.challenge.options.map((optionText, idx) => {
              const isPicked = selectedIndex === idx;
              const isCorrectOption = revealed && attemptResult.correct_index === idx;
              const isWrongPicked =
                revealed && isPicked && attemptResult.correct_index !== idx;

              return (
                <button
                  key={`${idx}-${optionText}`}
                  type="button"
                  disabled={isSubmitting || (revealed && attemptResult.is_correct)}
                  data-testid={`music-option-${idx}`}
                  aria-pressed={isPicked}
                  onClick={() => void handleSubmitChoice(idx)}
                  className={cn(
                    "flex items-center gap-3 rounded-2xl border-2 p-3.5 text-left transition-all",
                    "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-cobalt",
                    isCorrectOption
                      ? "border-brand-emerald bg-brand-emerald-soft text-[#2B6B00]"
                      : isWrongPicked
                        ? "border-brand-amber bg-brand-amber-soft/75 text-[#9A5200]"
                        : isPicked
                          ? "border-brand-cobalt bg-brand-cobalt-soft text-[#0369A1]"
                          : "border-slate-200 bg-white text-ink-primary hover:border-brand-cobalt/60 hover:bg-slate-50/70",
                  )}
                >
                  <span
                    className={cn(
                      "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-xl text-xs font-extrabold",
                      isCorrectOption
                        ? "bg-brand-emerald text-white"
                        : isWrongPicked
                          ? "bg-brand-amber text-white"
                          : "bg-slate-100 text-ink-secondary",
                    )}
                  >
                    {String.fromCharCode(65 + idx)}
                  </span>
                  <span className="text-sm font-semibold leading-snug">{optionText}</span>
                </button>
              );
            })}
          </div>

          {submitError && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border-2 border-brand-coral/40 bg-brand-coral-soft px-3.5 py-2.5 text-xs font-bold text-[#B91C1C]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{submitError}</span>
            </div>
          )}

          {revealed && (
            <div
              data-testid="music-challenge-reveal"
              className="space-y-3 rounded-2xl border-2 border-brand-emerald/45 bg-brand-emerald-soft/40 p-4 animate-pop-in"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <CheckCircle2
                    className={cn(
                      "h-5 w-5",
                      attemptResult.is_correct ? "text-brand-emerald" : "text-brand-amber",
                    )}
                    aria-hidden="true"
                  />
                  <span className="font-display text-sm font-extrabold text-ink-primary">
                    {attemptResult.is_correct
                      ? "Boa dedução! Memória contextual ativada."
                      : "Quase! Veja como o contexto revela o sentido:"}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {attemptResult.xp_awarded > 0 && (
                    <Badge variant="emerald">+{attemptResult.xp_awarded} XP</Badge>
                  )}
                  {attemptResult.fsrs_unit_id && (
                    <Badge variant="cobalt" data-testid="music-fsrs-saved-badge">
                      Salvo no FSRS
                    </Badge>
                  )}
                </div>
              </div>

              {attemptResult.fsrs_skipped_reason && (
                <p className="text-[11px] font-semibold text-ink-secondary">
                  {attemptResult.fsrs_skipped_reason}
                </p>
              )}

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="rounded-xl border border-slate-200 bg-white p-3">
                  <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-[#2B6B00]">
                    <Lightbulb className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Pista do Contexto</span>
                  </div>
                  <p
                    data-testid="music-context-clue"
                    className="mt-1 text-xs leading-relaxed text-ink-primary"
                  >
                    {attemptResult.context_clue}
                  </p>
                </div>

                <div className="rounded-xl border border-slate-200 bg-white p-3">
                  <div className="flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                    <BookOpen className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Focus on Form</span>
                  </div>
                  <p
                    data-testid="music-form-note"
                    className="mt-1 text-xs leading-relaxed text-ink-primary"
                  >
                    {attemptResult.form_note}
                  </p>
                </div>
              </div>

              {attemptResult.spoken_to_standard.length > 0 && (
                <div
                  data-testid="music-spoken-to-standard"
                  className="rounded-xl border border-brand-cobalt/30 bg-white p-3"
                >
                  <div className="mb-2 flex items-center gap-1.5 text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                    <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Fala Cantada &rarr; Escrita Padrão</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {attemptResult.spoken_to_standard.map((pair, idx) => (
                      <div
                        key={`${pair.spoken}-${idx}`}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-brand-cobalt/25 bg-brand-cobalt-soft/50 px-2.5 py-1 text-xs font-bold text-ink-primary"
                      >
                        <span className="text-[#9A5200]">&ldquo;{pair.spoken}&rdquo;</span>
                        <span aria-hidden="true">&rarr;</span>
                        <span className="text-[#0369A1]">&ldquo;{pair.standard}&rdquo;</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {/* Optional low-pressure Listen-and-Sing + Sentence practice (Ludke et al. 2014) */}
              <div className="space-y-2.5 rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 text-xs font-extrabold text-ink-primary">
                    <Sparkles className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
                    <span>Fixação opcional (sem obrigação)</span>
                  </span>
                  <TactileButton
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={isSubmittingPractice}
                    data-testid="music-shadowing-button"
                    onClick={() => void handleShadowingDone()}
                    leftIcon={<Mic className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />}
                  >
                    Cantei / repeti junto (+10 XP)
                  </TactileButton>
                </div>

                {/* v2 (p12): "multiple choice only" preference — no own-sentence invitation. */}
                {attemptResult.practice_invited !== false && (
                  <div className="flex flex-col gap-2 sm:flex-row">
                    <input
                      type="text"
                      spellCheck={false}
                      data-testid="music-practice-input"
                      value={practiceSentence}
                      onChange={(evt) => setPracticeSentence(evt.target.value)}
                      placeholder={`Opcional: escreva 1 frase curta com "${excerpt.target_phrase}"...`}
                      className="flex-1 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-2 text-xs font-semibold text-ink-primary placeholder:text-slate-400 focus:border-brand-cobalt focus:outline-none"
                    />
                    <TactileButton
                      type="button"
                      variant="cobalt"
                      size="sm"
                      isLoading={isSubmittingPractice}
                      disabled={practiceSentence.trim().length < 4 || isSubmittingPractice}
                      data-testid="music-practice-submit"
                      onClick={() => void handleSubmitPracticeSentence()}
                      rightIcon={<Send className="h-3.5 w-3.5" aria-hidden="true" />}
                    >
                      Fixar frase
                    </TactileButton>
                  </div>
                )}

                {practiceFeedback && (
                  <p
                    data-testid="music-practice-feedback"
                    className={cn(
                      "text-xs font-bold",
                      practiceFeedback.accepted ? "text-[#2B6B00]" : "text-[#9A5200]",
                    )}
                  >
                    {practiceFeedback.message}
                  </p>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
