"""Embedding provider port, deterministic local hash embedder, and Gemini 768d client."""

from __future__ import annotations

import asyncio
import hashlib
import math
import re
from collections.abc import Sequence
from typing import Protocol

EMBEDDING_DIMENSIONS: int = 768
_TOKEN_RE = re.compile(r"[a-z0-9']+")


class EmbeddingPort(Protocol):
    """Port for generating dense semantic embeddings."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of texts into dense L2-normalized float vectors."""
        ...


def l2_normalize(vector: Sequence[float]) -> list[float]:
    """Return an L2-normalized copy of the input vector."""
    norm = math.sqrt(sum(v * v for v in vector))
    if norm <= 1e-12:
        if not vector:
            return []
        result = [0.0] * len(vector)
        result[0] = 1.0
        return result
    return [float(v) / norm for v in vector]


def cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float:
    """Compute exact cosine similarity in [-1.0, 1.0] between two vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=True))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a <= 1e-12 or norm_b <= 1e-12:
        return 0.0
    raw = dot / (norm_a * norm_b)
    return max(-1.0, min(1.0, raw))


class DeterministicHashEmbeddingProvider:
    """Offline deterministic 768-dimensional L2-normalized feature-hashing embedder."""

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        self._dimensions: int = dimensions

    @property
    def dimensions(self) -> int:
        """Return configured vector dimensionality."""
        return self._dimensions

    def _embed_single(self, text: str) -> list[float]:
        vec = [0.0] * self._dimensions
        normalized = text.strip().lower()
        tokens = _TOKEN_RE.findall(normalized)
        features: list[str] = []
        for token in tokens:
            features.append(f"tok:{token}")
            if len(token) >= 3:
                for idx in range(len(token) - 2):
                    features.append(f"tri:{token[idx : idx + 3]}")
        for idx in range(len(tokens) - 1):
            features.append(f"bi:{tokens[idx]}_{tokens[idx + 1]}")
        if not features:
            features = [f"raw:{normalized}"]

        for feature in features:
            digest = hashlib.blake2b(feature.encode("utf-8"), digest_size=8).digest()
            bucket = int.from_bytes(digest[:4], "big") % self._dimensions
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            weight = 2.0 if feature.startswith("tok:") else 1.0
            vec[bucket] += sign * weight

        return l2_normalize(vec)

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Deterministically embed a list of texts into L2-normalized 768d vectors."""
        return [self._embed_single(text) for text in texts]


class GeminiEmbeddingClient:
    """Gemini API embedding client using gemini-embedding-001 at 768 dimensions."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-embedding-001",
        dimensions: int = EMBEDDING_DIMENSIONS,
    ) -> None:
        self._api_key: str = api_key
        self._model: str = model
        self._dimensions: int = dimensions
        self._client: object | None = None

    def _embed_sync(self, texts: list[str]) -> list[list[float]]:
        from google import genai
        from google.genai import types

        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        client = self._client
        response = client.models.embed_content(  # type: ignore[attr-defined]
            model=self._model,
            contents=texts,
            config=types.EmbedContentConfig(output_dimensionality=self._dimensions),
        )
        embeddings = response.embeddings or []
        vectors: list[list[float]] = []
        for item in embeddings:
            raw_values = list(item.values or [])
            vectors.append(l2_normalize(raw_values))
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"Gemini embedding count mismatch: expected {len(texts)}, got {len(vectors)}."
            )
        return vectors

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Call Gemini embed_content asynchronously and L2-normalize 768d vectors."""
        if not texts:
            return []
        return await asyncio.to_thread(self._embed_sync, texts)
