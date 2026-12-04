"""Public LRCLIB API client (`lrclib.net`) and deterministic offline stub."""

from __future__ import annotations

from typing import Protocol

import httpx


class LrclibClientPort(Protocol):
    """Port fetching synced `.lrc` lyrics without channel OAuth."""

    async def fetch_synced_lyrics(
        self,
        *,
        track_name: str,
        artist_name: str = "",
        duration_seconds: int | None = None,
    ) -> str | None:
        """Return synced LRC lyrics string if available, else None."""
        ...


def _pick_best_synced_record(
    records: list[dict[str, object]],
    *,
    duration_seconds: int | None,
) -> str | None:
    synced_candidates = [
        item
        for item in records
        if isinstance(item, dict)
        and isinstance(item.get("syncedLyrics"), str)
        and str(item.get("syncedLyrics")).strip()
        and not bool(item.get("instrumental", False))
    ]
    if not synced_candidates:
        return None
    if duration_seconds and duration_seconds > 0:
        synced_candidates.sort(
            key=lambda item: abs(float(str(item.get("duration") or 0)) - float(duration_seconds))
        )
    return str(synced_candidates[0]["syncedLyrics"]).strip()


class HttpLrclibClient:
    """Async LRCLIB client sending the required User-Agent header."""

    BASE_URL = "https://lrclib.net/api"

    def __init__(self, user_agent: str) -> None:
        self._user_agent = user_agent.strip() or "InglesTodoDia/1.0"

    async def fetch_synced_lyrics(
        self,
        *,
        track_name: str,
        artist_name: str = "",
        duration_seconds: int | None = None,
    ) -> str | None:
        """Query `/api/get` when artist+track are known, falling back to `/api/search`."""
        clean_track = track_name.strip()
        clean_artist = artist_name.strip()
        if not clean_track:
            return None

        headers = {"User-Agent": self._user_agent}
        async with httpx.AsyncClient(timeout=10.0, headers=headers) as client:
            if clean_artist:
                get_params: dict[str, object] = {
                    "track_name": clean_track,
                    "artist_name": clean_artist,
                }
                if duration_seconds and duration_seconds > 0:
                    get_params["duration"] = duration_seconds
                try:
                    resp = await client.get(f"{self.BASE_URL}/get", params=get_params)
                    if resp.status_code == 200:
                        data = resp.json()
                        synced = data.get("syncedLyrics") if isinstance(data, dict) else None
                        if isinstance(synced, str) and synced.strip():
                            return synced.strip()
                except httpx.HTTPError:
                    pass

            query_text = f"{clean_artist} {clean_track}".strip()
            try:
                search_resp = await client.get(f"{self.BASE_URL}/search", params={"q": query_text})
                if search_resp.status_code == 200:
                    payload = search_resp.json()
                    if isinstance(payload, list):
                        return _pick_best_synced_record(payload, duration_seconds=duration_seconds)
            except httpx.HTTPError:
                return None
        return None


class StubLrclibClient:
    """Offline stub for testing LRCLIB lookup cleanly without network calls."""

    def __init__(self, lyrics_by_track: dict[str, str] | None = None) -> None:
        self._lyrics_by_track: dict[str, str] = lyrics_by_track or {}

    async def fetch_synced_lyrics(
        self,
        *,
        track_name: str,
        artist_name: str = "",
        duration_seconds: int | None = None,
    ) -> str | None:
        """Return matching scripted synced lyrics if registered."""
        _ = (artist_name, duration_seconds)
        return self._lyrics_by_track.get(track_name.strip().lower())
