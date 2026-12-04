"""Idempotent initial music catalog using verified LRCLIB timestamps and YouTube video IDs."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from features.music_immersion.lrc_parser import shuffle_challenge_options
from features.music_immersion.repository import MusicRepositoryPort
from features.music_immersion.schemas import (
    DetectiveChallengeDTO,
    LrcLineDTO,
    MusicExcerptRecord,
    MusicTargetDTO,
    MusicTrackRecord,
    SpokenToStandardDTO,
)

_SEED_TS = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)

_SEED_TRACKS: tuple[MusicTrackRecord, ...] = (
    MusicTrackRecord(
        track_id=UUID("30000000-0000-4000-8000-000000000101"),
        video_id="LanCLS_hIo4",
        title="Three Little Birds (With Lyrics)",
        artist="Bob Marley & The Wailers",
        channel_title="YouTube Curated Audio",
        thumbnail_url="https://i.ytimg.com/vi/LanCLS_hIo4/hqdefault.jpg",
        duration_seconds=320,
        embeddable=True,
        cefr_band="A1",
        audio_offset_sec=0.0,
        source="seed_catalog",
        created_at=_SEED_TS,
    ),
    MusicTrackRecord(
        track_id=UUID("30000000-0000-4000-8000-000000000102"),
        video_id="hwZNL7QVJjE",
        title="Stand By Me (Audio)",
        artist="Ben E. King",
        channel_title="Rhino / Official Audio",
        thumbnail_url="https://i.ytimg.com/vi/hwZNL7QVJjE/hqdefault.jpg",
        duration_seconds=303,
        embeddable=True,
        cefr_band="A2",
        audio_offset_sec=0.0,
        source="seed_catalog",
        created_at=_SEED_TS,
    ),
    MusicTrackRecord(
        track_id=UUID("30000000-0000-4000-8000-000000000103"),
        video_id="wCQfkEkePx8",
        title="Lemon Tree",
        artist="Fools Garden",
        channel_title="Fools Garden Official",
        thumbnail_url="https://i.ytimg.com/vi/wCQfkEkePx8/hqdefault.jpg",
        duration_seconds=186,
        embeddable=True,
        cefr_band="B1",
        audio_offset_sec=0.0,
        source="seed_catalog",
        created_at=_SEED_TS,
    ),
    MusicTrackRecord(
        track_id=UUID("30000000-0000-4000-8000-000000000104"),
        video_id="k4V3Mo61fJM",
        title="Fix You",
        artist="Coldplay",
        channel_title="Coldplay Official",
        thumbnail_url="https://i.ytimg.com/vi/k4V3Mo61fJM/hqdefault.jpg",
        duration_seconds=296,
        embeddable=True,
        cefr_band="B2",
        audio_offset_sec=0.0,
        source="seed_catalog",
        created_at=_SEED_TS,
    ),
)

_RAW_SEED_EXCERPTS: tuple[MusicExcerptRecord, ...] = (
    MusicExcerptRecord(
        excerpt_id=UUID("40000000-0000-4000-8000-000000000101"),
        track_id=UUID("30000000-0000-4000-8000-000000000101"),
        video_id="LanCLS_hIo4",
        cefr_band="A1",
        startSeconds=13.21,
        endSeconds=23.5,
        lines=[
            LrcLineDTO(time=15.21, text="Don't worry about a thing"),
            LrcLineDTO(time=20.95, text="'Cause every little thing gonna be alright"),
        ],
        target=MusicTargetDTO(
            phrase="worry about",
            type="phrasal_verb",
            register="informal",
            spokenToStandard=[
                SpokenToStandardDTO(spoken="'Cause", standard="because"),
                SpokenToStandardDTO(spoken="gonna be alright", standard="is going to be all right"),
            ],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question=("No trecho 'Don't worry about a thing', qual conselho o cantor está dando?"),
            options=[
                "Não se preocupar com nada, porque tudo vai ficar bem.",
                "Correr para organizar todas as coisas rápido.",
                "Evitar falar com outras pessoas de manhã.",
            ],
            correctIndex=0,
            contextClue=(
                "Logo em seguida ele garante que 'every little thing gonna be alright' "
                "(tudo vai ficar bem), reforçando calma e alívio."
            ),
            formNote=(
                "'Worry about + algo' significa preocupar-se com algo. Na fala cantada, "
                "'gonna' resume 'going to' (futuro próximo) e ''cause' resume 'because'."
            ),
        ),
        created_at=_SEED_TS,
    ),
    MusicExcerptRecord(
        excerpt_id=UUID("40000000-0000-4000-8000-000000000102"),
        track_id=UUID("30000000-0000-4000-8000-000000000101"),
        video_id="LanCLS_hIo4",
        cefr_band="A1",
        startSeconds=34.62,
        endSeconds=46.0,
        lines=[
            LrcLineDTO(time=36.62, text="Rise up this morning, smile with the rising sun"),
            LrcLineDTO(time=43.77, text="Three little birds pitch by my doorstep"),
        ],
        target=MusicTargetDTO(
            phrase="rise up",
            type="phrasal_verb",
            register="neutral",
            spokenToStandard=[
                SpokenToStandardDTO(spoken="mornin'", standard="morning"),
                SpokenToStandardDTO(spoken="singin'", standard="singing"),
            ],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question="O que significa 'rise up' quando combinado com 'this morning'?",
            options=[
                "Levantar-se da cama / erguer-se ao começar o dia.",
                "Subir em uma árvore alta para ver os pássaros.",
                "Aumentar o volume do rádio antes de sair.",
            ],
            correctIndex=0,
            contextClue=(
                "A ação acontece junto com 'this morning' e 'the rising sun' (sol nascendo), "
                "indicando acordar e começar a manhã."
            ),
            formNote=(
                "'Rise up' é um phrasal verb para levantar-se ou erguer-se. Em músicas, finais "
                "em '-ing' costumam perder o 'g' final ('mornin'', 'singin'')."
            ),
        ),
        created_at=_SEED_TS,
    ),
    MusicExcerptRecord(
        excerpt_id=UUID("40000000-0000-4000-8000-000000000201"),
        track_id=UUID("30000000-0000-4000-8000-000000000102"),
        video_id="hwZNL7QVJjE",
        cefr_band="A2",
        startSeconds=30.77,
        endSeconds=45.77,
        lines=[
            LrcLineDTO(time=32.77, text="No, I won't be afraid"),
            LrcLineDTO(time=40.46, text="Just as long as you stand"),
            LrcLineDTO(time=44.65, text="Stand by me"),
        ],
        target=MusicTargetDTO(
            phrase="stand by me",
            type="phrasal_verb",
            register="neutral",
            spokenToStandard=[
                SpokenToStandardDTO(spoken="won't be", standard="will not be"),
            ],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question=(
                "Quando o cantor diz 'I won't be afraid, just as long as you stand by me', "
                "o que ele pede com 'stand by me'?"
            ),
            options=[
                "Ficar ao meu lado e me apoiar nos momentos difíceis.",
                "Ficar em pé parado na fila atrás de mim.",
                "Ir embora cedo antes que fique escuro.",
            ],
            correctIndex=0,
            contextClue=(
                "Ele afirma que não terá medo ('won't be afraid') na condição de você "
                "permanecer dando apoio ('just as long as you stand by me')."
            ),
            formNote=(
                "'Stand' sozinho é ficar de pé, mas 'stand by + pessoa' ganha sentido "
                "de apoiar e ficar ao lado. 'Won't' contrai 'will not' para falar do futuro."
            ),
        ),
        created_at=_SEED_TS,
    ),
    MusicExcerptRecord(
        excerpt_id=UUID("40000000-0000-4000-8000-000000000301"),
        track_id=UUID("30000000-0000-4000-8000-000000000103"),
        video_id="wCQfkEkePx8",
        cefr_band="B1",
        startSeconds=18.43,
        endSeconds=29.0,
        lines=[
            LrcLineDTO(time=20.43, text="I'm wasting my time, I got nothing to do"),
            LrcLineDTO(time=23.78, text="I'm hanging around, I'm waiting for you"),
            LrcLineDTO(time=26.73, text="But nothing ever happens, and I wonder"),
        ],
        target=MusicTargetDTO(
            phrase="hang around",
            type="phrasal_verb",
            register="informal",
            spokenToStandard=[
                SpokenToStandardDTO(spoken="I got nothing", standard="I have nothing"),
            ],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question="Qual o sentido de 'hanging around' neste domingo entediante da letra?",
            options=[
                "Ficar à toa por perto, esperando o tempo passar sem fazer nada.",
                "Pendurar quadros novos na parede da sala.",
                "Sair correndo para um compromisso urgente.",
            ],
            correctIndex=0,
            contextClue=(
                "Os versos vizinhos dizem 'wasting my time' (desperdiçando tempo), "
                "'nothing to do' e 'waiting for you'."
            ),
            formNote=(
                "'Hang around' é um phrasal verb muito comum no dia a dia para 'ficar de "
                "bobeira/por perto'. Na fala informal americana, 'I got' substitui 'I have'."
            ),
        ),
        created_at=_SEED_TS,
    ),
    MusicExcerptRecord(
        excerpt_id=UUID("40000000-0000-4000-8000-000000000401"),
        track_id=UUID("30000000-0000-4000-8000-000000000104"),
        video_id="k4V3Mo61fJM",
        cefr_band="B2",
        startSeconds=23.55,
        endSeconds=34.5,
        lines=[
            LrcLineDTO(time=25.55, text="When you feel so tired, but you can't sleep"),
            LrcLineDTO(time=31.81, text="Stuck in reverse"),
        ],
        target=MusicTargetDTO(
            phrase="stuck in reverse",
            type="idiom",
            register="poetic",
            spokenToStandard=[
                SpokenToStandardDTO(spoken="can't sleep", standard="cannot sleep"),
            ],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question=(
                "Qual sensação a expressão idiomática 'stuck in reverse' transmite após "
                "'tired, but you can't sleep'?"
            ),
            options=[
                "Sensação de estar travado andando para trás, sem conseguir avançar.",
                "Estar dirigindo um carro novo na estrada à noite.",
                "Dormir profundamente depois de terminar um projeto.",
            ],
            correctIndex=0,
            contextClue=(
                "A imagem junta exaustão ('feel so tired') com incapacidade de descansar "
                "('can't sleep'), sugerindo bloqueio e retrocesso."
            ),
            formNote=(
                "'Stuck' vem de 'stick' (preso/emperrado) e 'in reverse' vem de marcha à ré: "
                "juntos formam uma colocação metafórica para estagnação emocional."
            ),
        ),
        created_at=_SEED_TS,
    ),
)


async def ensure_seed_music_catalog(music_repo: MusicRepositoryPort) -> None:
    """Idempotently populate the initial curated music tracks and shuffled challenges."""
    for track in _SEED_TRACKS:
        existing = await music_repo.get_track_by_video_id(track.video_id)
        if existing is None:
            await music_repo.upsert_track(track)
            target_track_id = track.track_id
        else:
            target_track_id = existing.track_id

        matching_excerpts = [ex for ex in _RAW_SEED_EXCERPTS if ex.track_id == track.track_id]
        for excerpt in matching_excerpts:
            existing_ex = await music_repo.get_excerpt(excerpt.excerpt_id)
            if existing_ex is None:
                shuffled = shuffle_challenge_options(
                    excerpt.detectiveChallenge,
                    seed_key=str(excerpt.excerpt_id),
                )
                await music_repo.upsert_excerpt(
                    excerpt.model_copy(
                        update={
                            "track_id": target_track_id,
                            "detectiveChallenge": shuffled,
                        }
                    )
                )
