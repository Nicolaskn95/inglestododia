"""Pure LRC parser, 6-15s window clamper, and deterministic challenge option shuffler."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from features.music_immersion.schemas import (
    CuratedMusicExcerptDTO,
    DetectiveChallengeDTO,
    LrcLineDTO,
)

_LRC_TIMESTAMP_RE = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.:](\d{1,3}))?\]")
_LRC_META_TAG_RE = re.compile(r"^\[[a-zA-Z]{1,12}:.*\]$")
_CREDIT_LINE_RE = re.compile(
    r"^(?:♪+|made with|synced by|lyrics by|ti:|ar:|al:|by:|www\.|http)",
    re.IGNORECASE,
)

MIN_EXCERPT_WINDOW_SEC: float = 6.0
MAX_EXCERPT_WINDOW_SEC: float = 15.0
PRE_ROLL_SEC: float = 2.0
POST_ROLL_SEC: float = 2.0


def parse_lrc(raw_lrc: str) -> list[LrcLineDTO]:
    """Parse standard .lrc text into chronologically sorted, non-empty LrcLineDTO items."""
    parsed: list[LrcLineDTO] = []
    for raw_line in raw_lrc.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        matches = list(_LRC_TIMESTAMP_RE.finditer(stripped))
        if not matches:
            if _LRC_META_TAG_RE.match(stripped):
                continue
            continue
        lyric_text = _LRC_TIMESTAMP_RE.sub("", stripped).strip()
        if not lyric_text or _CREDIT_LINE_RE.match(lyric_text):
            continue
        for match in matches:
            minutes = int(match.group(1))
            seconds = int(match.group(2))
            frac_raw = match.group(3)
            if frac_raw is None:
                frac = 0.0
            elif len(frac_raw) == 1:
                frac = int(frac_raw) / 10.0
            elif len(frac_raw) == 2:
                frac = int(frac_raw) / 100.0
            else:
                frac = int(frac_raw) / 1000.0
            timestamp = round(minutes * 60.0 + seconds + frac, 2)
            parsed.append(LrcLineDTO(time=timestamp, text=lyric_text[:240]))

    parsed.sort(key=lambda item: item.time)
    return parsed


def apply_audio_offset(
    lines: Sequence[LrcLineDTO],
    audio_offset_sec: float,
) -> list[LrcLineDTO]:
    """Shift parsed lyric timestamps by `audio_offset_sec`, clamped to >= 0.0."""
    if audio_offset_sec == 0.0:
        return list(lines)
    return [
        LrcLineDTO(
            time=round(max(0.0, line.time + audio_offset_sec), 2),
            text=line.text,
        )
        for line in lines
    ]


def format_lrc_for_prompt(
    lines: Sequence[LrcLineDTO],
    *,
    max_lines: int = 85,
) -> str:
    """Serialize time-aligned lyric lines into compact prompt text bounded in size."""
    bounded = lines[:max_lines]
    return "\n".join(f"[{line.time:.2f}s] {line.text}" for line in bounded)


def normalize_and_clamp_excerpt(
    excerpt: CuratedMusicExcerptDTO,
    *,
    duration_seconds: int = 0,
    audio_offset_sec: float = 0.0,
) -> CuratedMusicExcerptDTO:
    """Enforce startSeconds = first-2s, endSeconds = last+2s, and 6-15s window."""
    shifted_lines = apply_audio_offset(excerpt.lines, audio_offset_sec)
    sorted_lines = sorted(shifted_lines, key=lambda item: item.time)
    first_time = sorted_lines[0].time
    last_time = sorted_lines[-1].time

    start_sec = max(0.0, round(first_time - PRE_ROLL_SEC, 2))
    end_sec = round(last_time + POST_ROLL_SEC, 2)

    if end_sec - start_sec < MIN_EXCERPT_WINDOW_SEC:
        end_sec = round(start_sec + MIN_EXCERPT_WINDOW_SEC, 2)
    elif end_sec - start_sec > MAX_EXCERPT_WINDOW_SEC:
        end_sec = round(start_sec + MAX_EXCERPT_WINDOW_SEC, 2)

    if duration_seconds > 0 and end_sec > duration_seconds:
        end_sec = float(duration_seconds)
        start_sec = max(0.0, round(end_sec - MIN_EXCERPT_WINDOW_SEC, 2))
        if end_sec <= start_sec:
            end_sec = round(start_sec + MIN_EXCERPT_WINDOW_SEC, 2)

    kept_lines = [line for line in sorted_lines if line.time <= end_sec] or sorted_lines[:1]

    return excerpt.model_copy(
        update={
            "startSeconds": start_sec,
            "endSeconds": end_sec,
            "lines": kept_lines,
        }
    )


def shuffle_challenge_options(
    challenge: DetectiveChallengeDTO,
    *,
    seed_key: str,
) -> DetectiveChallengeDTO:
    """Deterministically permute options so correctIndex is not biased toward 0."""
    options = list(challenge.options)
    correct_text = options[challenge.correctIndex]
    scored = []
    for idx, opt_text in enumerate(options):
        digest = hashlib.sha256(f"{seed_key}:{idx}:{opt_text}".encode()).hexdigest()
        scored.append((digest, opt_text))
    scored.sort(key=lambda pair: pair[0])
    reordered = [pair[1] for pair in scored]
    new_correct_index = reordered.index(correct_text)
    return challenge.model_copy(
        update={
            "options": reordered,
            "correctIndex": new_correct_index,
        }
    )
