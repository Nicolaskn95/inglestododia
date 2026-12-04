"""Integration smoke tests verifying full FastAPI app assembly via main.create_app."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from httpx import ASGITransport, AsyncClient

from core.clock import FixedClock
from core.config import Settings
from core.embeddings import DeterministicHashEmbeddingProvider
from core.gemini_client import StubGeminiClient
from main import create_app


async def test_create_app_wires_auth_cefr_and_clean_user_isolation() -> None:
    """Verify create_app boots clean seeded accounts, enforces onboarding, and isolates users."""
    settings = Settings(
        jwt_secret_key="integration-test-jwt-secret-key-at-least-32-bytes",
        seed_users_on_startup=True,
        seed_nicolas_password="test-nicolas-pass",
        seed_flavia_password="test-flavia-pass",
    )
    app = create_app(
        settings=settings,
        clock=FixedClock(datetime(2026, 12, 3, 15, 0, 0, tzinfo=UTC)),
        embeddings=DeterministicHashEmbeddingProvider(),
        gemini_client=StubGeminiClient(),
        use_in_memory_repo=True,
    )

    legacy_user_id = UUID("00000000-0000-4000-8000-000000000001")

    async with app.router.lifespan_context(app):
        repo = app.state.rag_repo
        assert await repo.get_user_profile(legacy_user_id) is None
        assert await repo.list_learning_units(legacy_user_id) == []

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            unauth_home = await client.get("/api/v1/dashboard/home")
            assert unauth_home.status_code == 401
            assert unauth_home.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"

            nicolas_login = await client.post(
                "/api/v1/auth/login",
                json={"username": "Nicolas", "password": "test-nicolas-pass"},
            )
            assert nicolas_login.status_code == 200
            nicolas_payload = nicolas_login.json()
            assert nicolas_payload["user"]["username"] == "nicolas"
            assert nicolas_payload["user"]["onboarding_completed"] is False
            nicolas_headers = {"Authorization": f"Bearer {nicolas_payload['access_token']}"}

            blocked_home = await client.get("/api/v1/dashboard/home", headers=nicolas_headers)
            assert blocked_home.status_code == 403
            assert blocked_home.json()["error"]["code"] == "ONBOARDING_REQUIRED"

            cefr_resp = await client.post(
                "/api/v1/onboarding/cefr",
                headers=nicolas_headers,
                json={
                    "input_modality": "text",
                    "task_prompt": (
                        "Describe your professional background and English learning goals."
                    ),
                    "user_response": (
                        "Yesterday I go to the office early because I am engineer and I am "
                        "responsible of the release. Always I check the logs before we make a "
                        "meeting and I pretend to recieve the report by noon when she have time."
                    ),
                },
            )
            assert cefr_resp.status_code == 200
            cefr_data = cefr_resp.json()
            assert cefr_data["onboarding_completed"] is True
            assert cefr_data["persisted_error_nodes_count"] >= 1
            detected_level = cefr_data["assessment"]["cefr_level"]

            nicolas_home = await client.get("/api/v1/dashboard/home", headers=nicolas_headers)
            assert nicolas_home.status_code == 200
            home_json = nicolas_home.json()
            assert home_json["cefr_band"] == detected_level
            assert home_json["gamification"]["total_xp"] == 0
            assert home_json["gamification"]["current_streak_days"] == 0

            flavia_login = await client.post(
                "/api/v1/auth/login",
                json={"username": "FLAVIA", "password": "test-flavia-pass"},
            )
            assert flavia_login.status_code == 200
            flavia_payload = flavia_login.json()
            assert flavia_payload["user"]["username"] == "flávia"
            assert flavia_payload["user"]["onboarding_completed"] is False
            flavia_headers = {"Authorization": f"Bearer {flavia_payload['access_token']}"}

            flavia_blocked = await client.get("/api/v1/dashboard/home", headers=flavia_headers)
            assert flavia_blocked.status_code == 403
            assert flavia_blocked.json()["error"]["code"] == "ONBOARDING_REQUIRED"

            skip_resp = await client.post(
                "/api/v1/onboarding/cefr/skip",
                headers=flavia_headers,
                json={"cefr_band": "A2", "cognitive_profile": "tab_support"},
            )
            assert skip_resp.status_code == 200
            skip_json = skip_resp.json()
            assert skip_json["onboarding_completed"] is True
            assert skip_json["cefr_band"] == "A2"
            assert skip_json["cognitive_profile"] == "tab_support"

            flavia_home = await client.get("/api/v1/dashboard/home", headers=flavia_headers)
            assert flavia_home.status_code == 200
            flavia_home_json = flavia_home.json()
            assert flavia_home_json["cefr_band"] == "A2"
            assert flavia_home_json["cognitive_profile"] == "tab_support"
            assert flavia_home_json["tab_adaptations"]["enabled"] is True
