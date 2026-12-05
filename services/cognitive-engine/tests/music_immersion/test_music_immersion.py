"""Comprehensive offline unit & HTTP tests for Music Immersion (YouTube + .lrc + FSRS + TAB)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient

from core.config import Settings
from core.gemini_client import StubGeminiClient, TabPromptContext
from features.auth.dependencies import get_current_user, require_onboarded_user
from features.auth.schemas import UserDocument
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.schemas import UnitType
from features.music_immersion.lrc_parser import (
    normalize_and_clamp_excerpt,
    parse_lrc,
    shuffle_challenge_options,
)
from features.music_immersion.lrclib_client import StubLrclibClient
from features.music_immersion.repository import InMemoryMusicRepository
from features.music_immersion.schemas import (
    CuratedMusicExcerptDTO,
    DetectiveChallengeDTO,
    LrcLineDTO,
    MusicTargetDTO,
    SpokenToStandardDTO,
)
from features.music_immersion.youtube_client import (
    StubYouTubeClient,
    YouTubeVideoMetadata,
    extract_youtube_video_id,
    parse_iso8601_duration_seconds,
)
from main import create_app
from tests.conftest import DeterministicEmbeddingStub, FrozenClock


def test_lrc_parser_window_clamping_youtube_helpers_and_option_shuffle() -> None:
    """Pure LRC parser, ISO duration, URL extractor, 6-15s window clamp, and option shuffle."""
    raw_lrc = """
[ar:Bob Marley]
[ti:Three Little Birds]
[00:15.21] Don't worry about a thing
[00:20.95][01:04.72] 'Cause every little thing gonna be alright
[00:23.50] ♪
"""
    lines = parse_lrc(raw_lrc)
    assert len(lines) == 3
    assert [line.time for line in lines] == [15.21, 20.95, 64.72]

    assert extract_youtube_video_id("https://www.youtube.com/watch?v=LanCLS_hIo4") == "LanCLS_hIo4"
    assert extract_youtube_video_id("https://youtu.be/hwZNL7QVJjE?t=12") == "hwZNL7QVJjE"
    assert (
        extract_youtube_video_id("https://music.youtube.com/watch?v=wCQfkEkePx8") == "wCQfkEkePx8"
    )
    assert extract_youtube_video_id("LanCLS_hIo4") == "LanCLS_hIo4"
    assert extract_youtube_video_id("invalid") is None

    assert parse_iso8601_duration_seconds("PT3M17S") == 197
    assert parse_iso8601_duration_seconds("PT1H2M5S") == 3725

    short_excerpt = CuratedMusicExcerptDTO(
        startSeconds=14.0,
        endSeconds=16.0,
        lines=[LrcLineDTO(time=15.0, text="I wanna hold on tonight")],
        target=MusicTargetDTO(
            phrase="hold on",
            type="phrasal_verb",
            register="informal",
            spokenToStandard=[SpokenToStandardDTO(spoken="wanna", standard="want to")],
        ),
        detectiveChallenge=DetectiveChallengeDTO(
            question="O que significa 'hold on' aqui?",
            options=["Resistir / continuar firme", "Segurar uma mala", "Desligar o telefone"],
            correctIndex=0,
            contextClue="Ligado à esperança na letra.",
            formNote="'Hold on' funciona como phrasal verb para resistir ou esperar.",
        ),
    )
    clamped = normalize_and_clamp_excerpt(short_excerpt, duration_seconds=200)
    assert clamped.startSeconds == 13.0
    assert clamped.endSeconds == 19.0
    assert 6.0 <= (clamped.endSeconds - clamped.startSeconds) <= 15.0

    # Verify deterministic shuffle preserves answer alignment regardless of new index
    shuffled_indices = {
        shuffle_challenge_options(clamped.detectiveChallenge, seed_key=f"seed-{i}").correctIndex
        for i in range(12)
    }
    assert len(shuffled_indices) >= 2
    for i in range(6):
        shuffled = shuffle_challenge_options(clamped.detectiveChallenge, seed_key=f"k-{i}")
        assert shuffled.options[shuffled.correctIndex] == "Resistir / continuar firme"


async def test_stub_gemini_curates_valid_music_excerpt() -> None:
    """StubGeminiClient outputs strict MusicCurationOutput JSON compatible with schema."""
    stub = StubGeminiClient()
    lines = [
        LrcLineDTO(time=15.21, text="Don't worry about a thing"),
        LrcLineDTO(time=20.95, text="'Cause every little thing gonna be alright"),
    ]
    result = await stub.curate_music_excerpts(
        title="Three Little Birds",
        artist="Bob Marley",
        cefr_band="A1",
        timed_lines=lines,
        tab_context=TabPromptContext(enabled=True, cefr_band="A1"),
    )
    assert len(result.selectedExcerpts) == 1
    ex = result.selectedExcerpts[0]
    assert 6.0 <= (ex.endSeconds - ex.startSeconds) <= 15.0
    assert ex.target.phrase == "worry about"
    spoken_tokens = {p.spoken for p in ex.target.spokenToStandard}
    assert "gonna" in spoken_tokens
    assert len(ex.detectiveChallenge.options) == 3


async def test_music_immersion_http_search_curate_attempt_practice_and_tab_fsrs_caps() -> None:
    """End-to-end HTTP test for catalog, search, embed check, attempt reveal, FSRS & TAB."""
    now_utc = datetime(2026, 12, 3, 14, 0, 0, tzinfo=UTC)
    clock = FrozenClock(now_utc)
    rag_repo = InMemoryMemoryRAGRepository()
    music_repo = InMemoryMusicRepository()
    user_id = UUID("00000000-0000-4000-8000-000000000011")

    user_doc = UserDocument(
        user_id=user_id,
        username="nicolas",
        username_normalized="nicolas",
        display_name="Nicolas",
        password_hash="x",
        onboarding_completed=True,
        cefr_band="A1",
        cognitive_profile="tab_support",
        timezone="America/Sao_Paulo",
        created_at=now_utc,
        updated_at=now_utc,
    )
    await rag_repo.upsert_user_profile(
        user_id,
        {
            "user_id": str(user_id),
            "cefr_band": "A1",
            "cognitive_profile": "tab_support",
            "preferred_energy_mood": "stable",
            "timezone": "America/Sao_Paulo",
        },
    )

    yt_stub = StubYouTubeClient(
        configured=True,
        videos={
            "embedOK1234": YouTubeVideoMetadata(
                video_id="embedOK1234",
                title="Avicii - Wake Me Up (Lyrics)",
                channel_title="Music Channel",
                thumbnail_url="https://i.ytimg.com/vi/embedOK1234/hqdefault.jpg",
                duration_seconds=246,
                embeddable=True,
            ),
            "noEmbed1234": YouTubeVideoMetadata(
                video_id="noEmbed1234",
                title="Blocked Music Video",
                channel_title="Locked Label",
                thumbnail_url="https://i.ytimg.com/vi/noEmbed1234/hqdefault.jpg",
                duration_seconds=210,
                embeddable=False,
            ),
        },
    )
    lrc_stub = StubLrclibClient(
        lyrics_by_track={
            "wake me up": (
                "[00:24.38] They tell me I'm too young to understand\n"
                "[00:38.66] So wake me up when it's all over\n"
                "[00:43.06] When I'm wiser and I'm older"
            )
        }
    )

    test_app = create_app(
        settings=Settings(gemini_api_key="", youtube_api_key="test-yt"),
        rag_repo=rag_repo,
        music_repo=music_repo,
        clock=clock,
        embeddings=DeterministicEmbeddingStub(),
        gemini_client=StubGeminiClient(),
        youtube_client=yt_stub,
        lrclib_client=lrc_stub,
        fsrs_adapter=PyFSRSSchedulerAdapter(),
    )
    test_app.dependency_overrides[get_current_user] = lambda: user_doc
    test_app.dependency_overrides[require_onboarded_user] = lambda: user_doc

    async with AsyncClient(
        transport=ASGITransport(app=test_app),
        base_url="http://testserver",
    ) as client:
        # 1. GET /catalog returns seeded catalog sorted closest to A1 + hides correctIndex spoilers
        cat_resp = await client.get("/api/v1/music/catalog")
        assert cat_resp.status_code == 200
        catalog = cat_resp.json()
        assert catalog["youtube_api_configured"] is True
        assert catalog["tab_mode_active"] is True
        assert catalog["tab_recommended_excerpt_cap"] == 2
        assert len(catalog["tracks"]) >= 4
        assert catalog["tracks"][0]["cefr_band"] == "A1"
        first_excerpt = catalog["tracks"][0]["excerpts"][0]
        assert first_excerpt["completed"] is False
        assert first_excerpt["challenge"]["correctIndex"] is None

        # 2. POST /search returns only embeddable YouTube tracks & marks LRCLIB ready
        search_resp = await client.post("/api/v1/music/search", json={"query": "Avicii"})
        assert search_resp.status_code == 200
        candidates = search_resp.json()["candidates"]
        assert len(candidates) == 1
        assert candidates[0]["video_id"] == "embedOK1234"
        assert candidates[0]["lrclib_synced_available"] is True

        # 3. POST /curate rejects non-embeddable videos cleanly with HTTP 422
        blocked_resp = await client.post(
            "/api/v1/music/curate",
            json={"video_id_or_url": "https://www.youtube.com/watch?v=noEmbed1234"},
        )
        assert blocked_resp.status_code == 422
        assert blocked_resp.json()["error"]["code"] == "YOUTUBE_NOT_EMBEDDABLE"

        # 4. POST /curate succeeds via LRCLIB automatic synced lyrics
        curated_resp = await client.post(
            "/api/v1/music/curate",
            json={"video_id_or_url": "https://youtu.be/embedOK1234"},
        )
        assert curated_resp.status_code == 201
        curated = curated_resp.json()
        assert curated["lrc_source"] == "lrclib"
        assert curated["newly_generated_count"] == 1
        curated_ex = curated["track"]["excerpts"][0]
        window = round(curated_ex["endSeconds"] - curated_ex["startSeconds"], 2)
        assert 6.0 <= window <= 15.0

        # 5. v2 (p20, p27): solving the multiple-choice step does NOT create an ActiveChunk;
        # recognizing the phrase is a step toward speech, not a learning unit.
        excerpt_uuid = UUID(first_excerpt["excerpt_id"])
        stored_excerpt = await music_repo.get_excerpt(excerpt_uuid)
        assert stored_excerpt is not None
        correct_idx = stored_excerpt.detectiveChallenge.correctIndex

        attempt_resp = await client.post(
            f"/api/v1/music/excerpts/{excerpt_uuid}/attempt",
            json={"selected_index": correct_idx, "replays_count": 3, "save_to_fsrs": True},
        )
        assert attempt_resp.status_code == 200
        att_data = attempt_resp.json()
        assert att_data["is_correct"] is True
        assert att_data["xp_awarded"] == 15
        assert att_data["fsrs_unit_id"] is None
        assert att_data["fsrs_skipped_reason"]
        assert att_data["context_clue"]
        assert att_data["form_note"]
        assert len(att_data["spoken_to_standard"]) >= 1
        assert await rag_repo.list_learning_units(user_id) == []

        # 6. The learner's own written sentence creates the atomic ActiveChunk (anchor = it)
        own_sentence = f"I always {stored_excerpt.target.phrase} small problems calmly."
        practice_resp = await client.post(
            f"/api/v1/music/excerpts/{excerpt_uuid}/practice",
            json={"mode": "written", "sentence": own_sentence},
        )
        assert practice_resp.status_code == 200
        prac_data = practice_resp.json()
        assert prac_data["accepted"] is True
        assert prac_data["xp_awarded"] == 10
        assert prac_data["fsrs_unit_id"] is not None

        saved_units = await rag_repo.list_learning_units(user_id)
        assert len(saved_units) == 1
        assert saved_units[0].unit_type == UnitType.ACTIVE_CHUNK
        assert saved_units[0].origin_mode == "music_immersion"
        assert saved_units[0].user_anchor_sentence == own_sentence
        assert len(saved_units[0].embedding_text.split()) <= 150

        # 7. Accelerated mood TAB pacing guard blocks new FSRS card injection gracefully
        await rag_repo.upsert_user_profile(
            user_id,
            {
                "user_id": str(user_id),
                "cefr_band": "A1",
                "cognitive_profile": "tab_support",
                "preferred_energy_mood": "accelerated",
                "timezone": "America/Sao_Paulo",
            },
        )
        curated_ex_uuid = UUID(curated_ex["excerpt_id"])
        curated_stored = await music_repo.get_excerpt(curated_ex_uuid)
        assert curated_stored is not None
        acc_attempt = await client.post(
            f"/api/v1/music/excerpts/{curated_ex_uuid}/attempt",
            json={
                "selected_index": curated_stored.detectiveChallenge.correctIndex,
                "save_to_fsrs": True,
            },
        )
        assert acc_attempt.status_code == 200
        assert acc_attempt.json()["fsrs_unit_id"] is None
        assert acc_attempt.json()["fsrs_skipped_reason"] is not None

        # 8. Strict user isolation: second user sees fresh uncompleted catalog
        other_user = UserDocument(
            user_id=uuid4(),
            username="flavia",
            username_normalized="flavia",
            display_name="Flávia",
            password_hash="x",
            onboarding_completed=True,
            cefr_band="B1",
            created_at=now_utc,
            updated_at=now_utc,
        )
        test_app.dependency_overrides[get_current_user] = lambda: other_user
        test_app.dependency_overrides[require_onboarded_user] = lambda: other_user
        cat_other = await client.get("/api/v1/music/catalog")
        assert cat_other.status_code == 200
        for tr in cat_other.json()["tracks"]:
            for ex in tr["excerpts"]:
                assert ex["completed"] is False
