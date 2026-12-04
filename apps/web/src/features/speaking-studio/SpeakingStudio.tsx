"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react";
import {
  AlertCircle,
  ArrowRight,
  AudioLines,
  CheckCircle2,
  ChevronDown,
  Gauge,
  Lightbulb,
  Mic,
  RefreshCw,
  RotateCcw,
  Send,
  Sparkles,
  Square,
  Upload,
  Volume2,
  VolumeX,
} from "lucide-react";
import {
  ApiClientError,
  createApiClient,
  type ApiClientPort,
} from "@/shared/api/client";
import type {
  NoticingConfirmResponse,
  ProductionScenarioDTO,
  ProductionTurnResponse,
  SessionTrack,
  TabSessionAdaptationDTO,
  TtsPersona,
} from "@/shared/api/contracts";
import { CognitiveAidPanel } from "@/features/tab-support";
import { cn } from "@/shared/lib/cn";
import {
  formatErrorCategoryLabel,
  formatHintTypeLabel,
} from "@/shared/lib/pedagogy-labels";
import { Badge } from "@/shared/ui/Badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/shared/ui/Card";
import { NoticingTextPanel } from "@/shared/ui/NoticingTextPanel";
import { TactileButton } from "@/shared/ui/TactileButton";
import { formatSecondsAsClock } from "@/features/daily-session/setup-rules";
import {
  buildVoiceAudioConstraints,
  useAudioInputDevices,
} from "./useAudioInputDevices";

export interface SpeakingStudioProps {
  readonly sessionId: string;
  readonly scenario: ProductionScenarioDTO;
  readonly sessionTrack: SessionTrack;
  readonly apiClient?: ApiClientPort;
  readonly tabAdaptation?: TabSessionAdaptationDTO | null;
  readonly onTurnCompleted?: (turn: ProductionTurnResponse) => void;
  readonly onProceedToFeedback?: () => void;
}

interface WindowWithWebkitAudio extends Window {
  readonly webkitAudioContext?: typeof AudioContext;
}

interface StudioMediaRuntime {
  ttsAudio: HTMLAudioElement | null;
  ttsObjectUrls: Set<string>;
  recordedObjectUrl: string | null;
  mediaRecorder: MediaRecorder | null;
  mediaStream: MediaStream | null;
  audioContext: AudioContext | null;
  rafId: number | null;
  timerId: number | null;
  chunks: Blob[];
  recordStartedAtMs: number;
  promptPresentedAtMs: number;
  responseLatencyMs: number;
}

type RecordingState = "idle" | "recording" | "recorded" | "submitting";

const EQUALIZER_BAR_WEIGHTS: readonly number[] = [
  0.35, 0.55, 0.78, 0.95, 1.0, 0.85, 0.92, 1.0, 0.8, 0.62, 0.48, 0.35,
] as const;

export function mapTrackToTtsPersona(sessionTrack: SessionTrack): TtsPersona {
  switch (sessionTrack) {
    case "hr_interview":
      return "hr_recruiter";
    case "tech_interview":
      return "tech_interviewer";
    case "curated_topics":
    case "free_topic":
      return "daily_partner";
  }
}

function createObjectUrlSafe(blob: Blob): string | null {
  if (typeof URL === "undefined" || typeof URL.createObjectURL !== "function") {
    return null;
  }
  return URL.createObjectURL(blob);
}

function revokeObjectUrlSafe(url: string | null): void {
  if (
    url &&
    typeof URL !== "undefined" &&
    typeof URL.revokeObjectURL === "function"
  ) {
    URL.revokeObjectURL(url);
  }
}

function createAudioContextSafe(): AudioContext | null {
  if (typeof window === "undefined") {
    return null;
  }
  const Ctor =
    typeof window.AudioContext === "function"
      ? window.AudioContext
      : (window as WindowWithWebkitAudio).webkitAudioContext;
  if (typeof Ctor !== "function") {
    return null;
  }
  try {
    return new Ctor();
  } catch {
    return null;
  }
}

function getPreferredAudioMimeType(): string {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") {
    return "";
  }
  if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) {
    return "audio/webm;codecs=opus";
  }
  if (MediaRecorder.isTypeSupported("audio/webm")) {
    return "audio/webm";
  }
  return "";
}

function createVoiceMediaRecorder(stream: MediaStream, mimeType: string): MediaRecorder {
  const highClarityOptions: MediaRecorderOptions = mimeType
    ? { mimeType, audioBitsPerSecond: 128000 }
    : { audioBitsPerSecond: 128000 };
  try {
    return new MediaRecorder(stream, highClarityOptions);
  } catch {
    return mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
  }
}

function getHesitationBadgeVariant(hesitationRatio: number): "emerald" | "cobalt" | "amber" {
  if (hesitationRatio < 0.1) {
    return "emerald";
  }
  if (hesitationRatio < 0.3) {
    return "cobalt";
  }
  return "amber";
}

/**
 * Live Speaking Studio (Block 2 — 60% active production).
 * Pairs Gemini 3.8 Flash-Lite TTS interviewer turns with Web Audio API capture
 * (MediaRecorder + AnalyserNode level metering), L2-only Schmidt Noticing, and
 * Stage 1 pending hint summaries (never exposing target_correction).
 */
export function SpeakingStudio({
  sessionId,
  scenario,
  sessionTrack,
  apiClient,
  tabAdaptation = null,
  onTurnCompleted,
  onProceedToFeedback,
}: SpeakingStudioProps) {
  const client = useMemo(() => apiClient ?? createApiClient(), [apiClient]);
  const persona = useMemo(() => mapTrackToTtsPersona(sessionTrack), [sessionTrack]);

  const minSec = scenario.turn_duration_target_sec?.min_sec ?? 30;
  const maxSec = scenario.turn_duration_target_sec?.max_sec ?? 90;

  const [isMuted, setIsMuted] = useState<boolean>(false);
  const [ttsLoadingKey, setTtsLoadingKey] = useState<string | null>(null);
  const [ttsPlayingKey, setTtsPlayingKey] = useState<string | null>(null);
  const [ttsError, setTtsError] = useState<string | null>(null);

  const [recordingState, setRecordingState] = useState<RecordingState>("idle");
  const [elapsedSec, setElapsedSec] = useState<number>(0);
  const [audioLevelPct, setAudioLevelPct] = useState<number>(0);
  const [recordedBlob, setRecordedBlob] = useState<Blob | null>(null);
  const [recordedAudioUrl, setRecordedAudioUrl] = useState<string | null>(null);
  const [recordedDurationSec, setRecordedDurationSec] = useState<number>(0);
  const [recorderError, setRecorderError] = useState<string | null>(null);
  const [showFileFallback, setShowFileFallback] = useState<boolean>(false);
  const [activeMicLabel, setActiveMicLabel] = useState<string | null>(null);

  const {
    devices: micDevices,
    selectedDeviceId,
    selectDevice,
    refreshDevices,
    unlockDeviceLabels,
    hasNativeLabels,
    isRefreshing: isRefreshingMics,
    isSupported: isMicListSupported,
  } = useAudioInputDevices();

  const [turns, setTurns] = useState<readonly ProductionTurnResponse[]>([]);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const runtimeRef = useRef<StudioMediaRuntime>({
    ttsAudio: null,
    ttsObjectUrls: new Set<string>(),
    recordedObjectUrl: null,
    mediaRecorder: null,
    mediaStream: null,
    audioContext: null,
    rafId: null,
    timerId: null,
    chunks: [],
    recordStartedAtMs: 0,
    promptPresentedAtMs: Date.now(),
    responseLatencyMs: 0,
  });

  const stopLiveCaptureResources = useCallback(() => {
    const runtime = runtimeRef.current;
    if (runtime.timerId !== null) {
      window.clearInterval(runtime.timerId);
      runtime.timerId = null;
    }
    if (runtime.rafId !== null && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(runtime.rafId);
      runtime.rafId = null;
    }
    if (runtime.mediaStream) {
      for (const track of runtime.mediaStream.getTracks()) {
        track.stop();
      }
      runtime.mediaStream = null;
    }
    if (runtime.audioContext) {
      void runtime.audioContext.close().catch(() => undefined);
      runtime.audioContext = null;
    }
    runtime.mediaRecorder = null;
    setAudioLevelPct(0);
  }, []);

  // Full cleanup of Object URLs, audio elements, streams, and timers on unmount.
  useEffect(() => {
    const runtime = runtimeRef.current;
    return () => {
      if (runtime.ttsAudio) {
        runtime.ttsAudio.pause();
        runtime.ttsAudio.src = "";
        runtime.ttsAudio = null;
      }
      for (const url of runtime.ttsObjectUrls) {
        revokeObjectUrlSafe(url);
      }
      runtime.ttsObjectUrls.clear();
      revokeObjectUrlSafe(runtime.recordedObjectUrl);
      runtime.recordedObjectUrl = null;
      if (runtime.mediaRecorder && runtime.mediaRecorder.state !== "inactive") {
        try {
          runtime.mediaRecorder.stop();
        } catch {
          // Ignore recorder stop race on unmount.
        }
      }
      if (runtime.timerId !== null) {
        window.clearInterval(runtime.timerId);
        runtime.timerId = null;
      }
      if (runtime.rafId !== null && typeof cancelAnimationFrame === "function") {
        cancelAnimationFrame(runtime.rafId);
        runtime.rafId = null;
      }
      if (runtime.mediaStream) {
        for (const track of runtime.mediaStream.getTracks()) {
          track.stop();
        }
        runtime.mediaStream = null;
      }
      if (runtime.audioContext) {
        void runtime.audioContext.close().catch(() => undefined);
        runtime.audioContext = null;
      }
    };
  }, []);

  const handleToggleMute = useCallback(() => {
    setIsMuted((prev) => {
      const nextMuted = !prev;
      const activeAudio = runtimeRef.current.ttsAudio;
      if (activeAudio) {
        activeAudio.muted = nextMuted;
        if (nextMuted) {
          activeAudio.pause();
          setTtsPlayingKey(null);
        }
      }
      return nextMuted;
    });
  }, []);

  const handlePlayTts = useCallback(
    async (key: string, text: string) => {
      setTtsError(null);
      setTtsLoadingKey(key);

      const runtime = runtimeRef.current;
      if (runtime.ttsAudio) {
        runtime.ttsAudio.pause();
        runtime.ttsAudio = null;
      }
      setTtsPlayingKey(null);

      try {
        const audioBlob = await client.synthesizeTts(sessionId, {
          text,
          persona,
        });

        const objectUrl = createObjectUrlSafe(audioBlob);
        if (objectUrl) {
          runtime.ttsObjectUrls.add(objectUrl);
          if (typeof Audio === "function") {
            const audio = new Audio(objectUrl);
            audio.muted = isMuted;
            audio.onended = () => {
              setTtsPlayingKey((current) => (current === key ? null : current));
              runtime.promptPresentedAtMs = Date.now();
            };
            audio.onerror = () => {
              setTtsPlayingKey((current) => (current === key ? null : current));
            };
            runtime.ttsAudio = audio;

            if (!isMuted) {
              setTtsPlayingKey(key);
              const playPromise = audio.play() as Promise<void> | undefined;
              if (playPromise !== undefined) {
                await playPromise.catch(() => {
                  setTtsPlayingKey(null);
                });
              }
            }
          }
        }
      } catch (error: unknown) {
        const message =
          error instanceof ApiClientError
            ? error.message
            : error instanceof Error
              ? error.message
              : "Não foi possível sintetizar a voz do interlocutor (TTS).";
        setTtsError(message);
      } finally {
        setTtsLoadingKey((current) => (current === key ? null : current));
      }
    },
    [client, isMuted, persona, sessionId],
  );

  const handleStartRecording = useCallback(async () => {
    setRecorderError(null);

    const hasMediaRecorder = typeof MediaRecorder !== "undefined";
    const hasGetUserMedia =
      typeof navigator !== "undefined" &&
      Boolean(navigator.mediaDevices) &&
      typeof navigator.mediaDevices.getUserMedia === "function";

    if (!hasMediaRecorder || !hasGetUserMedia) {
      setShowFileFallback(true);
      setRecorderError(
        "Gravação direta via MediaRecorder indisponível neste navegador/ambiente. Você pode carregar um arquivo de áudio (.webm/.wav) como alternativa.",
      );
      return;
    }

    const runtime = runtimeRef.current;
    runtime.responseLatencyMs = Math.max(0, Date.now() - runtime.promptPresentedAtMs);

    try {
      const requestedConstraints = buildVoiceAudioConstraints(selectedDeviceId || undefined);
      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: requestedConstraints });
      } catch (captureErr: unknown) {
        if (
          selectedDeviceId &&
          captureErr instanceof DOMException &&
          (captureErr.name === "OverconstrainedError" || captureErr.name === "NotFoundError")
        ) {
          stream = await navigator.mediaDevices.getUserMedia({
            audio: buildVoiceAudioConstraints(undefined),
          });
        } else {
          throw captureErr;
        }
      }

      const audioTrack = stream.getAudioTracks()[0];
      if (audioTrack) {
        if (audioTrack.label) {
          setActiveMicLabel(audioTrack.label);
        }
        const trackDeviceId =
          typeof audioTrack.getSettings === "function"
            ? audioTrack.getSettings().deviceId
            : undefined;
        if (trackDeviceId && !selectedDeviceId) {
          selectDevice(trackDeviceId);
        }
      }
      void refreshDevices();

      runtime.mediaStream = stream;
      runtime.chunks = [];

      const mimeType = getPreferredAudioMimeType();
      const recorder = createVoiceMediaRecorder(stream, mimeType);

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) {
          runtime.chunks.push(event.data);
        }
      };

      recorder.onerror = () => {
        stopLiveCaptureResources();
        setRecordingState("idle");
        setRecorderError("Ocorreu um erro durante a gravação do áudio. Tente novamente.");
      };

      recorder.onstop = () => {
        const duration = Math.max(
          1,
          Math.round((Date.now() - runtime.recordStartedAtMs) / 1000),
        );
        const finalType = mimeType || "audio/webm";
        const blob = new Blob(runtime.chunks, { type: finalType });
        revokeObjectUrlSafe(runtime.recordedObjectUrl);
        const previewUrl = createObjectUrlSafe(blob);
        runtime.recordedObjectUrl = previewUrl;

        stopLiveCaptureResources();
        setRecordedBlob(blob);
        setRecordedAudioUrl(previewUrl);
        setRecordedDurationSec(duration);
        setElapsedSec(duration);
        setRecordingState("recorded");
      };

      // Live audio level meter via AudioContext + AnalyserNode (with safe fallback)
      const audioContext = createAudioContextSafe();
      if (audioContext) {
        try {
          runtime.audioContext = audioContext;
          const source = audioContext.createMediaStreamSource(stream);
          const analyser = audioContext.createAnalyser();
          analyser.fftSize = 256;
          source.connect(analyser);

          const dataArray = new Uint8Array(analyser.frequencyBinCount);
          const sampleLevel = () => {
            if (!runtimeRef.current.audioContext) {
              return;
            }
            analyser.getByteTimeDomainData(dataArray);
            let sumSquares = 0;
            for (let i = 0; i < dataArray.length; i += 1) {
              const normalized = ((dataArray[i] ?? 128) - 128) / 128;
              sumSquares += normalized * normalized;
            }
            const rms = Math.sqrt(sumSquares / Math.max(dataArray.length, 1));
            const pct = Math.min(100, Math.round(rms * 280));
            setAudioLevelPct(pct);
            if (typeof requestAnimationFrame === "function") {
              runtimeRef.current.rafId = requestAnimationFrame(sampleLevel);
            }
          };
          sampleLevel();
        } catch {
          void audioContext.close().catch(() => undefined);
          runtime.audioContext = null;
        }
      }

      runtime.mediaRecorder = recorder;
      runtime.recordStartedAtMs = Date.now();
      setElapsedSec(0);
      setRecordingState("recording");

      runtime.timerId = window.setInterval(() => {
        const sec = Math.floor((Date.now() - runtime.recordStartedAtMs) / 1000);
        setElapsedSec(sec);
      }, 500);

      recorder.start(250);
    } catch (error: unknown) {
      stopLiveCaptureResources();
      setRecordingState("idle");
      setShowFileFallback(true);
      const message =
        error instanceof Error
          ? `Não foi possível acessar o microfone (${error.message}). Verifique as permissões ou envie um áudio.`
          : "Não foi possível acessar o microfone. Verifique as permissões do navegador.";
      setRecorderError(message);
    }
  }, [refreshDevices, selectDevice, selectedDeviceId, stopLiveCaptureResources]);

  const handleStopRecording = useCallback(() => {
    const runtime = runtimeRef.current;
    if (runtime.timerId !== null) {
      window.clearInterval(runtime.timerId);
      runtime.timerId = null;
    }
    if (runtime.mediaRecorder && runtime.mediaRecorder.state !== "inactive") {
      runtime.mediaRecorder.stop();
    } else {
      stopLiveCaptureResources();
      setRecordingState("idle");
    }
  }, [stopLiveCaptureResources]);

  const handleToggleRecording = useCallback(() => {
    if (recordingState === "recording") {
      handleStopRecording();
    } else {
      void handleStartRecording();
    }
  }, [handleStartRecording, handleStopRecording, recordingState]);

  const handleFallbackAudioFile = useCallback((event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    const runtime = runtimeRef.current;
    revokeObjectUrlSafe(runtime.recordedObjectUrl);
    const previewUrl = createObjectUrlSafe(file);
    runtime.recordedObjectUrl = previewUrl;
    runtime.responseLatencyMs = Math.max(0, Date.now() - runtime.promptPresentedAtMs);

    setRecordedBlob(file);
    setRecordedAudioUrl(previewUrl);
    setRecordedDurationSec(minSec);
    setElapsedSec(minSec);
    setRecorderError(null);
    setRecordingState("recorded");
  }, [minSec]);

  const handleDiscardRecording = useCallback(() => {
    const runtime = runtimeRef.current;
    revokeObjectUrlSafe(runtime.recordedObjectUrl);
    runtime.recordedObjectUrl = null;
    runtime.promptPresentedAtMs = Date.now();
    setRecordedBlob(null);
    setRecordedAudioUrl(null);
    setRecordedDurationSec(0);
    setElapsedSec(0);
    setRecorderError(null);
    setRecordingState("idle");
  }, []);

  const handleReRecord = useCallback(() => {
    const runtime = runtimeRef.current;
    revokeObjectUrlSafe(runtime.recordedObjectUrl);
    runtime.recordedObjectUrl = null;
    setRecordedBlob(null);
    setRecordedAudioUrl(null);
    setRecordedDurationSec(0);
    setElapsedSec(0);
    setRecorderError(null);
    void handleStartRecording();
  }, [handleStartRecording]);

  const handleSubmitAudioTurn = useCallback(async () => {
    if (!recordedBlob || recordingState === "submitting") {
      return;
    }

    setRecorderError(null);
    setRecordingState("submitting");

    const formData = new FormData();
    formData.append("audio", recordedBlob, "speaking-turn.webm");
    formData.append("audio_duration_sec", String(Math.max(1, recordedDurationSec)));
    formData.append(
      "response_latency_ms",
      String(Math.max(0, runtimeRef.current.responseLatencyMs)),
    );

    try {
      const turn = await client.submitProductionAudioTurn(sessionId, formData);
      setTurns((prev) => [...prev, turn]);

      revokeObjectUrlSafe(runtimeRef.current.recordedObjectUrl);
      runtimeRef.current.recordedObjectUrl = null;
      runtimeRef.current.promptPresentedAtMs = Date.now();
      setRecordedBlob(null);
      setRecordedAudioUrl(null);
      setRecordedDurationSec(0);
      setElapsedSec(0);
      setRecordingState("idle");

      onTurnCompleted?.(turn);
    } catch (error: unknown) {
      const message =
        error instanceof ApiClientError
          ? error.message
          : error instanceof Error
            ? error.message
            : "Erro ao enviar sua gravação para análise multimodal.";
      setRecorderError(message);
      setRecordingState("recorded");
    }
  }, [client, onTurnCompleted, recordedBlob, recordedDurationSec, recordingState, sessionId]);

  const handleConfirmNoticingSpan = useCallback(
    (spanId: string, userResponse: string): Promise<NoticingConfirmResponse> => {
      return client.confirmNoticingSpan(spanId, { user_response: userResponse });
    },
    [client],
  );

  const handleActivateNoticingSpans = useCallback(async () => {
    const res = await client.activateSessionNoticing(sessionId);
    return res?.remaining_seconds_by_span;
  }, [client, sessionId]);

  const latestTurn = turns.length > 0 ? turns[turns.length - 1] : null;
  const activePromptText = latestTurn
    ? latestTurn.interlocutor_followup
    : scenario.opening_prompt;
  const activePromptKey = latestTurn ? `active-${latestTurn.turn_id}` : "opening";

  const isInDurationBand = elapsedSec >= minSec && elapsedSec <= maxSec;
  const isOverDurationBand = elapsedSec > maxSec;
  const durationProgressPct = Math.min(100, Math.round((elapsedSec / maxSec) * 100));
  const isMicLocked = recordingState === "recording" || recordingState === "submitting";
  const hideCountdownTimer = Boolean(
    tabAdaptation?.enabled && tabAdaptation.hide_countdown_timer,
  );

  const producedTargetWords = useMemo(() => {
    if (!tabAdaptation?.enabled || tabAdaptation.semantic_clusters.length === 0) {
      return [] as readonly string[];
    }
    const combinedTranscript = turns.map((t) => t.transcript).join(" ").toLowerCase();
    const seen = new Set<string>();
    const found: string[] = [];
    for (const cluster of tabAdaptation.semantic_clusters) {
      for (const item of cluster.items.slice(0, 4)) {
        const candidate = item.trim();
        if (!candidate || seen.has(candidate.toLowerCase())) {
          continue;
        }
        if (combinedTranscript.includes(candidate.toLowerCase())) {
          seen.add(candidate.toLowerCase());
          found.push(candidate);
        }
      }
    }
    return found;
  }, [tabAdaptation, turns]);

  const micSelectorControl = isMicListSupported ? (
    <div className="flex min-w-[240px] flex-1 items-center gap-2">
      <div className="relative flex-1">
        <select
          data-testid="mic-device-select"
          aria-label="Selecionar microfone de entrada"
          disabled={isMicLocked}
          value={selectedDeviceId}
          onChange={(event) => selectDevice(event.target.value)}
          className="h-11 w-full appearance-none truncate rounded-xl border-2 border-brand-cobalt/55 bg-white py-2 pl-3.5 pr-9 text-sm font-semibold text-ink-primary shadow-sm transition-colors focus:border-brand-cobalt focus:outline-none focus:ring-4 focus:ring-brand-cobalt/15 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:text-ink-muted"
        >
          {micDevices.length === 0 ? (
            <option value="">Microfone padrão do navegador</option>
          ) : (
            micDevices.map((device) => (
              <option key={device.deviceId || device.label} value={device.deviceId}>
                {device.label}
              </option>
            ))
          )}
        </select>
        <ChevronDown
          className="pointer-events-none absolute right-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-secondary"
          aria-hidden="true"
        />
      </div>

      {!hasNativeLabels && (
        <button
          type="button"
          data-testid="mic-unlock-button"
          disabled={isMicLocked || isRefreshingMics}
          onClick={() => void unlockDeviceLabels()}
          title="Permitir acesso para listar nomes reais dos microfones (ex.: Logitech USB Headset)"
          className="inline-flex h-11 shrink-0 items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-white px-3 text-xs font-bold text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <RefreshCw
            className={cn("h-3.5 w-3.5", isRefreshingMics && "animate-spin")}
            aria-hidden="true"
          />
          <span className="hidden sm:inline">Detectar mics</span>
        </button>
      )}
    </div>
  ) : null;

  return (
    <div data-testid="speaking-studio" className="space-y-5">
      {tabAdaptation?.enabled && (
        <CognitiveAidPanel
          adaptation={tabAdaptation}
          producedTargetWords={producedTargetWords}
          onSpeakText={(phrase) => void handlePlayTts(`aid:${phrase}`, phrase)}
          speakingText={
            ttsPlayingKey && ttsPlayingKey.startsWith("aid:")
              ? ttsPlayingKey.slice(4)
              : null
          }
          modality="speaking"
        />
      )}

      {/* Main Interactive Interviewer TTS + Web Audio Recorder Card */}
      <Card accent="cobalt">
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

            <Badge
              variant={hideCountdownTimer ? "emerald" : "cobalt"}
              className="tabular-nums-strict"
            >
              {hideCountdownTimer
                ? "Ritmo calmo · sem pressão de tempo"
                : `Meta por turno: ${minSec}–${maxSec}s`}
            </Badge>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {/* TTS Prompt Player */}
          <div className="space-y-3 rounded-2xl border-2 border-white/80 bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs font-extrabold uppercase tracking-wider text-[#0369A1]">
                <Volume2 className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
                <span>
                  {latestTurn
                    ? `Follow-up do interlocutor (Turno ${latestTurn.turn_number + 1})`
                    : "Pergunta do interlocutor (TTS)"}
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <TactileButton
                  variant="cobalt"
                  size="sm"
                  data-testid="tts-play-button"
                  isLoading={ttsLoadingKey === activePromptKey}
                  onClick={() => void handlePlayTts(activePromptKey, activePromptText)}
                  leftIcon={<Volume2 className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  {ttsPlayingKey === activePromptKey
                    ? "Reproduzindo..."
                    : "Ouvir pergunta (TTS)"}
                </TactileButton>

                <TactileButton
                  variant={isMuted ? "amber" : "outline"}
                  size="sm"
                  data-testid="tts-mute-button"
                  aria-pressed={isMuted}
                  onClick={handleToggleMute}
                  leftIcon={
                    isMuted ? (
                      <VolumeX className="h-3.5 w-3.5" aria-hidden="true" />
                    ) : (
                      <Volume2 className="h-3.5 w-3.5" aria-hidden="true" />
                    )
                  }
                >
                  {isMuted ? "Silenciado" : "Silenciar"}
                </TactileButton>
              </div>
            </div>

            <p
              data-testid="speaking-active-prompt"
              className="text-[15px] font-semibold leading-relaxed text-ink-primary"
            >
              &ldquo;{activePromptText}&rdquo;
            </p>

            {scenario.tts_style && (
              <p className="text-[11px] font-medium text-ink-muted">
                Estilo vocal: {scenario.tts_style}
              </p>
            )}

            {ttsError && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-xl border border-brand-coral/40 bg-brand-coral-soft px-3 py-2 text-xs font-semibold text-[#B91C1C]"
              >
                <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{ttsError}</span>
              </div>
            )}
          </div>

          {/* Web Audio Capture & Live Level Meter */}
          <div className="space-y-4 rounded-2xl border-2 border-brand-cobalt/30 bg-white/95 p-5">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <span
                  className={cn(
                    "inline-flex h-10 w-10 items-center justify-center rounded-full transition-colors",
                    recordingState === "recording"
                      ? "animate-pulse bg-brand-coral text-white"
                      : "bg-brand-cobalt-soft text-brand-cobalt",
                  )}
                >
                  <AudioLines className="h-5 w-5" aria-hidden="true" />
                </span>
                <div>
                  <p className="font-display text-sm font-extrabold text-ink-primary">
                    {recordingState === "recording"
                      ? "Gravando resposta em áudio..."
                      : recordingState === "recorded"
                        ? "Gravação pronta para revisão e envio"
                        : recordingState === "submitting"
                          ? "Analisando sua fala com o motor cognitivo..."
                          : "Grave sua resposta espontânea em inglês"}
                  </p>
                  <p className="text-xs font-medium text-ink-muted">
                    {isInDurationBand
                      ? `Faixa ideal atingida (${minSec}–${maxSec}s)`
                      : isOverDurationBand
                        ? `Acima de ${maxSec}s — finalize quando concluir sua ideia`
                        : `Meta recomendada: ${minSec}–${maxSec}s por turno`}
                  </p>
                </div>
              </div>

              {hideCountdownTimer ? (
                <div
                  data-testid="recording-calm-indicator"
                  className={cn(
                    "inline-flex items-center gap-2 rounded-2xl border-2 px-3.5 py-1.5 font-display text-xs font-extrabold",
                    recordingState === "recording"
                      ? "border-brand-cobalt/45 bg-brand-cobalt-soft/60 text-[#0369A1]"
                      : "border-slate-200 bg-surface-canvas text-ink-secondary",
                  )}
                >
                  <span>
                    {recordingState === "recording"
                      ? "Captando fala · sem pressa"
                      : "Sem contagem regressiva"}
                  </span>
                </div>
              ) : (
                <div
                  data-testid="recording-timer"
                  className={cn(
                    "inline-flex items-center gap-2 rounded-2xl border-2 px-3.5 py-1.5 font-display text-lg font-extrabold tabular-nums-strict",
                    recordingState === "recording"
                      ? isInDurationBand
                        ? "border-brand-emerald bg-brand-emerald-soft text-[#2B6B00]"
                        : isOverDurationBand
                          ? "border-brand-amber bg-brand-amber-soft text-[#9A5200]"
                          : "border-brand-coral/50 bg-brand-coral-soft text-[#B91C1C]"
                      : "border-slate-200 bg-surface-canvas text-ink-primary",
                  )}
                >
                  <span>{formatSecondsAsClock(elapsedSec)}</span>
                  <span className="text-[11px] font-bold text-ink-muted">
                    / {minSec}–{maxSec}s
                  </span>
                </div>
              )}
            </div>

            {/* Duration progress bar toward 30-90s target */}
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                style={{ width: `${durationProgressPct}%` }}
                className={cn(
                  "h-full rounded-full transition-all duration-300",
                  isOverDurationBand
                    ? "bg-brand-amber"
                    : isInDurationBand
                      ? "bg-brand-emerald"
                      : "bg-brand-cobalt",
                )}
              />
            </div>

            {/* Live AnalyserNode Audio Level Equalizer */}
            <div
              role="meter"
              data-testid="audio-level-meter"
              aria-label="Nível de captação do microfone"
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={audioLevelPct}
              className="flex h-12 items-end justify-center gap-1.5 rounded-xl border border-slate-200 bg-surface-canvas px-4 py-2"
            >
              {EQUALIZER_BAR_WEIGHTS.map((weight, idx) => {
                const heightPct =
                  recordingState === "recording"
                    ? Math.max(14, Math.min(100, Math.round(audioLevelPct * weight + 12)))
                    : 14;
                return (
                  <span
                    key={idx}
                    style={{ height: `${heightPct}%` }}
                    className={cn(
                      "w-2 rounded-full transition-all duration-100",
                      recordingState === "recording"
                        ? heightPct > 70
                          ? "bg-brand-emerald"
                          : "bg-brand-cobalt"
                        : "bg-slate-300",
                    )}
                  />
                );
              })}
            </div>

            {/* Controls: Record / Stop OR Preview & Submit */}
            {recordingState === "recorded" || recordingState === "submitting" ? (
              <div className="space-y-3 rounded-xl border-2 border-brand-emerald/35 bg-brand-emerald-soft/45 p-4">
                <div className="flex flex-wrap items-center gap-3">
                  <TactileButton
                    variant="cobalt"
                    size="md"
                    data-testid="re-record-audio-button"
                    disabled={recordingState === "submitting"}
                    onClick={handleReRecord}
                    leftIcon={<Mic className="h-4 w-4" aria-hidden="true" />}
                  >
                    Gravar de novo
                  </TactileButton>
                  {micSelectorControl}
                </div>

                {activeMicLabel && (
                  <p
                    data-testid="active-mic-label"
                    className="text-[11px] font-semibold text-ink-secondary"
                  >
                    Captado via: {activeMicLabel}
                  </p>
                )}

                {recordedAudioUrl && (
                  <audio
                    controls
                    src={recordedAudioUrl}
                    data-testid="recorded-audio-preview"
                    className="w-full"
                  >
                    <track kind="captions" />
                  </audio>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <TactileButton
                    variant="outline"
                    size="sm"
                    disabled={recordingState === "submitting"}
                    onClick={handleDiscardRecording}
                    leftIcon={<RotateCcw className="h-4 w-4" aria-hidden="true" />}
                  >
                    Descartar
                  </TactileButton>

                  <TactileButton
                    variant="primary"
                    size="md"
                    data-testid="submit-audio-turn-button"
                    isLoading={recordingState === "submitting"}
                    onClick={() => void handleSubmitAudioTurn()}
                    rightIcon={<Send className="h-4 w-4" aria-hidden="true" />}
                  >
                    Enviar turno para Análise Cognitiva
                  </TactileButton>
                </div>
              </div>
            ) : (
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center gap-3">
                  <TactileButton
                    variant={recordingState === "recording" ? "coral" : "cobalt"}
                    size="lg"
                    data-testid="record-audio-button"
                    onClick={handleToggleRecording}
                    leftIcon={
                      recordingState === "recording" ? (
                        <Square className="h-4 w-4 fill-current" aria-hidden="true" />
                      ) : (
                        <Mic className="h-5 w-5" aria-hidden="true" />
                      )
                    }
                  >
                    {recordingState === "recording" ? "Parar gravação" : "Gravar resposta"}
                  </TactileButton>
                  {micSelectorControl}
                </div>

                {activeMicLabel && recordingState === "recording" && (
                  <p
                    data-testid="active-mic-label"
                    className="text-[11px] font-semibold text-[#0369A1]"
                  >
                    Microfone ativo: {activeMicLabel}
                  </p>
                )}

                {showFileFallback && (
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="audio/webm,audio/wav,audio/*"
                      onChange={handleFallbackAudioFile}
                      className="sr-only"
                      aria-label="Selecionar arquivo de áudio (.webm ou .wav)"
                    />
                    <TactileButton
                      variant="outline"
                      size="md"
                      onClick={() => fileInputRef.current?.click()}
                      leftIcon={<Upload className="h-4 w-4" aria-hidden="true" />}
                    >
                      Enviar arquivo .webm/.wav
                    </TactileButton>
                  </div>
                )}
              </div>
            )}

            {recorderError && (
              <div
                role="alert"
                data-testid="recorder-fallback-notice"
                className="flex items-start gap-2 rounded-xl border-2 border-brand-amber/45 bg-brand-amber-soft px-3.5 py-2.5 text-xs font-semibold text-[#9A5200]"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-brand-amber" aria-hidden="true" />
                <span>{recorderError}</span>
              </div>
            )}
          </div>
        </CardContent>
      </Card>

      {/* Optional i+1 Support Text Noticing (L2-only) */}
      {scenario.support_text.trim().length > 0 &&
        scenario.noticing_annotations.spans.length > 0 && (
          <NoticingTextPanel
            title="Texto de apoio i+1 · Noticing L2-only"
            text={scenario.support_text}
            batch={scenario.noticing_annotations}
            onConfirmSpan={handleConfirmNoticingSpan}
            onActivateSpans={handleActivateNoticingSpans}
          />
        )}

      {/* Turns Timeline & Immediate Multimodal Feedback */}
      {turns.length > 0 && (
        <div data-testid="speaking-turns-timeline" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-display text-base font-extrabold text-ink-primary">
              Linha do Tempo de Produção ({turns.length}{" "}
              {turns.length === 1 ? "turno" : "turnos"})
            </h3>
            {onProceedToFeedback && (
              <TactileButton
                variant={latestTurn?.ready_for_feedback_block ? "primary" : "outline"}
                size="sm"
                data-testid="speaking-proceed-feedback-button"
                onClick={onProceedToFeedback}
                rightIcon={<ArrowRight className="h-4 w-4" aria-hidden="true" />}
              >
                Avançar para Bloco 3 — Feedback
              </TactileButton>
            )}
          </div>

          {turns.map((turn) => {
            const hesitationPct = Math.round(turn.fluency_metrics.hesitation_ratio * 100);
            const followupKey = `turn-${turn.turn_id}`;

            return (
              <Card
                key={turn.turn_id}
                data-testid={`speaking-turn-card-${turn.turn_number}`}
                className="animate-pop-in"
              >
                <CardHeader className="border-b border-slate-100 pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="cobalt">Turno #{turn.turn_number}</Badge>
                      <Badge variant="emerald">
                        <Sparkles className="h-3 w-3" aria-hidden="true" />+{turn.xp_awarded} XP
                      </Badge>
                      <Badge variant="neutral" className="tabular-nums-strict">
                        {turn.word_count} palavras
                      </Badge>
                      {turn.chunks_noticed_count > 0 && (
                        <Badge variant="structural">
                          {turn.chunks_noticed_count} chunks notados
                        </Badge>
                      )}
                    </div>

                    {turn.ready_for_feedback_block && (
                      <span className="inline-flex items-center gap-1 text-xs font-extrabold text-[#2B6B00]">
                        <CheckCircle2 className="h-3.5 w-3.5 text-brand-emerald" aria-hidden="true" />
                        Pronto para Bloco 3
                      </span>
                    )}
                  </div>
                </CardHeader>

                <CardContent className="space-y-4 pt-4">
                  {/* Transcript with L2-only Schmidt Noticing highlights */}
                  <NoticingTextPanel
                    title="Transcrição com Noticing Estrutural (L2-only)"
                    text={turn.transcript}
                    batch={turn.noticing_annotations}
                    onConfirmSpan={handleConfirmNoticingSpan}
                  />

                  {/* Fluency Metrics Pills */}
                  <div className="space-y-2 rounded-xl border border-slate-200 bg-surface-canvas p-3.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="inline-flex items-center gap-1 text-xs font-extrabold text-ink-secondary">
                        <Gauge className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
                        Fluidez:
                      </span>
                      <Badge
                        variant={getHesitationBadgeVariant(turn.fluency_metrics.hesitation_ratio)}
                        className="tabular-nums-strict"
                      >
                        Hesitação: {hesitationPct}%
                      </Badge>
                      {turn.fluency_metrics.speech_rate_wpm !== null && (
                        <Badge variant="cobalt" className="tabular-nums-strict">
                          Ritmo: {Math.round(turn.fluency_metrics.speech_rate_wpm)} WPM
                        </Badge>
                      )}
                      <Badge variant="neutral" className="tabular-nums-strict">
                        Latência: {(turn.fluency_metrics.response_latency_ms / 1000).toFixed(1)}s
                      </Badge>
                    </div>
                    {turn.fluency_metrics.fluency_summary && (
                      <p className="text-xs font-medium leading-relaxed text-ink-secondary">
                        {turn.fluency_metrics.fluency_summary}
                      </p>
                    )}
                  </div>

                  {/* Next Interlocutor Follow-up with its own TTS button */}
                  <div className="flex flex-wrap items-start justify-between gap-3 rounded-xl border-2 border-brand-cobalt/35 bg-brand-cobalt-soft/45 p-3.5">
                    <div className="space-y-1">
                      <p className="text-[11px] font-extrabold uppercase tracking-wider text-[#0369A1]">
                        Próxima pergunta do interlocutor
                      </p>
                      <p className="text-sm font-semibold text-ink-primary">
                        &ldquo;{turn.interlocutor_followup}&rdquo;
                      </p>
                    </div>
                    <TactileButton
                      variant="cobalt"
                      size="sm"
                      data-testid={`followup-tts-button-${turn.turn_number}`}
                      isLoading={ttsLoadingKey === followupKey}
                      onClick={() =>
                        void handlePlayTts(followupKey, turn.interlocutor_followup)
                      }
                      leftIcon={<Volume2 className="h-3.5 w-3.5" aria-hidden="true" />}
                    >
                      {ttsPlayingKey === followupKey ? "Ouvindo..." : "Ouvir follow-up"}
                    </TactileButton>
                  </div>

                  {/* Stage 1 Pending Hints Summary — strictly NO target_correction */}
                  {turn.pending_error_nodes.length > 0 && (
                    <div
                      data-testid={`turn-pending-hints-${turn.turn_number}`}
                      className="space-y-2.5 rounded-xl border-2 border-brand-amber/40 bg-brand-amber-soft/55 p-3.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5 text-xs font-extrabold text-[#9A5200]">
                          <Lightbulb className="h-4 w-4 text-brand-amber" aria-hidden="true" />
                          <span>
                            Pistas de Autocorreção Stage 1 ({turn.pending_error_nodes.length})
                          </span>
                        </div>
                        <Badge variant="amber">Bloco 3 · Tentativa 1</Badge>
                      </div>

                      <ul className="space-y-2">
                        {turn.pending_error_nodes.map((node) => (
                          <li
                            key={node.error_node_id}
                            className="rounded-xl border border-brand-amber/30 bg-white p-3 text-xs"
                          >
                            <div className="flex flex-wrap items-center gap-1.5">
                              <Badge variant="cobalt" data-hint-type={node.hint_type}>
                                {formatHintTypeLabel(node.hint_type)}
                              </Badge>
                              <Badge variant="neutral">
                                {formatErrorCategoryLabel(node.error_category)}
                              </Badge>
                            </div>
                            <p className="mt-1.5 font-semibold text-ink-primary">
                              {node.hint_prompt}
                            </p>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
