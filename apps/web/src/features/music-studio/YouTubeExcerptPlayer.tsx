"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AlertCircle, ExternalLink, Gauge, Pause, Play, RotateCcw } from "lucide-react";
import { Badge, TactileButton } from "@/shared/ui";

interface YouTubePlayerInstance {
  loadVideoById(options: {
    videoId: string;
    startSeconds?: number;
    endSeconds?: number;
  }): void;
  cueVideoById(options: {
    videoId: string;
    startSeconds?: number;
    endSeconds?: number;
  }): void;
  seekTo(seconds: number, allowSeekAhead?: boolean): void;
  playVideo(): void;
  pauseVideo(): void;
  getCurrentTime(): number;
  setPlaybackRate?(suggestedRate: number): void;
  destroy(): void;
}

interface YouTubePlayerNamespace {
  readonly Player: new (
    elementId: string,
    config: {
      videoId: string;
      playerVars?: Record<string, string | number>;
      events?: {
        onReady?: () => void;
        onStateChange?: (event: { data: number }) => void;
        onError?: (event: { data: number }) => void;
      };
    },
  ) => YouTubePlayerInstance;
  readonly PlayerState?: {
    readonly ENDED: number;
    readonly PLAYING: number;
    readonly PAUSED: number;
  };
}

declare global {
  interface Window {
    YT?: YouTubePlayerNamespace;
    onYouTubeIframeAPIReady?: () => void;
  }
}

let ytApiLoadPromise: Promise<void> | null = null;

function ensureYouTubeIframeApi(): Promise<void> {
  if (typeof window === "undefined") {
    return Promise.resolve();
  }
  if (window.YT?.Player) {
    return Promise.resolve();
  }
  if (ytApiLoadPromise) {
    return ytApiLoadPromise;
  }
  ytApiLoadPromise = new Promise<void>((resolve) => {
    const previousReady = window.onYouTubeIframeAPIReady;
    window.onYouTubeIframeAPIReady = () => {
      previousReady?.();
      resolve();
    };
    const existingScript = document.querySelector<HTMLScriptElement>(
      'script[src="https://www.youtube.com/iframe_api"]',
    );
    if (!existingScript) {
      const script = document.createElement("script");
      script.src = "https://www.youtube.com/iframe_api";
      script.async = true;
      document.head.appendChild(script);
    }
  });
  return ytApiLoadPromise;
}

export interface YouTubeExcerptPlayerProps {
  readonly videoId: string;
  readonly startSeconds: number;
  readonly endSeconds: number;
  readonly title: string;
  readonly tabModeActive?: boolean;
  readonly onExcerptFinished?: () => void;
  readonly onReplay?: (replaysCount: number) => void;
  readonly onTimeUpdate?: (currentSec: number) => void;
}

export function YouTubeExcerptPlayer({
  videoId,
  startSeconds,
  endSeconds,
  title,
  tabModeActive = false,
  onExcerptFinished,
  onReplay,
  onTimeUpdate,
}: YouTubeExcerptPlayerProps) {
  const reactId = useId().replace(/:/g, "");
  const containerId = `yt-excerpt-player-${reactId}`;

  const playerRef = useRef<YouTubePlayerInstance | null>(null);
  const pollRef = useRef<number | null>(null);
  const autoPausedRef = useRef<boolean>(false);

  const [isReady, setIsReady] = useState<boolean>(false);
  const [playerState, setPlayerState] = useState<"idle" | "playing" | "paused" | "finished">(
    "idle",
  );
  const [embedErrorCode, setEmbedErrorCode] = useState<number | null>(null);
  const [replaysCount, setReplaysCount] = useState<number>(0);
  const [calmSpeed, setCalmSpeed] = useState<boolean>(false);
  const [currentTimeSec, setCurrentTimeSec] = useState<number>(startSeconds);

  const onFinishedRef = useRef(onExcerptFinished);
  onFinishedRef.current = onExcerptFinished;
  const onTimeUpdateRef = useRef(onTimeUpdate);
  onTimeUpdateRef.current = onTimeUpdate;

  const stopPolling = useCallback(() => {
    if (pollRef.current !== null && typeof window !== "undefined") {
      window.clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }, []);

  const startPolling = useCallback(() => {
    stopPolling();
    if (typeof window === "undefined") {
      return;
    }
    pollRef.current = window.setInterval(() => {
      const player = playerRef.current;
      if (!player) {
        return;
      }
      try {
        const nowSec = player.getCurrentTime();
        if (typeof nowSec === "number" && !Number.isNaN(nowSec)) {
          setCurrentTimeSec(nowSec);
          onTimeUpdateRef.current?.(nowSec);
          if (nowSec >= endSeconds - 0.15 && !autoPausedRef.current) {
            autoPausedRef.current = true;
            player.pauseVideo();
            stopPolling();
            setPlayerState("finished");
            onFinishedRef.current?.();
          }
        }
      } catch {
        // Ignore transient IFrame bridge reads while re-cueing
      }
    }, 200);
  }, [endSeconds, stopPolling]);

  useEffect(() => {
    let cancelled = false;
    setEmbedErrorCode(null);
    setPlayerState("idle");
    setCurrentTimeSec(startSeconds);
    setReplaysCount(0);
    autoPausedRef.current = false;

    void ensureYouTubeIframeApi().then(() => {
      if (cancelled || !window.YT?.Player) {
        return;
      }
      if (playerRef.current) {
        try {
          playerRef.current.cueVideoById({
            videoId,
            startSeconds: Math.floor(startSeconds),
            endSeconds: Math.ceil(endSeconds),
          });
          setIsReady(true);
        } catch {
          // Fall back cleanly if instance needs re-mount
        }
        return;
      }

      playerRef.current = new window.YT.Player(containerId, {
        videoId,
        playerVars: {
          start: Math.floor(startSeconds),
          end: Math.ceil(endSeconds),
          rel: 0,
          modestbranding: 1,
          playsinline: 1,
          enablejsapi: 1,
        },
        events: {
          onReady: () => {
            if (!cancelled) {
              setIsReady(true);
            }
          },
          onStateChange: (event) => {
            if (cancelled) {
              return;
            }
            const playingCode = window.YT?.PlayerState?.PLAYING ?? 1;
            const pausedCode = window.YT?.PlayerState?.PAUSED ?? 2;
            const endedCode = window.YT?.PlayerState?.ENDED ?? 0;

            if (event.data === playingCode) {
              autoPausedRef.current = false;
              setPlayerState("playing");
              startPolling();
            } else if (event.data === pausedCode) {
              stopPolling();
              setPlayerState((prev) => (prev === "finished" ? "finished" : "paused"));
            } else if (event.data === endedCode) {
              stopPolling();
              setPlayerState("finished");
              onFinishedRef.current?.();
            }
          },
          onError: (event) => {
            if (!cancelled) {
              stopPolling();
              setEmbedErrorCode(event.data);
            }
          },
        },
      });
    });

    return () => {
      cancelled = true;
      stopPolling();
    };
  }, [containerId, endSeconds, startPolling, startSeconds, stopPolling, videoId]);

  useEffect(() => {
    return () => {
      stopPolling();
      if (playerRef.current) {
        try {
          playerRef.current.destroy();
        } catch {
          // Ignore unmount cleanup issues
        }
        playerRef.current = null;
      }
    };
  }, [stopPolling]);

  const handlePlaySegment = () => {
    const player = playerRef.current;
    if (!player) {
      return;
    }
    autoPausedRef.current = false;
    if (playerState === "finished" || currentTimeSec >= endSeconds - 0.5) {
      const nextCount = replaysCount + 1;
      setReplaysCount(nextCount);
      onReplay?.(nextCount);
    }
    try {
      player.loadVideoById({
        videoId,
        startSeconds,
        endSeconds,
      });
      player.setPlaybackRate?.(calmSpeed ? 0.85 : 1.0);
      setPlayerState("playing");
      startPolling();
    } catch {
      player.seekTo(startSeconds, true);
      player.playVideo();
    }
  };

  const handleReplayFromStart = () => {
    const player = playerRef.current;
    const nextCount = replaysCount + 1;
    setReplaysCount(nextCount);
    onReplay?.(nextCount);
    if (!player) {
      return;
    }
    autoPausedRef.current = false;
    player.seekTo(startSeconds, true);
    player.setPlaybackRate?.(calmSpeed ? 0.85 : 1.0);
    player.playVideo();
    setPlayerState("playing");
    startPolling();
  };

  const handlePause = () => {
    const player = playerRef.current;
    if (!player) {
      return;
    }
    player.pauseVideo();
    stopPolling();
    setPlayerState("paused");
  };

  const handleToggleCalmSpeed = () => {
    const nextSpeed = !calmSpeed;
    setCalmSpeed(nextSpeed);
    try {
      playerRef.current?.setPlaybackRate?.(nextSpeed ? 0.85 : 1.0);
    } catch {
      // Ignore if player not yet active
    }
  };

  const durationWindow = Math.max(1, Math.round(endSeconds - startSeconds));
  const youtubeWatchUrl = `https://www.youtube.com/watch?v=${encodeURIComponent(videoId)}&t=${Math.floor(startSeconds)}s`;

  return (
    <div data-testid="youtube-excerpt-player" className="space-y-3">
      <div className="relative aspect-video w-full overflow-hidden rounded-2xl border-2 border-slate-200 bg-slate-950 shadow-card">
        <div id={containerId} className="h-full w-full" title={title} />

        {embedErrorCode !== null && (
          <div
            role="alert"
            data-testid="youtube-embed-error"
            className="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-slate-950/95 p-6 text-center text-white"
          >
            <AlertCircle className="h-8 w-8 text-brand-amber" aria-hidden="true" />
            <div className="max-w-md space-y-1">
              <p className="font-display text-sm font-extrabold">
                Incorporação bloqueada pelo dono deste vídeo (erro {embedErrorCode})
              </p>
              <p className="text-xs leading-relaxed text-slate-300">
                Você pode abrir o trecho direto no YouTube ou adicionar uma versão Lyric Video /
                Official Audio logo abaixo para gerar o player aqui dentro.
              </p>
            </div>
            <a
              href={youtubeWatchUrl}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-xl bg-brand-cobalt px-3.5 py-2 text-xs font-extrabold text-white hover:opacity-90"
            >
              <span>Ouvir trecho no YouTube</span>
              <ExternalLink className="h-3.5 w-3.5" aria-hidden="true" />
            </a>
          </div>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-2xl border-2 border-slate-200 bg-white px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          {playerState === "playing" ? (
            <TactileButton
              type="button"
              variant="cobalt"
              size="sm"
              data-testid="music-pause-button"
              onClick={handlePause}
              leftIcon={<Pause className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              Pausar trecho
            </TactileButton>
          ) : (
            <TactileButton
              type="button"
              variant="primary"
              size="sm"
              disabled={!isReady && embedErrorCode !== null}
              data-testid="music-play-excerpt-button"
              onClick={handlePlaySegment}
              leftIcon={<Play className="h-3.5 w-3.5" aria-hidden="true" />}
            >
              {playerState === "finished"
                ? `Ouvir trecho de novo (${durationWindow}s)`
                : `Tocar trecho (${durationWindow}s)`}
            </TactileButton>
          )}

          <TactileButton
            type="button"
            variant="outline"
            size="sm"
            data-testid="music-replay-button"
            onClick={handleReplayFromStart}
            leftIcon={<RotateCcw className="h-3.5 w-3.5" aria-hidden="true" />}
          >
            Reiniciar recorte
          </TactileButton>

          <button
            type="button"
            data-testid="music-speed-toggle"
            aria-pressed={calmSpeed}
            onClick={handleToggleCalmSpeed}
            className="inline-flex items-center gap-1.5 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-1.5 text-xs font-extrabold text-ink-secondary transition-colors hover:border-brand-cobalt hover:text-[#0369A1]"
          >
            <Gauge className="h-3.5 w-3.5 text-brand-cobalt" aria-hidden="true" />
            <span>{calmSpeed ? "Velocidade 0.85x (Calma)" : "Velocidade 1.0x"}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {playerState === "finished" && (
            <Badge variant="emerald" data-testid="music-player-paused-badge">
              Trecho concluído — responda ao desafio
            </Badge>
          )}
          <span className="text-[11px] font-bold text-ink-muted tabular-nums-strict">
            {startSeconds.toFixed(1)}s &rarr; {endSeconds.toFixed(1)}s
            {tabModeActive ? " · Replays sem penalidade" : ""}
          </span>
        </div>
      </div>
    </div>
  );
}
