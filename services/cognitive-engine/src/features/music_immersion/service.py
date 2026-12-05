"""Domain orchestration service for Music Immersion, Context Inference, and FSRS sync."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fsrs import Rating

from core.clock import ClockPort
from core.config import get_settings
from core.embeddings import EmbeddingPort
from core.exceptions import CognitiveEngineError, ResourceNotFoundError
from core.gemini_client import GeminiPort, TabPromptContext
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    PerformanceSignals,
    TaskMeasureType,
)
from features.fsrs_scheduler.service import FSRSSchedulerService
from features.learner_profile.service import load_learner_profile
from features.memory_rag.ingestion import (
    CHUNK_DEDUP_MIN_COSINE,
    DEBT_FREEZE_THRESHOLD_SEC,
    MAX_NEW_UNITS_PER_DAY,
)
from features.memory_rag.repository import MemoryRAGRepositoryPort
from features.memory_rag.schemas import LearningUnitDocument, SalienceLevel, UnitType
from features.music_immersion.lrc_parser import (
    normalize_and_clamp_excerpt,
    parse_lrc,
    shuffle_challenge_options,
)
from features.music_immersion.lrclib_client import LrclibClientPort
from features.music_immersion.repository import MusicRepositoryPort
from features.music_immersion.schemas import (
    MusicAttemptRecord,
    MusicAttemptRequest,
    MusicAttemptResponse,
    MusicCatalogResponse,
    MusicCurateRequest,
    MusicCurateResponse,
    MusicExcerptRecord,
    MusicExcerptViewDTO,
    MusicPracticeRequest,
    MusicPracticeResponse,
    MusicSearchCandidateDTO,
    MusicSearchResponse,
    MusicTrackRecord,
    MusicTrackWithExcerptsDTO,
    PublicDetectiveChallengeDTO,
)
from features.music_immersion.seed_catalog import ensure_seed_music_catalog
from features.music_immersion.youtube_client import (
    YouTubeClientPort,
    extract_youtube_video_id,
    split_artist_and_title,
)
from features.session_orch.gamification import (
    apply_consistency_xp,
    build_gamification_snapshot,
    local_date_str,
)
from features.session_orch.tab_adaptation import (
    TAB_MAX_NEW_UNITS_PER_DAY,
    TAB_PACING_GUARD_SESSIONS_THRESHOLD,
)

_CEFR_RANK: dict[str, int] = {
    "PRE_A1": 0,
    "pre_A1": 0,
    "A1": 1,
    "A2": 2,
    "B1": 3,
    "B2": 4,
    "C1": 5,
    "C2": 6,
}
XP_MUSIC_CORRECT: int = 15
XP_MUSIC_EFFORT: int = 5
XP_MUSIC_PRACTICE_BONUS: int = 10
TAB_RECOMMENDED_EXCERPT_CAP: int = 2
TAB_BREAK_INTERVAL: int = 2


MUSIC_CHUNK_NEEDS_OWN_SENTENCE_PT: str = (
    "A expressão entra na sua memória quando você escrever ou falar uma frase sua com ela."
)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _to_excerpt_view(
    excerpt: MusicExcerptRecord,
    attempt: MusicAttemptRecord | None,
) -> MusicExcerptViewDTO:
    is_completed = attempt is not None and attempt.is_correct
    full_ch = excerpt.detectiveChallenge
    public_challenge = (
        PublicDetectiveChallengeDTO(
            question=full_ch.question,
            options=list(full_ch.options),
            correctIndex=full_ch.correctIndex,
            contextClue=full_ch.contextClue,
            formNote=full_ch.formNote,
        )
        if is_completed
        else PublicDetectiveChallengeDTO(
            question=full_ch.question,
            options=list(full_ch.options),
        )
    )
    return MusicExcerptViewDTO(
        excerpt_id=excerpt.excerpt_id,
        track_id=excerpt.track_id,
        video_id=excerpt.video_id,
        cefr_band=excerpt.cefr_band,
        startSeconds=excerpt.startSeconds,
        endSeconds=excerpt.endSeconds,
        lines=list(excerpt.lines),
        target_phrase=excerpt.target.phrase,
        target_type=excerpt.target.type,
        target_register=excerpt.target.register,
        spokenToStandard=list(excerpt.target.spokenToStandard) if is_completed else [],
        challenge=public_challenge,
        completed=is_completed,
        last_is_correct=attempt.is_correct if attempt is not None else None,
        saved_fsrs_unit_id=attempt.saved_fsrs_unit_id if attempt is not None else None,
        practice_completed=attempt.practice_completed if attempt is not None else False,
        practice_sentence=attempt.practice_sentence if attempt is not None else "",
    )


class MusicImmersionService:
    """Coordinates YouTube/LRCLIB curation, Gemini challenges, FSRS chunks, and TAB pacing."""

    def __init__(
        self,
        *,
        music_repo: MusicRepositoryPort,
        rag_repo: MemoryRAGRepositoryPort,
        embedding_provider: EmbeddingPort,
        gemini_client: GeminiPort,
        youtube_client: YouTubeClientPort,
        lrclib_client: LrclibClientPort,
        fsrs_service: FSRSSchedulerService,
        clock: ClockPort,
    ) -> None:
        self._music_repo = music_repo
        self._rag_repo = rag_repo
        self._embeddings = embedding_provider
        self._gemini = gemini_client
        self._youtube = youtube_client
        self._lrclib = lrclib_client
        self._fsrs_service = fsrs_service
        self._clock = clock

    async def _resolve_user_context(
        self,
        *,
        user_id: UUID,
        default_cefr_band: str,
        default_timezone: str,
    ) -> tuple[str, str, bool, str]:
        profile = await self._rag_repo.get_user_profile(user_id)
        cefr_band = (
            str(profile["cefr_band"])
            if profile and isinstance(profile.get("cefr_band"), str)
            else default_cefr_band
        )
        timezone = (
            str(profile["timezone"])
            if profile and isinstance(profile.get("timezone"), str)
            else default_timezone
        )
        is_tab = bool(profile and profile.get("cognitive_profile") == "tab_support")
        energy_mood = str((profile.get("preferred_energy_mood") if profile else None) or "stable")
        return cefr_band, timezone, is_tab, energy_mood

    async def get_catalog(
        self,
        *,
        user_id: UUID,
        default_cefr_band: str,
        default_timezone: str = "America/Sao_Paulo",
    ) -> MusicCatalogResponse:
        """Return curated tracks ordered closest to user CEFR band with learner progress."""
        now_utc = _ensure_utc(self._clock.now_utc())
        cefr_band, timezone, is_tab, _mood = await self._resolve_user_context(
            user_id=user_id,
            default_cefr_band=default_cefr_band,
            default_timezone=default_timezone,
        )
        grace_days = get_settings().streak_grace_days  # v2 (p6): margin for every profile
        raw_gam = await self._rag_repo.get_gamification(user_id)
        gamification = build_gamification_snapshot(
            raw_gam,
            now_utc=now_utc,
            user_timezone=timezone,
            streak_grace_days=grace_days,
        )

        tracks = await self._music_repo.list_tracks()
        if not tracks:
            await ensure_seed_music_catalog(self._music_repo)
            tracks = await self._music_repo.list_tracks()
        attempts = await self._music_repo.list_attempts_for_user(user_id)
        attempt_by_excerpt = {att.excerpt_id: att for att in attempts}

        user_rank = _CEFR_RANK.get(cefr_band.upper(), 3)
        tracks.sort(
            key=lambda tr: (
                abs(_CEFR_RANK.get(tr.cefr_band.upper(), 3) - user_rank),
                tr.source != "manual" and tr.source != "youtube_api",
            )
        )

        track_dtos: list[MusicTrackWithExcerptsDTO] = []
        for track in tracks:
            excerpts = await self._music_repo.list_excerpts_for_track(track.track_id)
            if not excerpts:
                continue
            track_dtos.append(
                MusicTrackWithExcerptsDTO(
                    track_id=track.track_id,
                    video_id=track.video_id,
                    title=track.title,
                    artist=track.artist,
                    channel_title=track.channel_title,
                    thumbnail_url=track.thumbnail_url,
                    duration_seconds=track.duration_seconds,
                    embeddable=track.embeddable,
                    cefr_band=track.cefr_band,
                    source=track.source,
                    excerpts=[
                        _to_excerpt_view(ex, attempt_by_excerpt.get(ex.excerpt_id))
                        for ex in excerpts
                    ],
                )
            )

        return MusicCatalogResponse(
            tracks=track_dtos,
            youtube_api_configured=self._youtube.is_configured,
            cefr_band=cefr_band,
            tab_mode_active=is_tab,
            tab_recommended_excerpt_cap=TAB_RECOMMENDED_EXCERPT_CAP if is_tab else None,
            tab_break_interval=TAB_BREAK_INTERVAL if is_tab else None,
            gamification=gamification,
        )

    async def search_youtube(
        self,
        *,
        query: str,
        max_results: int = 5,
    ) -> MusicSearchResponse:
        """Search embeddable YouTube music videos and probe LRCLIB availability."""
        if not self._youtube.is_configured:
            return MusicSearchResponse(youtube_api_configured=False, candidates=[])

        hits = await self._youtube.search_embeddable_music(query, max_results=max_results)

        async def _probe_hit(meta: object) -> MusicSearchCandidateDTO:
            from features.music_immersion.youtube_client import YouTubeVideoMetadata

            assert isinstance(meta, YouTubeVideoMetadata)
            artist, clean_title = split_artist_and_title(meta.title, meta.channel_title)
            synced = await self._lrclib.fetch_synced_lyrics(
                track_name=clean_title or meta.title,
                artist_name=artist,
                duration_seconds=meta.duration_seconds or None,
            )
            return MusicSearchCandidateDTO(
                video_id=meta.video_id,
                title=meta.title,
                channel_title=meta.channel_title,
                thumbnail_url=meta.thumbnail_url,
                duration_seconds=meta.duration_seconds,
                embeddable=meta.embeddable,
                lrclib_synced_available=bool(synced),
                inferred_artist=artist,
                inferred_track_title=clean_title or meta.title,
            )

        candidates = list(await asyncio.gather(*[_probe_hit(hit) for hit in hits]))
        return MusicSearchResponse(youtube_api_configured=True, candidates=candidates)

    async def curate_track(
        self,
        *,
        user_id: UUID,
        request: MusicCurateRequest,
        default_cefr_band: str,
        default_timezone: str = "America/Sao_Paulo",
    ) -> MusicCurateResponse:
        """Validate YouTube embeddability, resolve .lrc, curate Detective challenges via Gemini."""
        video_id = extract_youtube_video_id(request.video_id_or_url)
        if not video_id:
            raise CognitiveEngineError(
                "Informe uma URL ou ID de vídeo válido do YouTube (11 caracteres).",
                code="INVALID_YOUTUBE_URL",
            )

        user_cefr, _tz, is_tab, energy_mood = await self._resolve_user_context(
            user_id=user_id,
            default_cefr_band=default_cefr_band,
            default_timezone=default_timezone,
        )
        effective_cefr = (request.target_cefr_band or user_cefr).strip().upper() or "B1"

        existing_track = await self._music_repo.get_track_by_video_id(video_id)
        if existing_track is not None and not (request.raw_lrc_text or "").strip():
            excerpts = await self._music_repo.list_excerpts_for_track(existing_track.track_id)
            if excerpts:
                attempts = await self._music_repo.list_attempts_for_user(user_id)
                attempt_map = {a.excerpt_id: a for a in attempts}
                return MusicCurateResponse(
                    track=MusicTrackWithExcerptsDTO(
                        track_id=existing_track.track_id,
                        video_id=existing_track.video_id,
                        title=existing_track.title,
                        artist=existing_track.artist,
                        channel_title=existing_track.channel_title,
                        thumbnail_url=existing_track.thumbnail_url,
                        duration_seconds=existing_track.duration_seconds,
                        embeddable=existing_track.embeddable,
                        cefr_band=existing_track.cefr_band,
                        source=existing_track.source,
                        excerpts=[
                            _to_excerpt_view(ex, attempt_map.get(ex.excerpt_id)) for ex in excerpts
                        ],
                    ),
                    lrc_source="existing_track",
                    newly_generated_count=0,
                )

        meta = await self._youtube.get_video_metadata(video_id)
        if not meta.embeddable:
            raise CognitiveEngineError(
                "Este vídeo do YouTube bloqueia reprodução incorporada (embeddable=false). "
                "Tente outra versão como Official Audio ou Lyric Video.",
                code="YOUTUBE_NOT_EMBEDDABLE",
            )

        inferred_artist, inferred_title = split_artist_and_title(meta.title, meta.channel_title)
        title = (request.track_title or inferred_title or meta.title).strip()
        artist = (request.artist_name or inferred_artist).strip()

        raw_lrc = (request.raw_lrc_text or "").strip()
        lrc_source: str = "manual"
        if not raw_lrc:
            fetched = await self._lrclib.fetch_synced_lyrics(
                track_name=title,
                artist_name=artist,
                duration_seconds=meta.duration_seconds or None,
            )
            if not fetched:
                raise CognitiveEngineError(
                    "Não encontramos letra sincronizada (.lrc) automática para esta música. "
                    "Cole a letra com timestamps [mm:ss.xx] para gerar os desafios.",
                    code="LRC_LYRICS_NOT_FOUND",
                )
            raw_lrc = fetched
            lrc_source = "lrclib"

        parsed_lines = parse_lrc(raw_lrc)
        if not parsed_lines:
            raise CognitiveEngineError(
                "Nenhuma linha com timestamp válido [mm:ss.xx] foi encontrada na letra .lrc.",
                code="INVALID_LRC_FORMAT",
            )

        tab_context = (
            TabPromptContext(
                enabled=True,
                energy_mood_state=energy_mood
                if energy_mood in {"low_energy", "stable", "accelerated"}
                else "stable",  # type: ignore[arg-type]
                cefr_band=effective_cefr,
            )
            if is_tab
            else None
        )
        curation = await self._gemini.curate_music_excerpts(
            title=title,
            artist=artist,
            cefr_band=effective_cefr,
            timed_lines=parsed_lines,
            tab_context=tab_context,
        )
        if not curation.selectedExcerpts:
            raise CognitiveEngineError(
                "Não foi possível extrair um trecho contextual válido desta letra.",
                code="NO_EXCERPTS_EXTRACTED",
            )

        now_utc = _ensure_utc(self._clock.now_utc())
        track_source = "youtube_api" if self._youtube.is_configured else "manual"
        track_record = (
            existing_track.model_copy(
                update={
                    "title": title,
                    "artist": artist,
                    "cefr_band": effective_cefr,
                    "audio_offset_sec": request.audio_offset_sec,
                }
            )
            if existing_track is not None
            else MusicTrackRecord(
                track_id=uuid4(),
                video_id=video_id,
                title=title,
                artist=artist,
                channel_title=meta.channel_title,
                thumbnail_url=meta.thumbnail_url,
                duration_seconds=meta.duration_seconds,
                embeddable=meta.embeddable,
                cefr_band=effective_cefr,
                audio_offset_sec=request.audio_offset_sec,
                source=track_source,
                created_at=now_utc,
            )
        )
        saved_track = await self._music_repo.upsert_track(track_record)

        stored_excerpts: list[MusicExcerptRecord] = []
        for raw_excerpt in curation.selectedExcerpts[:3]:
            clamped = normalize_and_clamp_excerpt(
                raw_excerpt,
                duration_seconds=saved_track.duration_seconds,
                audio_offset_sec=request.audio_offset_sec,
            )
            excerpt_id = uuid4()
            shuffled_challenge = shuffle_challenge_options(
                clamped.detectiveChallenge,
                seed_key=f"{video_id}:{excerpt_id}:{clamped.target.phrase}",
            )
            rec = MusicExcerptRecord(
                excerpt_id=excerpt_id,
                track_id=saved_track.track_id,
                video_id=video_id,
                cefr_band=effective_cefr,
                startSeconds=clamped.startSeconds,
                endSeconds=clamped.endSeconds,
                lines=clamped.lines,
                target=clamped.target,
                detectiveChallenge=shuffled_challenge,
                created_at=now_utc,
            )
            stored_excerpts.append(await self._music_repo.upsert_excerpt(rec))

        all_excerpts = await self._music_repo.list_excerpts_for_track(saved_track.track_id)
        return MusicCurateResponse(
            track=MusicTrackWithExcerptsDTO(
                track_id=saved_track.track_id,
                video_id=saved_track.video_id,
                title=saved_track.title,
                artist=saved_track.artist,
                channel_title=saved_track.channel_title,
                thumbnail_url=saved_track.thumbnail_url,
                duration_seconds=saved_track.duration_seconds,
                embeddable=saved_track.embeddable,
                cefr_band=saved_track.cefr_band,
                source=saved_track.source,
                excerpts=[_to_excerpt_view(ex, None) for ex in all_excerpts],
            ),
            lrc_source="manual" if lrc_source == "manual" else "lrclib",
            newly_generated_count=len(stored_excerpts),
        )

    async def _maybe_save_chunk_to_fsrs(
        self,
        *,
        user_id: UUID,
        excerpt: MusicExcerptRecord,
        is_tab: bool,
        energy_mood: str,
        user_timezone: str,
        now_utc: datetime,
        own_sentence: str,
    ) -> tuple[UUID | None, str | None]:
        """Persist target phrase as atomic ActiveChunk <= 150 tokens within FSRS cap.

        v2 (p20, p27): the anchor is ALWAYS the learner's own sentence, never the lyrics.
        """
        if not own_sentence.strip():
            return None, MUSIC_CHUNK_NEEDS_OWN_SENTENCE_PT
        sessions_today = 0
        recent_sessions = await self._rag_repo.list_recent_sessions(user_id=user_id, limit=30)
        today_str = local_date_str(now_utc, user_timezone)
        for sess in recent_sessions:
            raw_created = sess.get("created_at")
            if isinstance(raw_created, datetime) and (
                local_date_str(_ensure_utc(raw_created), user_timezone) == today_str
            ):
                sessions_today += 1
            elif isinstance(raw_created, str):
                try:
                    parsed_dt = datetime.fromisoformat(raw_created)
                    if local_date_str(_ensure_utc(parsed_dt), user_timezone) == today_str:
                        sessions_today += 1
                except ValueError:
                    pass

        pacing_guard = is_tab and (
            energy_mood == "accelerated" or sessions_today >= TAB_PACING_GUARD_SESSIONS_THRESHOLD
        )
        if pacing_guard:
            return (
                None,
                "Modo calmo ativo: expressão praticada sem sobrecarregar novos cartões hoje.",
            )

        due_cost = await self._rag_repo.estimate_due_review_cost_seconds(
            user_id=user_id,
            now_utc=now_utc,
            fsrs_factor=19.0 / 81.0,
            fsrs_decay=-0.5,
        )
        if due_cost >= DEBT_FREEZE_THRESHOLD_SEC:
            return (
                None,
                "Você já tem revisões prontas suficientes hoje; mantivemos a fila FSRS leve.",
            )

        daily_cap = TAB_MAX_NEW_UNITS_PER_DAY if is_tab else MAX_NEW_UNITS_PER_DAY
        created_today = await self._rag_repo.count_new_units_created_on_local_date(
            user_id=user_id,
            local_date=today_str,
            user_timezone=user_timezone,
        )
        if created_today >= daily_cap:
            return (
                None,
                f"Limite diário de {daily_cap} novos itens já atingido para proteger retenção.",
            )

        anchor_line = own_sentence.strip()[:180]
        raw_emb_text = (
            f"[chunk:{excerpt.cefr_band}] {excerpt.target.phrase} "
            f"| type: {excerpt.target.type} | anchor: {anchor_line}"
        )
        emb_words = raw_emb_text.split()
        bounded_emb_text = " ".join(emb_words[:110])
        embedding = (await self._embeddings.embed_texts([bounded_emb_text]))[0]

        duplicate = await self._rag_repo.find_similar_learning_unit(
            user_id=user_id,
            unit_type=UnitType.ACTIVE_CHUNK,
            query_embedding=embedding,
            min_cosine=CHUNK_DEDUP_MIN_COSINE,
        )
        if duplicate is not None:
            existing_unit, _sim = duplicate
            return existing_unit.unit_id, None

        new_chunk = LearningUnitDocument(
            unit_id=uuid4(),
            user_id=user_id,
            unit_type=UnitType.ACTIVE_CHUNK,
            cefr_band=excerpt.cefr_band,
            origin_mode="music_immersion",
            canonical_text=excerpt.target.phrase,
            syntactic_frame=excerpt.target.type,
            abstract_rule=excerpt.detectiveChallenge.contextClue[:200],
            contrastive_explanation=excerpt.detectiveChallenge.formNote[:220],
            user_anchor_sentence=anchor_line,
            salience_level=SalienceLevel.SALIENT,
            noticed=True,
            memory_stage=MemoryStage.DECLARATIVE,
            fsrs=FSRSCardState(due_at=now_utc, stability=0.0, difficulty=5.0, fsrs_state=0),
            embedding_text=bounded_emb_text,
            embedding=embedding,
            created_at=now_utc,
            updated_at=now_utc,
        )
        saved = await self._rag_repo.upsert_learning_unit(new_chunk)
        return saved.unit_id, None

    async def submit_attempt(
        self,
        *,
        user_id: UUID,
        excerpt_id: UUID,
        request: MusicAttemptRequest,
        default_cefr_band: str,
        default_timezone: str = "America/Sao_Paulo",
    ) -> MusicAttemptResponse:
        """Evaluate Detective choice, reveal Context Clue + Focus on Form, and sync FSRS."""
        excerpt = await self._music_repo.get_excerpt(excerpt_id)
        if excerpt is None:
            raise ResourceNotFoundError(
                f"Music excerpt '{excerpt_id}' was not found.",
                details={"excerpt_id": str(excerpt_id)},
            )

        now_utc = _ensure_utc(self._clock.now_utc())
        _cefr, timezone, is_tab, energy_mood = await self._resolve_user_context(
            user_id=user_id,
            default_cefr_band=default_cefr_band,
            default_timezone=default_timezone,
        )
        prior_attempt = await self._music_repo.get_attempt(user_id, excerpt_id)
        was_already_solved = bool(prior_attempt and prior_attempt.is_correct)

        is_correct = request.selected_index == excerpt.detectiveChallenge.correctIndex
        xp_delta = 0
        if not was_already_solved:
            xp_delta = XP_MUSIC_CORRECT if is_correct else XP_MUSIC_EFFORT

        grace_days = get_settings().streak_grace_days  # v2 (p6): margin for every profile
        raw_gam = await self._rag_repo.get_gamification(user_id)
        current_gam = build_gamification_snapshot(
            raw_gam,
            now_utc=now_utc,
            user_timezone=timezone,
            streak_grace_days=grace_days,
        )
        if xp_delta > 0:
            updated_gam = apply_consistency_xp(
                current_gam,
                xp_delta=xp_delta,
                now_utc=now_utc,
                user_timezone=timezone,
                streak_grace_days=grace_days,
            )
            await self._rag_repo.upsert_gamification(user_id, updated_gam.model_dump(mode="python"))
        else:
            updated_gam = current_gam

        fsrs_unit_id = prior_attempt.saved_fsrs_unit_id if prior_attempt else None
        fsrs_skipped_reason: str | None = None
        if request.save_to_fsrs and is_correct and fsrs_unit_id is None:
            # v2: recognizing the phrase (multiple choice) is a step, not a unit. The
            # Expression is registered only from the learner's own sentence (practice step).
            fsrs_skipped_reason = MUSIC_CHUNK_NEEDS_OWN_SENTENCE_PT
        _ = energy_mood
        learner_profile = await load_learner_profile(self._rag_repo, user_id)
        practice_invited = not learner_profile.preferences.multiple_choice_only
        if not practice_invited:
            fsrs_skipped_reason = None

        attempt_record = MusicAttemptRecord(
            attempt_id=prior_attempt.attempt_id if prior_attempt else uuid4(),
            user_id=user_id,
            excerpt_id=excerpt_id,
            selected_index=request.selected_index,
            is_correct=is_correct or was_already_solved,
            replays_count=max(
                request.replays_count, prior_attempt.replays_count if prior_attempt else 0
            ),
            saved_fsrs_unit_id=fsrs_unit_id,
            practice_completed=prior_attempt.practice_completed if prior_attempt else False,
            practice_sentence=prior_attempt.practice_sentence if prior_attempt else "",
            completed_at=now_utc,
        )
        await self._music_repo.upsert_attempt(attempt_record)

        return MusicAttemptResponse(
            excerpt_id=excerpt_id,
            is_correct=is_correct,
            selected_index=request.selected_index,
            correct_index=excerpt.detectiveChallenge.correctIndex,
            context_clue=excerpt.detectiveChallenge.contextClue,
            form_note=excerpt.detectiveChallenge.formNote,
            spoken_to_standard=list(excerpt.target.spokenToStandard),
            xp_awarded=xp_delta,
            fsrs_unit_id=fsrs_unit_id,
            fsrs_skipped_reason=fsrs_skipped_reason,
            practice_invited=practice_invited,
            gamification=updated_gam,
        )

    async def submit_practice(
        self,
        *,
        user_id: UUID,
        excerpt_id: UUID,
        request: MusicPracticeRequest,
        default_cefr_band: str,
        default_timezone: str = "America/Sao_Paulo",
    ) -> MusicPracticeResponse:
        """Optional gentle Listen-and-Sing shadowing or custom sentence consolidation step."""
        excerpt = await self._music_repo.get_excerpt(excerpt_id)
        if excerpt is None:
            raise ResourceNotFoundError(
                f"Music excerpt '{excerpt_id}' was not found.",
                details={"excerpt_id": str(excerpt_id)},
            )

        now_utc = _ensure_utc(self._clock.now_utc())
        cefr_band, timezone, is_tab, _energy = await self._resolve_user_context(
            user_id=user_id,
            default_cefr_band=default_cefr_band,
            default_timezone=default_timezone,
        )
        grace_days = get_settings().streak_grace_days  # v2 (p6): margin for every profile
        prior = await self._music_repo.get_attempt(user_id, excerpt_id)

        if request.mode == "shadowing":
            accepted = True
            feedback_pt = (
                "Excelente! Cantar/repetir no ritmo da música reforça a memória fonológica "
                f"de '{excerpt.target.phrase}'."
            )
            sentence_to_save = prior.practice_sentence if prior else ""
        else:
            cleaned_sentence = request.sentence.strip()
            if len(cleaned_sentence.split()) < 4:
                raw_gam = await self._rag_repo.get_gamification(user_id)
                return MusicPracticeResponse(
                    excerpt_id=excerpt_id,
                    accepted=False,
                    feedback_pt=(
                        f"Escreva uma frase curta de pelo menos 4 palavras usando "
                        f"'{excerpt.target.phrase}'."
                    ),
                    xp_awarded=0,
                    fsrs_unit_id=prior.saved_fsrs_unit_id if prior else None,
                    gamification=build_gamification_snapshot(
                        raw_gam,
                        now_utc=now_utc,
                        user_timezone=timezone,
                        streak_grace_days=grace_days,
                    ),
                )
            tab_ctx = TabPromptContext(enabled=True, cefr_band=cefr_band) if is_tab else None
            verification = await self._gemini.verify_feedback_attempt(
                original_span="",
                target_correction=excerpt.target.phrase,
                error_category="lexical_collocation",
                user_attempt=cleaned_sentence,
                stage="stage_1_prompt",
                contrastive_explanation=excerpt.detectiveChallenge.contextClue,
                cefr_band=cefr_band,
                tab_context=tab_ctx,
            )
            accepted = verification.target_structure_fixed and verification.meaning_coherent
            if not accepted:
                raw_gam = await self._rag_repo.get_gamification(user_id)
                return MusicPracticeResponse(
                    excerpt_id=excerpt_id,
                    accepted=False,
                    feedback_pt=(
                        verification.feedback_note.strip()
                        or (
                            f"Tente incluir '{excerpt.target.phrase}' em uma frase simples "
                            "do seu dia."
                        )
                    ),
                    xp_awarded=0,
                    fsrs_unit_id=prior.saved_fsrs_unit_id if prior else None,
                    gamification=build_gamification_snapshot(
                        raw_gam,
                        now_utc=now_utc,
                        user_timezone=timezone,
                        streak_grace_days=grace_days,
                    ),
                )
            sentence_to_save = cleaned_sentence
            feedback_pt = (
                f"Ótima frase própria! '{excerpt.target.phrase}' foi fortalecida no seu banco."
            )

        already_practiced = bool(prior and prior.practice_completed)
        xp_bonus = 0 if already_practiced else XP_MUSIC_PRACTICE_BONUS
        raw_gam = await self._rag_repo.get_gamification(user_id)
        current_gam = build_gamification_snapshot(
            raw_gam,
            now_utc=now_utc,
            user_timezone=timezone,
            streak_grace_days=grace_days,
        )
        if xp_bonus > 0:
            updated_gam = apply_consistency_xp(
                current_gam,
                xp_delta=xp_bonus,
                now_utc=now_utc,
                user_timezone=timezone,
                streak_grace_days=grace_days,
            )
            await self._rag_repo.upsert_gamification(user_id, updated_gam.model_dump(mode="python"))
        else:
            updated_gam = current_gam

        linked_unit_id = prior.saved_fsrs_unit_id if prior else None
        if linked_unit_id is None and request.mode == "written" and accepted:
            # v2: the learner's own sentence is what creates the Expression (ActiveChunk).
            _cefr, _tz, _tab, energy_mood = await self._resolve_user_context(
                user_id=user_id,
                default_cefr_band=default_cefr_band,
                default_timezone=default_timezone,
            )
            linked_unit_id, _skipped = await self._maybe_save_chunk_to_fsrs(
                user_id=user_id,
                excerpt=excerpt,
                is_tab=is_tab,
                energy_mood=energy_mood,
                user_timezone=timezone,
                now_utc=now_utc,
                own_sentence=sentence_to_save,
            )
            if prior is not None and linked_unit_id is not None:
                prior = prior.model_copy(update={"saved_fsrs_unit_id": linked_unit_id})
        elif linked_unit_id is not None and not already_practiced and request.mode == "written":
            unit = await self._rag_repo.get_learning_unit(user_id, linked_unit_id)
            if unit is not None:
                signals = PerformanceSignals(
                    task_measure_type=TaskMeasureType.FR,
                    modality="writing",
                    produced_correctly_first_try=True,
                    attempt_count=1,
                    recast_shown=False,
                    self_repaired_on_prompt=False,
                    hint_used=False,
                    used_in_novel_context=True,
                    response_latency_ms=1500,
                    hesitation_ratio=0.0,
                    edit_backtrack_count=0,
                    ignore_latency_penalties=is_tab,
                )
                fsrs_res = await self._fsrs_service.record_review(
                    user_id=user_id,
                    unit_id=linked_unit_id,
                    card_state=unit.fsrs,
                    signals=signals,
                    user_timezone=timezone,
                    rating_override=Rating.Good,
                    salience_level=unit.salience_level.value,
                    unit_state=unit.to_memory_unit_state(),
                )
                await self._rag_repo.update_learning_unit(
                    unit.model_copy(
                        update={
                            "fsrs": fsrs_res.card_state,
                            "spontaneous_fr_successes": unit.spontaneous_fr_successes + 1,
                            "user_anchor_sentence": sentence_to_save,
                            "updated_at": now_utc,
                        }
                    )
                )

        if prior is not None:
            await self._music_repo.upsert_attempt(
                prior.model_copy(
                    update={
                        "practice_completed": True,
                        "practice_sentence": sentence_to_save,
                    }
                )
            )

        return MusicPracticeResponse(
            excerpt_id=excerpt_id,
            accepted=accepted,
            feedback_pt=feedback_pt,
            xp_awarded=xp_bonus,
            fsrs_unit_id=linked_unit_id,
            gamification=updated_gam,
        )
