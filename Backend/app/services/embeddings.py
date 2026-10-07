"""Central embedding client — OpenRouter / Nemotron Embed VL 1B V2.

- Text-only for now (model is multimodal, images later).
- Asymmetric prefixes: ``query: `` for user questions, ``passage: `` for
  stored documents. Required because OpenRouter does not forward input_type.
- Free-tier privacy: only the sanitized question text is sent, never the
  student profile (income / category / PWD).
- Fail-soft everywhere: return None so callers fall back to keyword search.
"""

from __future__ import annotations

import logging
import math
import re
from typing import Any, List, Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

OPENROUTER_URL = "https://openrouter.ai/api/v1/embeddings"

QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "

# Manual success-only cache: (model, dim, sanitized_query) -> vector copy.
# lru_cache is deliberately NOT used: it would cache None failures and
# ignore model/dim changes.
_QUERY_CACHE: dict[tuple[str, int, str], List[float]] = {}
_QUERY_CACHE_MAX = 1024


def sanitize_query(query: str) -> str:
    """Strip PII for the free tier, but keep academic signals.

    - emails / phone numbers are removed
    - ``78%`` -> ``78 percent`` (keeps marks meaning, avoids bare %)
    """
    query = re.sub(r"[\w\.-]+@[\w\.-]+\.\w+", "", query)
    query = re.sub(r"\b\d{10}\b|\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b", "", query)
    query = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"\1 percent", query)
    return " ".join(query.split())


def _normalize_l2(vector: List[float]) -> List[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        return vector
    return [x / norm for x in vector]


def _log_embed_error(status: int | None, msg: str) -> None:
    # 402 = no credits, 429 = rate-limited (free tier 50/day): don't retry,
    # just warn once. 5xx: retry upstream if needed.
    if status in (402, 429):
        logger.warning("Embedding skipped (status=%s): %s", status, msg)
    else:
        logger.warning("Embedding failed (status=%s): %s", status, msg)


def embed_texts(
    texts: List[str],
    prefix: str = "",
    *,
    use_cache: bool = False,
) -> Optional[List[List[float]]]:
    """Batch embed. Returns None when disabled / keyless / errored."""
    if not settings.embed_enabled or not settings.openrouter_api_key:
        return None
    if not texts:
        return []

    prefixed = [f"{prefix}{t}"[:6000] for t in texts]
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": settings.embed_model,
        "input": prefixed,
        "encoding_format": "float",
    }
    # Ask for truncated dims natively when the provider supports it;
    # otherwise we truncate client-side below (see Matryoshka note).
    if settings.embed_dim and settings.embed_dim != 2048:
        payload["dimensions"] = settings.embed_dim

    try:
        with httpx.Client(timeout=settings.embed_timeout) as client:
            resp = client.post(OPENROUTER_URL, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        _log_embed_error(
            exc.response.status_code if exc.response is not None else None,
            str(exc)[:300],
        )
        return None
    except Exception as exc:  # noqa: BLE001 - fail soft to keyword fallback
        logger.warning("Embedding request failed: %s", str(exc)[:300])
        return None

    embeddings: List[List[float]] = []
    for item in data.get("data", []):
        emb = item.get("embedding", []) or []
        # Client-side Matryoshka truncation. NOTE: NVIDIA has not confirmed
        # this model is Matryoshka-trained — verify recall (2048 vs 1024)
        # before large backfills. With <10k rows the quality gap is small
        # either way, and 1024 keeps a future pgvector index possible
        # (pgvector HNSW limit is 2000 dims).
        if len(emb) > settings.embed_dim:
            emb = emb[: settings.embed_dim]
        embeddings.append(_normalize_l2(list(emb)))
    if len(embeddings) != len(texts):
        logger.warning(
            "Embedding count mismatch: got %d for %d texts", len(embeddings), len(texts)
        )
        return None
    _ = use_cache  # reserved for document-side batch caching later
    return embeddings


async def aembed_texts(
    texts: List[str], prefix: str = ""
) -> Optional[List[List[float]]]:
    """Async variant for use inside async routes (guidance)."""
    if not settings.embed_enabled or not settings.openrouter_api_key:
        return None
    if not texts:
        return []
    prefixed = [f"{prefix}{t}"[:6000] for t in texts]
    headers = {
        "Authorization": f"Bearer {settings.openrouter_api_key}",
        "Content-Type": "application/json",
    }
    payload: dict[str, Any] = {
        "model": settings.embed_model,
        "input": prefixed,
        "encoding_format": "float",
    }
    if settings.embed_dim and settings.embed_dim != 2048:
        payload["dimensions"] = settings.embed_dim
    try:
        async with httpx.AsyncClient(timeout=settings.embed_timeout) as client:
            resp = await client.post(OPENROUTER_URL, headers=headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPStatusError as exc:
        _log_embed_error(
            exc.response.status_code if exc.response is not None else None,
            str(exc)[:300],
        )
        return None
    except Exception as exc:  # noqa: BLE001
        logger.warning("Async embedding request failed: %s", str(exc)[:300])
        return None
    out: List[List[float]] = []
    for item in data.get("data", []):
        emb = item.get("embedding", []) or []
        if len(emb) > settings.embed_dim:
            emb = emb[: settings.embed_dim]
        out.append(_normalize_l2(list(emb)))
    return out if len(out) == len(texts) else None


def _embed_query_uncached(sanitized: str) -> Optional[List[float]]:
    res = embed_texts([sanitized], prefix=QUERY_PREFIX)
    if res:
        return res[0]
    return None


def embed_query(query: str) -> Optional[List[float]]:
    """Embed a user question (sanitized on :free, success-only cached)."""
    q = query.strip()
    if not q:
        return None
    if ":free" in settings.embed_model:
        q = sanitize_query(q)
    key = (settings.embed_model, settings.embed_dim, q)
    hit = _QUERY_CACHE.get(key)
    if hit is not None:
        return list(hit)  # copy: callers must not mutate the cache
    vec = _embed_query_uncached(q)
    if vec is None:
        return None  # do NOT cache failures (rate-limit would stick)
    if len(_QUERY_CACHE) >= _QUERY_CACHE_MAX:
        _QUERY_CACHE.pop(next(iter(_QUERY_CACHE)))
    _QUERY_CACHE[key] = list(vec)
    return list(vec)


def embed_documents(texts: List[str]) -> Optional[List[List[float]]]:
    """Embed stored passages with the ``passage: `` prefix (enforced)."""
    return embed_texts(texts, prefix=PASSAGE_PREFIX)


def clear_query_cache() -> None:
    _QUERY_CACHE.clear()


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """Dot product == cosine for L2-normalized vectors. 0.0 on mismatch."""
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(x * y for x, y in zip(a, b))


def _clean(v: Any) -> str:
    if v is None:
        return ""
    s = v if isinstance(v, str) else str(v)
    s = s.strip()
    return "" if s.lower() == "none" else s


def _field(obj: Any, name: str) -> Any:
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def build_scholarship_text(s: Any) -> str:
    parts = [
        _clean(_field(s, "title")),
        _clean(_field(s, "provider")),
        _clean(_field(s, "description")),
        " ".join(
            p
            for p in [
                _clean(_field(s, "education_level")),
                _clean(_field(s, "state")),
                _clean(_field(s, "category")),
            ]
            if p
        ),
    ]
    return " | ".join(p for p in parts if p)


def build_college_text(c: Any) -> str:
    courses = _field(c, "courses_offered")
    if isinstance(courses, list):
        courses = ", ".join(_clean(x) for x in courses if _clean(x))
    else:
        courses = _clean(courses)
    parts = [
        _clean(_field(c, "name")),
        courses,
        " ".join(
            p
            for p in [_clean(_field(c, "city")), _clean(_field(c, "state"))]
            if p
        ),
        " ".join(
            p
            for p in [
                _clean(_field(c, "eligibility_notes")),
                _clean(_field(c, "entrance_exams")),
            ]
            if p
        ),
    ]
    return " | ".join(p for p in parts if p)
