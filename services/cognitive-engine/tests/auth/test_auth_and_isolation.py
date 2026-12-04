"""Offline tests for Argon2id auth, JWT, onboarding gating, reset/seed, and user isolation."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from httpx import ASGITransport, AsyncClient

from core.config import Settings
from core.dependencies import (
    get_clock,
    get_embeddings,
    get_fsrs_adapter,
    get_gemini_client,
    get_rag_repo,
    get_settings,
)
from core.embeddings import DeterministicHashEmbeddingProvider
from core.exceptions import AuthenticationError, CognitiveEngineError
from core.gemini_client import StubGeminiClient
from core.mongo import reset_and_seed_users, seed_initial_users
from features.auth.router import router as auth_router
from features.auth.schemas import normalize_username
from features.auth.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from features.cefr_assessment.router import router as cefr_router
from features.feedback_loop.router import router as feedback_router
from features.feedback_loop.schemas import ErrorCategory, FeedbackState
from features.fsrs_scheduler.scheduler_port import PyFSRSSchedulerAdapter
from features.fsrs_scheduler.schemas import (
    FSRSCardState,
    MemoryStage,
    ReviewLogRecord,
    TaskMeasureType,
)
from features.memory_rag.repository import InMemoryMemoryRAGRepository
from features.memory_rag.router import router as noticing_router
from features.memory_rag.schemas import (
    AffectiveFrictionEvent,
    EpisodicSummaryDocument,
    LearningUnitDocument,
    NoticingSpanRecord,
    SalienceLevel,
    UnitType,
)
from features.session_orch.router import router as session_router
from features.telemetry.router import router as telemetry_router
from tests.conftest import DEFAULT_TEST_USER_ID, FrozenClock, make_unit_basis_vector


def _build_unmocked_auth_app(
    *,
    repo: InMemoryMemoryRAGRepository,
    clock: FrozenClock,
    settings: Settings,
) -> FastAPI:
    """Create a FastAPI test app with ALL routers and NO auth dependency overrides."""
    test_app = FastAPI()

    @test_app.exception_handler(CognitiveEngineError)
    async def _handle_domain_error(
        _request: Request,
        exc: CognitiveEngineError,
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": exc.code,
                    "message": exc.message,
                    "details": exc.details,
                }
            },
        )

    test_app.include_router(auth_router)
    test_app.include_router(cefr_router)
    test_app.include_router(session_router)
    test_app.include_router(feedback_router)
    test_app.include_router(noticing_router)
    test_app.include_router(telemetry_router)

    embedder = DeterministicHashEmbeddingProvider()
    gemini = StubGeminiClient()
    fsrs = PyFSRSSchedulerAdapter(desired_retention=0.90)

    test_app.dependency_overrides[get_rag_repo] = lambda: repo
    test_app.dependency_overrides[get_clock] = lambda: clock
    test_app.dependency_overrides[get_embeddings] = lambda: embedder
    test_app.dependency_overrides[get_gemini_client] = lambda: gemini
    test_app.dependency_overrides[get_fsrs_adapter] = lambda: fsrs
    test_app.dependency_overrides[get_settings] = lambda: settings
    return test_app


@pytest.fixture
def auth_settings() -> Settings:
    """Return offline Settings with deterministic JWT secret and short TTL for tests."""
    return Settings(
        mongodb_uri="mongodb://offline-test:27017",
        mongodb_db_name="english_cognitive_test",
        gemini_api_key="",
        jwt_secret_key="unit-test-jwt-secret-key-32bytes!",
        jwt_algorithm="HS256",
        jwt_access_token_ttl_seconds=3600,
    )


@pytest.fixture
async def auth_client(
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    auth_settings: Settings,
) -> AsyncIterator[AsyncClient]:
    """Return an httpx.AsyncClient with real JWT/onboarding checks active (no auth override)."""
    test_app = _build_unmocked_auth_app(
        repo=rag_repo,
        clock=frozen_clock,
        settings=auth_settings,
    )
    transport = ASGITransport(app=test_app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def test_password_hashing_uses_argon2id_and_verifies() -> None:
    """Argon2id hashes plaintext passwords and rejects wrong/corrupted values."""
    hashed = hash_password("test-nicolas-pass")
    assert hashed.startswith("$argon2id$")
    assert hashed != "test-nicolas-pass"
    assert verify_password("test-nicolas-pass", hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("test-nicolas-pass", "not-an-argon2-hash") is False
    assert verify_password("", hashed) is False


def test_normalize_username_accent_and_case_folding() -> None:
    """Username normalization strips accents (NFKD), trims spaces, and casefolds."""
    assert normalize_username("Flávia") == "flavia"
    assert normalize_username("flávia") == "flavia"
    assert normalize_username("FLÁVIA") == "flavia"
    assert normalize_username("FLAVIA") == "flavia"
    assert normalize_username("  flavia ") == "flavia"
    assert normalize_username("Nicolas") == "nicolas"
    assert normalize_username("NICOLAS") == "nicolas"


def test_jwt_issue_and_deterministic_clock_expiration(auth_settings: Settings) -> None:
    """JWT decode enforces signature and validates exp deterministically against clock."""
    clock = FrozenClock(datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC))
    user_id = uuid4()
    token = create_access_token(
        user_id=user_id,
        username="nicolas",
        settings=auth_settings,
        now_utc=clock.now_utc(),
    )

    assert decode_access_token(token, auth_settings, clock.now_utc()) == user_id

    clock.advance(timedelta(seconds=3599))
    assert decode_access_token(token, auth_settings, clock.now_utc()) == user_id

    clock.advance(timedelta(seconds=1))
    with pytest.raises(AuthenticationError):
        decode_access_token(token, auth_settings, clock.now_utc())

    wrong_secret_settings = auth_settings.model_copy(update={"jwt_secret_key": "other-secret"})
    with pytest.raises(AuthenticationError):
        decode_access_token(
            token, wrong_secret_settings, datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
        )


async def test_seed_initial_users_idempotency_and_zero_state(
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """seed_initial_users requires configured passwords and creates clean accounts once."""
    monkeypatch.delenv("SEED_NICOLAS_PASSWORD", raising=False)
    monkeypatch.delenv("SEED_FLAVIA_PASSWORD", raising=False)

    unconfigured = await seed_initial_users(rag_repo, clock=frozen_clock)
    assert unconfigured == {"seeded_users": 0, "skipped_users": 2}
    assert await rag_repo.get_user_by_username_normalized("nicolas") is None
    assert await rag_repo.get_user_by_username_normalized("flavia") is None

    monkeypatch.setenv("SEED_NICOLAS_PASSWORD", "test-nicolas-pass")
    monkeypatch.setenv("SEED_FLAVIA_PASSWORD", "test-flavia-pass")

    first = await seed_initial_users(rag_repo, clock=frozen_clock)
    assert first == {"seeded_users": 2, "skipped_users": 0}

    nicolas = await rag_repo.get_user_by_username_normalized("nicolas")
    flavia = await rag_repo.get_user_by_username_normalized("flavia")
    assert nicolas is not None
    assert flavia is not None

    assert nicolas["username"] == "nicolas"
    assert nicolas["display_name"] == "Nicolas"
    assert nicolas["onboarding_completed"] is False
    assert nicolas["cefr_band"] is None
    assert nicolas["cefr_profile"] is None
    assert str(nicolas["password_hash"]).startswith("$argon2id$")
    assert verify_password("test-nicolas-pass", str(nicolas["password_hash"])) is True

    assert flavia["username"] == "flávia"
    assert flavia["display_name"] == "Flávia"
    assert flavia["onboarding_completed"] is False
    assert flavia["cefr_band"] is None
    assert flavia["cefr_profile"] is None
    assert str(flavia["password_hash"]).startswith("$argon2id$")
    assert verify_password("test-flavia-pass", str(flavia["password_hash"])) is True

    for uid_raw in (nicolas["user_id"], flavia["user_id"]):
        uid = UUID(str(uid_raw))
        gam = await rag_repo.get_gamification(uid)
        assert gam is not None
        assert gam["total_xp"] == 0
        assert gam["current_streak_days"] == 0
        assert await rag_repo.list_learning_units(uid) == []

    second = await seed_initial_users(rag_repo, clock=frozen_clock)
    assert second == {"seeded_users": 0, "skipped_users": 2}
    nicolas_again = await rag_repo.get_user_by_username_normalized("nicolas")
    assert nicolas_again is not None
    assert nicolas_again["user_id"] == nicolas["user_id"]


async def test_login_case_accent_insensitive_me_logout_and_401_guardrails(
    auth_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify login variants, /me without password_hash, /logout, /health, and 401 behavior."""
    monkeypatch.setenv("SEED_NICOLAS_PASSWORD", "test-nicolas-pass")
    monkeypatch.setenv("SEED_FLAVIA_PASSWORD", "test-flavia-pass")
    await seed_initial_users(rag_repo, clock=frozen_clock)

    # /health remains public without authentication
    health_resp = await auth_client.get("/api/v1/health")
    assert health_resp.status_code == 200

    # Missing Bearer token must return 401 (never 403)
    unauth_me = await auth_client.get("/api/v1/auth/me")
    assert unauth_me.status_code == 401
    assert unauth_me.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"

    unauth_dash = await auth_client.get("/api/v1/dashboard/home")
    assert unauth_dash.status_code == 401

    # Wrong password -> 401
    bad_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "Nicolas", "password": "wrong-password"},
    )
    assert bad_login.status_code == 401
    assert bad_login.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"

    # Unknown user -> 401
    unknown_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "stranger", "password": "test-nicolas-pass"},
    )
    assert unknown_login.status_code == 401

    # Case & accent insensitive login for Nicolas and Flávia
    for username_variant, password in (
        ("Nicolas", "test-nicolas-pass"),
        ("NICOLAS", "test-nicolas-pass"),
        ("FLÁVIA", "test-flavia-pass"),
        ("flavia", "test-flavia-pass"),
        ("Flávia", "test-flavia-pass"),
    ):
        resp = await auth_client.post(
            "/api/v1/auth/login",
            json={"username": username_variant, "password": password},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["token_type"] == "bearer"
        assert isinstance(body["access_token"], str) and len(body["access_token"]) > 20
        assert "password_hash" not in body["user"]
        assert body["user"]["onboarding_completed"] is False

    # Use Flávia's token on GET /me
    flavia_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "FLÁVIA", "password": "test-flavia-pass"},
    )
    token = flavia_login.json()["access_token"]
    me_resp = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    me_body = me_resp.json()
    assert me_body["username"] == "flávia"
    assert me_body["display_name"] == "Flávia"
    assert "password_hash" not in me_body

    # Bad bearer token -> 401
    bad_token_resp = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer invalid.jwt.token"},
    )
    assert bad_token_resp.status_code == 401

    # Logout acknowledges cleanly
    logout_resp = await auth_client.post("/api/v1/auth/logout")
    assert logout_resp.status_code == 200
    assert logout_resp.json() == {"logged_out": True}

    # Advancing frozen clock past TTL invalidates the token with 401
    frozen_clock.advance(timedelta(seconds=3601))
    expired_resp = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert expired_resp.status_code == 401


async def test_onboarding_gate_403_before_cefr_and_unlocked_after_cefr(
    auth_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Before CEFR placement, protected routes return 403 ONBOARDING_REQUIRED; CEFR unlocks them."""
    monkeypatch.setenv("SEED_NICOLAS_PASSWORD", "test-nicolas-pass")
    monkeypatch.setenv("SEED_FLAVIA_PASSWORD", "test-flavia-pass")
    await seed_initial_users(rag_repo, clock=frozen_clock)
    login_resp = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "Nicolas", "password": "test-nicolas-pass"},
    )
    assert login_resp.status_code == 200
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}"}

    dummy_id = str(uuid4())
    for method, path, payload in (
        ("GET", "/api/v1/dashboard/home", None),
        (
            "POST",
            "/api/v1/sessions",
            {
                "duration_minutes": 15,
                "session_mode": "daily_learning",
                "session_track": "curated_topics",
                "modality": "writing",
            },
        ),
        ("GET", "/api/v1/telemetry/overview", None),
        ("POST", f"/api/v1/feedback/{dummy_id}/prompt", None),
        ("POST", f"/api/v1/noticing/session/{dummy_id}/activate", None),
    ):
        resp = await auth_client.request(method, path, headers=headers, json=payload)
        assert resp.status_code == 403, f"Expected 403 for {method} {path}, got {resp.status_code}"
        assert resp.json()["error"]["code"] == "ONBOARDING_REQUIRED"

    # Complete CEFR onboarding
    cefr_resp = await auth_client.post(
        "/api/v1/onboarding/cefr",
        headers=headers,
        json={
            "input_modality": "text",
            "task_prompt": "Describe a technical decision you made recently.",
            "user_response": (
                "Yesterday I go to the architecture review because I am responsible of "
                "the migration checklist and we had to make a meeting before deploying."
            ),
        },
    )
    assert cefr_resp.status_code == 200
    assert cefr_resp.json()["onboarding_completed"] is True

    # /auth/me now reflects completed onboarding and persisted CEFR profile snapshot
    me_after = await auth_client.get("/api/v1/auth/me", headers=headers)
    assert me_after.status_code == 200
    me_data = me_after.json()
    assert me_data["onboarding_completed"] is True
    assert me_data["cefr_band"] is not None
    assert me_data["cefr_profile"] is not None

    # Protected practice routes are now unlocked
    dash_after = await auth_client.get("/api/v1/dashboard/home", headers=headers)
    assert dash_after.status_code == 200

    telemetry_after = await auth_client.get("/api/v1/telemetry/overview", headers=headers)
    assert telemetry_after.status_code == 200

    session_after = await auth_client.post(
        "/api/v1/sessions",
        headers=headers,
        json={
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
        },
    )
    assert session_after.status_code == 201


async def test_reset_and_seed_users_wipes_legacy_and_previous_history(
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """reset_and_seed_users wipes legacy default user and prior nicolas data across 10 stores."""
    monkeypatch.setenv("SEED_NICOLAS_PASSWORD", "test-nicolas-pass")
    monkeypatch.setenv("SEED_FLAVIA_PASSWORD", "test-flavia-pass")
    now_utc = frozen_clock.now_utc()

    # Seed legacy default user (00000000-0000-4000-8000-000000000001) with data
    await rag_repo.upsert_user_profile(
        DEFAULT_TEST_USER_ID,
        {"user_id": str(DEFAULT_TEST_USER_ID), "cefr_band": "B2", "timezone": "America/Sao_Paulo"},
    )
    await rag_repo.upsert_gamification(
        DEFAULT_TEST_USER_ID,
        {"user_id": str(DEFAULT_TEST_USER_ID), "total_xp": 320, "current_streak_days": 4},
    )

    # Seed initial users and populate nicolas across all collections
    await seed_initial_users(rag_repo, clock=frozen_clock)
    nicolas = await rag_repo.get_user_by_username_normalized("nicolas")
    assert nicolas is not None
    nicolas_id = UUID(str(nicolas["user_id"]))

    unit_id = uuid4()
    session_id = uuid4()
    span_id = uuid4()

    await rag_repo.save_cefr_assessment(
        {
            "assessment_id": str(uuid4()),
            "user_id": str(nicolas_id),
            "assessed_at": now_utc,
            "cefr_level": "B2",
        }
    )
    await rag_repo.upsert_learning_unit(
        LearningUnitDocument(
            unit_id=unit_id,
            user_id=nicolas_id,
            unit_type=UnitType.ERROR_NODE,
            cefr_band="B2",
            origin_mode="daily_learning",
            canonical_text="Yesterday I go",
            original_span="Yesterday I go",
            target_correction="Yesterday I went",
            abstract_rule="past simple",
            contrastive_explanation="Use past simple with yesterday.",
            error_category=ErrorCategory.VERB_TENSE,
            salience_level=SalienceLevel.SALIENT,
            noticed=True,
            feedback_state=FeedbackState.DETECTED,
            memory_stage=MemoryStage.DECLARATIVE,
            fsrs=FSRSCardState(due_at=now_utc, stability=2.0, difficulty=5.0),
            embedding_text="[verb_tense] Yesterday I go",
            embedding=make_unit_basis_vector(1),
            created_at=now_utc,
            updated_at=now_utc,
        )
    )
    await rag_repo.save_session({"session_id": str(session_id), "user_id": str(nicolas_id)})
    await rag_repo.save_review_log(
        ReviewLogRecord(
            user_id=nicolas_id,
            unit_id=unit_id,
            task_measure_type=TaskMeasureType.CR,
            modality="writing",
            rating=3,
            reviewed_at=now_utc,
            local_review_date="2026-12-03",
            is_canonical_daily_review=True,
            stability_before=2.0,
            stability_after=5.0,
            difficulty_before=5.0,
            difficulty_after=4.8,
            fsrs_state_before=0,
            fsrs_state_after=2,
        )
    )
    await rag_repo.upsert_episodic_summary(
        EpisodicSummaryDocument(
            user_id=nicolas_id,
            session_id=session_id,
            modality="writing",
            genre_pair="daily_learning:curated_topics",
            embedding_text="architecture trade-offs summary",
            embedding=make_unit_basis_vector(2),
            created_at=now_utc,
        )
    )
    await rag_repo.save_raw_transcript(
        user_id=nicolas_id,
        session_id=session_id,
        raw_transcript="Raw session text",
        created_at=now_utc,
    )
    await rag_repo.record_friction_event(
        AffectiveFrictionEvent(
            user_id=nicolas_id,
            session_id=session_id,
            reason="abandoned",
            modality="writing",
            created_at=now_utc,
        )
    )
    await rag_repo.save_noticing_span(
        NoticingSpanRecord(
            span_id=span_id,
            user_id=nicolas_id,
            unit_id=unit_id,
            session_id=session_id,
            surface_text="Yesterday I went",
            structural_tag="verb_tense",
            presented_at=now_utc,
            activated=True,
        )
    )

    reset_report = await reset_and_seed_users(rag_repo, clock=frozen_clock)
    deleted = reset_report["deleted"]
    assert isinstance(deleted, dict)
    assert deleted["users"] == 3
    assert deleted["cefr_assessments"] == 1
    assert deleted["user_gamification"] == 3
    assert deleted["learning_units"] == 1
    assert deleted["sessions"] == 1
    assert deleted["review_logs"] == 1
    assert deleted["episodic_summaries"] == 1
    assert deleted["session_transcripts"] == 1
    assert deleted["affective_friction_events"] == 1
    assert deleted["noticing_spans"] == 1

    # Legacy user is completely gone
    assert await rag_repo.get_user_profile(DEFAULT_TEST_USER_ID) is None
    assert await rag_repo.get_gamification(DEFAULT_TEST_USER_ID) is None

    # Prior nicolas ID and history are wiped; fresh nicolas & flávia start at zero
    assert await rag_repo.get_user_profile(nicolas_id) is None
    fresh_nicolas = await rag_repo.get_user_by_username_normalized("nicolas")
    fresh_flavia = await rag_repo.get_user_by_username_normalized("flavia")
    assert fresh_nicolas is not None and fresh_flavia is not None
    fresh_nicolas_id = UUID(str(fresh_nicolas["user_id"]))
    assert fresh_nicolas_id != nicolas_id
    assert fresh_nicolas["onboarding_completed"] is False
    assert fresh_nicolas["cefr_band"] is None
    assert fresh_nicolas["cefr_profile"] is None
    assert await rag_repo.list_learning_units(fresh_nicolas_id) == []
    assert await rag_repo.list_cefr_assessments(fresh_nicolas_id) == []
    assert await rag_repo.list_recent_sessions(fresh_nicolas_id) == []
    fresh_gam = await rag_repo.get_gamification(fresh_nicolas_id)
    assert fresh_gam is not None and fresh_gam["total_xp"] == 0


async def test_cefr_assessment_repository_ordering_by_assessed_at(
    rag_repo: InMemoryMemoryRAGRepository,
) -> None:
    """list_cefr_assessments and get_latest_cefr_assessment sort by assessed_at descending."""
    user_id = uuid4()
    t1 = datetime(2026, 12, 1, 10, 0, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 3, 10, 0, 0, tzinfo=UTC)
    older_id = uuid4()
    newer_id = uuid4()

    await rag_repo.save_cefr_assessment(
        {"assessment_id": str(older_id), "user_id": str(user_id), "assessed_at": t1}
    )
    await rag_repo.save_cefr_assessment(
        {"assessment_id": str(newer_id), "user_id": str(user_id), "assessed_at": t2}
    )

    latest = await rag_repo.get_latest_cefr_assessment(user_id)
    assert latest is not None
    assert latest["assessment_id"] == str(newer_id)

    listed = await rag_repo.list_cefr_assessments(user_id, limit=10)
    assert [item["assessment_id"] for item in listed] == [str(newer_id), str(older_id)]


async def test_cross_account_isolation_between_nicolas_and_flavia(
    auth_client: AsyncClient,
    rag_repo: InMemoryMemoryRAGRepository,
    frozen_clock: FrozenClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify strict multi-user isolation: Flávia receives 404 on Nicolas's sessions/units/spans."""
    monkeypatch.setenv("SEED_NICOLAS_PASSWORD", "test-nicolas-pass")
    monkeypatch.setenv("SEED_FLAVIA_PASSWORD", "test-flavia-pass")
    await seed_initial_users(rag_repo, clock=frozen_clock)

    nicolas_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "nicolas", "password": "test-nicolas-pass"},
    )
    flavia_login = await auth_client.post(
        "/api/v1/auth/login",
        json={"username": "flávia", "password": "test-flavia-pass"},
    )
    nicolas_headers = {"Authorization": f"Bearer {nicolas_login.json()['access_token']}"}
    flavia_headers = {"Authorization": f"Bearer {flavia_login.json()['access_token']}"}

    # Onboard both users independently
    for headers, sample in (
        (
            nicolas_headers,
            "Yesterday I go to the standup because I am responsible of the migration checklist.",
        ),
        (
            flavia_headers,
            (
                "Although our sprint deadline was tight, we aligned stakeholders early "
                "and validated the distributed caching strategy in staging."
            ),
        ),
    ):
        cefr = await auth_client.post(
            "/api/v1/onboarding/cefr",
            headers=headers,
            json={
                "input_modality": "text",
                "task_prompt": "Describe a recent project challenge you solved.",
                "user_response": sample,
            },
        )
        assert cefr.status_code == 200

    # Nicolas creates a session, gets Noticing spans, submits a production turn, and completes it
    create_sess = await auth_client.post(
        "/api/v1/sessions",
        headers=nicolas_headers,
        json={
            "duration_minutes": 15,
            "session_mode": "daily_learning",
            "session_track": "curated_topics",
            "modality": "writing",
        },
    )
    assert create_sess.status_code == 201
    sess_body = create_sess.json()
    nicolas_session_id = sess_body["session_id"]

    # Create a NoticingSpanRecord owned by Nicolas to test noticing cross-account isolation
    nicolas_doc = await rag_repo.get_user_by_username_normalized("nicolas")
    assert nicolas_doc is not None
    nicolas_id = UUID(str(nicolas_doc["user_id"]))
    nicolas_units = await rag_repo.list_learning_units(nicolas_id, unit_type=UnitType.ERROR_NODE)
    assert len(nicolas_units) >= 1
    nicolas_error_node_id = str(nicolas_units[0].unit_id)

    nicolas_span_id = uuid4()
    await rag_repo.save_noticing_span(
        NoticingSpanRecord(
            span_id=nicolas_span_id,
            user_id=nicolas_id,
            unit_id=nicolas_units[0].unit_id,
            session_id=UUID(nicolas_session_id),
            surface_text="weigh the trade-offs",
            structural_tag="lexical_chunk",
            presented_at=frozen_clock.now_utc(),
            activated=True,
        )
    )

    prod_resp = await auth_client.post(
        f"/api/v1/sessions/{nicolas_session_id}/production/turn",
        headers=nicolas_headers,
        json={
            "submission_text": (
                "Yesterday I go to the architecture review so our team could "
                "weigh the trade-offs before rolling out the migration."
            ),
            "response_latency_ms": 1400,
            "edit_backtrack_count": 0,
        },
    )
    assert prod_resp.status_code == 200

    complete_resp = await auth_client.post(
        f"/api/v1/sessions/{nicolas_session_id}/complete",
        headers=nicolas_headers,
        json={"force_early_exit": False},
    )
    assert complete_resp.status_code == 200

    # Flávia attempts cross-account access to ALL Nicolas resources -> 404 RESOURCE_NOT_FOUND
    for method, path, payload in (
        ("GET", f"/api/v1/sessions/{nicolas_session_id}", None),
        ("GET", f"/api/v1/sessions/{nicolas_session_id}/summary", None),
        (
            "POST",
            f"/api/v1/sessions/{nicolas_session_id}/production/turn",
            {
                "submission_text": "Attempted cross-account turn submission.",
                "response_latency_ms": 500,
                "edit_backtrack_count": 0,
            },
        ),
        (
            "POST",
            f"/api/v1/sessions/{nicolas_session_id}/tts",
            {"text": "Cross-account TTS probe", "persona": "daily_partner"},
        ),
        (
            "POST",
            f"/api/v1/sessions/{nicolas_session_id}/complete",
            {"force_early_exit": False},
        ),
        ("POST", f"/api/v1/feedback/{nicolas_error_node_id}/prompt", None),
        (
            "POST",
            f"/api/v1/feedback/{nicolas_error_node_id}/attempt",
            {
                "submission": "Yesterday I went to the architecture review.",
                "modality": "writing",
                "response_latency_ms": 900,
                "hesitation_ratio": 0.0,
                "edit_backtrack_count": 0,
            },
        ),
        (
            "POST",
            f"/api/v1/noticing/{nicolas_span_id}/confirm",
            {"user_response": "weigh the trade-offs"},
        ),
    ):
        cross = await auth_client.request(method, path, headers=flavia_headers, json=payload)
        assert cross.status_code == 404, (
            f"Expected 404 for cross-account {method} {path}, got {cross.status_code}: {cross.text}"
        )
        assert cross.json()["error"]["code"] == "RESOURCE_NOT_FOUND"

    # Flávia's own dashboard & telemetry remain isolated at zero XP/sessions
    flavia_dash = await auth_client.get("/api/v1/dashboard/home", headers=flavia_headers)
    assert flavia_dash.status_code == 200
    assert flavia_dash.json()["gamification"]["total_xp"] == 0
    assert flavia_dash.json()["gamification"]["current_streak_days"] == 0

    nicolas_dash = await auth_client.get("/api/v1/dashboard/home", headers=nicolas_headers)
    assert nicolas_dash.status_code == 200
    assert nicolas_dash.json()["gamification"]["total_xp"] > 0
