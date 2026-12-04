"""YouTube Data API v3 adapter, URL/ID parser, ISO-8601 duration parser, and offline stub."""

from __future__ import annotations

import re
from typing import Protocol
from urllib.parse import parse_qs, urlparse

import httpx

from core.exceptions import ExternalServiceError, ResourceNotFoundError

_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def extract_youtube_video_id(value: str) -> str | None:
    """Extract an 11-character YouTube videoId from a raw ID or standard/music URL."""
    raw = value.strip()
    if _VIDEO_ID_RE.match(raw):
        return raw

    if "://" not in raw and ("youtube.com" in raw or "youtu.be" in raw):
        raw = f"https://{raw}"
    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    if host.endswith("youtu.be"):
        candidate = parsed.path.strip("/").split("/")[0]
        return candidate if _VIDEO_ID_RE.match(candidate) else None

    if "youtube.com" in host or "youtube-nocookie.com" in host:
        query_v = parse_qs(parsed.query).get("v", [])
        if query_v and _VIDEO_ID_RE.match(query_v[0]):
            return query_v[0]
        parts = [segment for segment in parsed.path.split("/") if segment]
        if len(parts) >= 2 and parts[0] in {"embed", "shorts", "v"}:
            return parts[1] if _VIDEO_ID_RE.match(parts[1]) else None
    return None


def parse_iso8601_duration_seconds(duration_str: str) -> int:
    """Convert YouTube ISO-8601 contentDetails.duration (e.g. 'PT3M42S') into seconds."""
    match = _ISO_DURATION_RE.match(duration_str.strip())
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    return hours * 3600 + minutes * 60 + seconds


def split_artist_and_title(youtube_title: str, channel_title: str = "") -> tuple[str, str]:
    """Heuristically split 'Artist - Song Title (Lyrics)' into (artist, clean_title)."""
    cleaned = re.sub(
        r"\s*[\(\[]\s*(?:official\s*(?:music\s*)?(?:video|audio|lyric\s*video)|"
        r"with\s*lyrics|lyrics?|hd|4k|hq|audio)\s*[\)\]]",
        "",
        youtube_title,
        flags=re.IGNORECASE,
    ).strip()
    if " - " in cleaned:
        left, right = cleaned.split(" - ", 1)
        return left.strip(), right.strip()
    clean_channel = re.sub(r"\s*-\s*Topic$", "", channel_title, flags=re.IGNORECASE).strip()
    clean_channel = re.sub(r"VEVO$", "", clean_channel, flags=re.IGNORECASE).strip()
    return clean_channel, cleaned


class YouTubeVideoMetadata:
    """Normalized metadata returned by YouTube Data API v3 videos.list / search.list."""

    def __init__(
        self,
        *,
        video_id: str,
        title: str,
        channel_title: str,
        thumbnail_url: str,
        duration_seconds: int,
        embeddable: bool,
    ) -> None:
        self.video_id = video_id
        self.title = title
        self.channel_title = channel_title
        self.thumbnail_url = thumbnail_url
        self.duration_seconds = duration_seconds
        self.embeddable = embeddable


class YouTubeClientPort(Protocol):
    """Port abstracting YouTube Data API v3 calls for testing and production."""

    @property
    def is_configured(self) -> bool:
        """Return True when live YouTube Data API v3 calls are configured."""
        ...

    async def get_video_metadata(self, video_id: str) -> YouTubeVideoMetadata:
        """Fetch metadata and status.embeddable for a single YouTube videoId (1 quota unit)."""
        ...

    async def search_embeddable_music(
        self,
        query: str,
        *,
        max_results: int = 5,
    ) -> list[YouTubeVideoMetadata]:
        """Search embeddable English music videos (videoCategoryId=10, videoEmbeddable=true)."""
        ...


def _pick_thumbnail(thumbnails: dict[str, object], video_id: str) -> str:
    for key in ("high", "medium", "default"):
        entry = thumbnails.get(key)
        if isinstance(entry, dict) and isinstance(entry.get("url"), str):
            return str(entry["url"])
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


class YouTubeDataApiClient:
    """Async HTTP client calling YouTube Data API v3 (`videos` and `search`)."""

    BASE_URL = "https://www.googleapis.com/youtube/v3"

    def __init__(self, api_key: str) -> None:
        self._api_key: str = api_key.strip()

    @property
    def is_configured(self) -> bool:
        """Return True when YOUTUBE_API_KEY is non-empty."""
        return bool(self._api_key)

    async def get_video_metadata(self, video_id: str) -> YouTubeVideoMetadata:
        """Call videos.list (1 quota unit) and enforce status.embeddable == True."""
        if not self.is_configured:
            return YouTubeVideoMetadata(
                video_id=video_id,
                title=f"YouTube Track ({video_id})",
                channel_title="",
                thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
                duration_seconds=0,
                embeddable=True,
            )

        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                f"{self.BASE_URL}/videos",
                params={
                    "part": "snippet,contentDetails,status",
                    "id": video_id,
                    "key": self._api_key,
                },
            )
        if resp.status_code != 200:
            raise ExternalServiceError(
                "Não foi possível consultar a YouTube Data API v3 no momento.",
                code="YOUTUBE_API_ERROR",
                details={"status_code": resp.status_code},
            )

        items = resp.json().get("items") or []
        if not items:
            raise ResourceNotFoundError(
                f"Vídeo '{video_id}' não encontrado no YouTube.",
                code="YOUTUBE_VIDEO_NOT_FOUND",
            )
        item = items[0]
        snippet = item.get("snippet") or {}
        content_details = item.get("contentDetails") or {}
        status_info = item.get("status") or {}
        embeddable = bool(status_info.get("embeddable", False))
        thumbnails = (
            snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), dict) else {}
        )
        return YouTubeVideoMetadata(
            video_id=video_id,
            title=str(snippet.get("title") or video_id),
            channel_title=str(snippet.get("channelTitle") or ""),
            thumbnail_url=_pick_thumbnail(thumbnails, video_id),
            duration_seconds=parse_iso8601_duration_seconds(
                str(content_details.get("duration") or "")
            ),
            embeddable=embeddable,
        )

    async def search_embeddable_music(
        self,
        query: str,
        *,
        max_results: int = 5,
    ) -> list[YouTubeVideoMetadata]:
        """Run search.list with videoEmbeddable=true & videoCategoryId=10, enriched via videos."""
        if not self.is_configured:
            return []

        async with httpx.AsyncClient(timeout=12.0) as client:
            search_resp = await client.get(
                f"{self.BASE_URL}/search",
                params={
                    "part": "snippet",
                    "q": query,
                    "type": "video",
                    "videoEmbeddable": "true",
                    "videoCategoryId": "10",
                    "maxResults": max_results,
                    "key": self._api_key,
                },
            )
            if search_resp.status_code != 200:
                raise ExternalServiceError(
                    "Falha na busca de músicas na YouTube Data API v3.",
                    code="YOUTUBE_SEARCH_FAILED",
                    details={"status_code": search_resp.status_code},
                )
            raw_items = search_resp.json().get("items") or []
            video_ids = [
                str(entry.get("id", {}).get("videoId"))
                for entry in raw_items
                if isinstance(entry.get("id"), dict) and entry["id"].get("videoId")
            ]
            if not video_ids:
                return []

            videos_resp = await client.get(
                f"{self.BASE_URL}/videos",
                params={
                    "part": "snippet,contentDetails,status",
                    "id": ",".join(video_ids),
                    "key": self._api_key,
                },
            )
            if videos_resp.status_code != 200:
                return []

        results: list[YouTubeVideoMetadata] = []
        for item in videos_resp.json().get("items") or []:
            vid = str(item.get("id") or "")
            snippet = item.get("snippet") or {}
            content_details = item.get("contentDetails") or {}
            status_info = item.get("status") or {}
            if not bool(status_info.get("embeddable", False)):
                continue
            thumbs = (
                snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), dict) else {}
            )
            results.append(
                YouTubeVideoMetadata(
                    video_id=vid,
                    title=str(snippet.get("title") or vid),
                    channel_title=str(snippet.get("channelTitle") or ""),
                    thumbnail_url=_pick_thumbnail(thumbs, vid),
                    duration_seconds=parse_iso8601_duration_seconds(
                        str(content_details.get("duration") or "")
                    ),
                    embeddable=True,
                )
            )
        return results


class StubYouTubeClient:
    """Deterministic offline YouTube client used when running unit/HTTP tests."""

    def __init__(
        self,
        *,
        configured: bool = False,
        videos: dict[str, YouTubeVideoMetadata] | None = None,
    ) -> None:
        self._configured = configured
        self._videos: dict[str, YouTubeVideoMetadata] = videos or {}

    @property
    def is_configured(self) -> bool:
        """Return whether this stub simulates an active YouTube API key."""
        return self._configured

    async def get_video_metadata(self, video_id: str) -> YouTubeVideoMetadata:
        """Return scripted metadata or permissive default for offline tests."""
        if video_id in self._videos:
            return self._videos[video_id]
        return YouTubeVideoMetadata(
            video_id=video_id,
            title=f"Offline Sample Track ({video_id})",
            channel_title="Sample Channel",
            thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            duration_seconds=210,
            embeddable=True,
        )

    async def search_embeddable_music(
        self,
        query: str,
        *,
        max_results: int = 5,
    ) -> list[YouTubeVideoMetadata]:
        """Return matching scripted videos when configured."""
        if not self._configured:
            return []
        q_lower = query.lower()
        matches = [
            meta
            for meta in self._videos.values()
            if meta.embeddable
            and (q_lower in meta.title.lower() or q_lower in meta.channel_title.lower())
        ]
        return matches[:max_results]
