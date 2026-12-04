"use client";

import { useState, type FormEvent } from "react";
import { AlertCircle, ChevronDown, ChevronUp, PlusCircle, Search, Sparkles } from "lucide-react";
import { ApiClientError, type ApiClientPort } from "@/shared/api/client";
import type {
  MusicCurateResponse,
  MusicSearchCandidateDTO,
} from "@/shared/api/contracts";
import { Badge, Card, CardContent, TactileButton } from "@/shared/ui";

export interface MusicCuratorPanelProps {
  readonly youtubeApiConfigured: boolean;
  readonly apiClient: ApiClientPort;
  readonly onTrackCurated: (res: MusicCurateResponse) => void;
}

export function MusicCuratorPanel({
  youtubeApiConfigured,
  apiClient,
  onTrackCurated,
}: MusicCuratorPanelProps) {
  const [isOpen, setIsOpen] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [isSearching, setIsSearching] = useState<boolean>(false);
  const [candidates, setCandidates] = useState<readonly MusicSearchCandidateDTO[]>([]);

  const [videoIdOrUrl, setVideoIdOrUrl] = useState<string>("");
  const [trackTitle, setTrackTitle] = useState<string>("");
  const [artistName, setArtistName] = useState<string>("");
  const [rawLrcText, setRawLrcText] = useState<string>("");
  const [audioOffsetSec, setAudioOffsetSec] = useState<number>(0);

  const [isCurating, setIsCurating] = useState<boolean>(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const handleSearch = async (evt: FormEvent) => {
    evt.preventDefault();
    if (!apiClient.searchMusicVideos || searchQuery.trim().length < 2) {
      return;
    }
    setIsSearching(true);
    setErrorMessage(null);
    try {
      const resp = await apiClient.searchMusicVideos({
        query: searchQuery.trim(),
        max_results: 5,
      });
      setCandidates(resp.candidates);
      if (resp.candidates.length === 0) {
        setErrorMessage("Nenhum vídeo embedável encontrado para essa busca.");
      }
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : "Erro ao consultar YouTube Data API v3.";
      setErrorMessage(msg);
    } finally {
      setIsSearching(false);
    }
  };

  const curateFromInputs = async (
    targetVideo: string,
    titleOverride?: string,
    artistOverride?: string,
  ) => {
    if (!apiClient.curateMusicTrack || !targetVideo.trim()) {
      return;
    }
    setIsCurating(true);
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const res = await apiClient.curateMusicTrack({
        video_id_or_url: targetVideo.trim(),
        track_title: (titleOverride ?? trackTitle).trim() || undefined,
        artist_name: (artistOverride ?? artistName).trim() || undefined,
        raw_lrc_text: rawLrcText.trim() || undefined,
        audio_offset_sec: Number.isFinite(audioOffsetSec) ? audioOffsetSec : 0,
      });
      setSuccessMessage(
        `Música "${res.track.title}" pronta (${res.track.excerpts.length} trecho(s) · fonte ${res.lrc_source}).`,
      );
      onTrackCurated(res);
    } catch (error: unknown) {
      const msg =
        error instanceof ApiClientError
          ? error.message
          : "Não foi possível gerar exercícios para esta música.";
      setErrorMessage(msg);
    } finally {
      setIsCurating(false);
    }
  };

  return (
    <Card data-testid="music-curator-panel">
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 py-3.5">
        <div className="flex items-center gap-2">
          <PlusCircle className="h-4 w-4 text-brand-cobalt" aria-hidden="true" />
          <h2 className="font-display text-sm font-extrabold text-ink-primary">
            Adicionar música (YouTube + Letra .LRC + IA)
          </h2>
          <Badge variant={youtubeApiConfigured ? "emerald" : "neutral"}>
            {youtubeApiConfigured ? "YouTube API v3 ativa" : "Modo link + LRCLIB"}
          </Badge>
        </div>

        <button
          type="button"
          data-testid="music-curator-toggle"
          aria-expanded={isOpen}
          onClick={() => setIsOpen((prev) => !prev)}
          className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-bold text-ink-secondary hover:border-brand-cobalt hover:text-[#0369A1]"
        >
          <span>{isOpen ? "Recolher" : "Adicionar música"}</span>
          {isOpen ? (
            <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
          )}
        </button>
      </div>

      {isOpen && (
        <CardContent className="space-y-4 border-t border-slate-200/80 pt-4">
          {youtubeApiConfigured && (
            <form onSubmit={(e) => void handleSearch(e)} className="space-y-3">
              <div className="flex flex-col gap-2 sm:flex-row">
                <input
                  type="text"
                  data-testid="music-youtube-search-input"
                  value={searchQuery}
                  onChange={(evt) => setSearchQuery(evt.target.value)}
                  placeholder="Buscar no YouTube (ex.: Bruno Mars Count on Me lyrics)"
                  className="flex-1 rounded-xl border-2 border-slate-200 bg-surface-canvas px-3 py-2 text-xs font-semibold text-ink-primary focus:border-brand-cobalt focus:outline-none"
                />
                <TactileButton
                  type="submit"
                  variant="cobalt"
                  size="sm"
                  isLoading={isSearching}
                  disabled={searchQuery.trim().length < 2 || isSearching}
                  leftIcon={<Search className="h-3.5 w-3.5" aria-hidden="true" />}
                >
                  Buscar no YouTube
                </TactileButton>
              </div>

              {candidates.length > 0 && (
                <div className="grid gap-2">
                  {candidates.map((cand) => (
                    <div
                      key={cand.video_id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-surface-canvas p-2.5"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-xs font-extrabold text-ink-primary">
                          {cand.title}
                        </p>
                        <p className="text-[11px] font-semibold text-ink-muted">
                          {cand.channel_title} ·{" "}
                          {cand.lrclib_synced_available
                            ? "Letra .LRC pronta no LRCLIB"
                            : "Cole .LRC manualmente"}
                        </p>
                      </div>
                      <TactileButton
                        type="button"
                        variant="primary"
                        size="sm"
                        disabled={isCurating}
                        onClick={() => {
                          setVideoIdOrUrl(cand.video_id);
                          setTrackTitle(cand.inferred_track_title);
                          setArtistName(cand.inferred_artist);
                          if (cand.lrclib_synced_available) {
                            void curateFromInputs(
                              cand.video_id,
                              cand.inferred_track_title,
                              cand.inferred_artist,
                            );
                          }
                        }}
                      >
                        Selecionar
                      </TactileButton>
                    </div>
                  ))}
                </div>
              )}
            </form>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1 sm:col-span-2">
              <label
                htmlFor="curator-youtube-url"
                className="block text-xs font-extrabold text-ink-primary"
              >
                Link ou ID do vídeo no YouTube *
              </label>
              <input
                id="curator-youtube-url"
                type="text"
                data-testid="music-curate-url-input"
                value={videoIdOrUrl}
                onChange={(evt) => setVideoIdOrUrl(evt.target.value)}
                placeholder="Ex.: https://www.youtube.com/watch?v=LanCLS_hIo4"
                className="w-full rounded-xl border-2 border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-ink-primary focus:border-brand-cobalt focus:outline-none"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="curator-track-title"
                className="block text-xs font-bold text-ink-secondary"
              >
                Nome da música (ajuda no LRCLIB)
              </label>
              <input
                id="curator-track-title"
                type="text"
                data-testid="music-curate-title-input"
                value={trackTitle}
                onChange={(evt) => setTrackTitle(evt.target.value)}
                placeholder="Ex.: Three Little Birds"
                className="w-full rounded-xl border-2 border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-ink-primary focus:border-brand-cobalt focus:outline-none"
              />
            </div>

            <div className="space-y-1">
              <label
                htmlFor="curator-artist-name"
                className="block text-xs font-bold text-ink-secondary"
              >
                Artista (ajuda no LRCLIB)
              </label>
              <input
                id="curator-artist-name"
                type="text"
                data-testid="music-curate-artist-input"
                value={artistName}
                onChange={(evt) => setArtistName(evt.target.value)}
                placeholder="Ex.: Bob Marley"
                className="w-full rounded-xl border-2 border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-ink-primary focus:border-brand-cobalt focus:outline-none"
              />
            </div>

            <div className="space-y-1 sm:col-span-2">
              <label
                htmlFor="curator-raw-lrc"
                className="block text-xs font-bold text-ink-secondary"
              >
                Letra sincronizada (.lrc) — opcional se o LRCLIB encontrar automaticamente
              </label>
              <textarea
                id="curator-raw-lrc"
                rows={4}
                data-testid="music-curate-lrc-textarea"
                value={rawLrcText}
                onChange={(evt) => setRawLrcText(evt.target.value)}
                placeholder="[00:15.21] Don't worry about a thing&#10;[00:20.95] 'Cause every little thing gonna be alright"
                className="w-full rounded-xl border-2 border-slate-200 bg-white p-3 font-mono text-xs text-ink-primary focus:border-brand-cobalt focus:outline-none"
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 sm:col-span-2">
              <label className="flex items-center gap-2 text-xs font-bold text-ink-secondary">
                <span>Ajuste de intro (s):</span>
                <input
                  type="number"
                  step="0.5"
                  min={-30}
                  max={30}
                  value={audioOffsetSec}
                  onChange={(evt) => setAudioOffsetSec(Number(evt.target.value) || 0)}
                  className="w-20 rounded-xl border-2 border-slate-200 bg-white px-2.5 py-1 text-xs font-bold text-ink-primary"
                />
              </label>

              <TactileButton
                type="button"
                variant="primary"
                size="sm"
                isLoading={isCurating}
                disabled={videoIdOrUrl.trim().length < 5 || isCurating}
                data-testid="music-curate-submit"
                onClick={() => void curateFromInputs(videoIdOrUrl)}
                leftIcon={<Sparkles className="h-3.5 w-3.5" aria-hidden="true" />}
              >
                Gerar Desafios com Gemini
              </TactileButton>
            </div>
          </div>

          {errorMessage && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-xl border-2 border-brand-coral/40 bg-brand-coral-soft px-3.5 py-2 text-xs font-bold text-[#B91C1C]"
            >
              <AlertCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{errorMessage}</span>
            </div>
          )}

          {successMessage && (
            <p className="text-xs font-bold text-[#2B6B00]">{successMessage}</p>
          )}
        </CardContent>
      )}
    </Card>
  );
}
