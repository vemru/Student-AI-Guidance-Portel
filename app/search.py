import logging
import os
from urllib.parse import urlparse
import httpx
from app.sources import is_blocked, label_source, rank_sources

SERPER_URL = "https://google.serper.dev/search"
SEARCH_API_KEY = os.getenv("SEARCH_API_KEY", "")


def web_search(query: str, num_results: int = 5, prefer_recent: bool = False,
               country: str | None = None) -> list[dict]:
    api_key = os.getenv("SEARCH_API_KEY", SEARCH_API_KEY)
    if not api_key or not query.strip():
        return []
    payload = {"q": query, "num": num_results}
    if country:
        payload["gl"] = country.lower()
    try:
        resp = httpx.post(SERPER_URL, headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
                          json=payload, timeout=8.0)
        resp.raise_for_status()
        data = resp.json()
    except httpx.HTTPStatusError as exc:
        logging.getLogger(__name__).warning("Serper returned HTTP %s", exc.response.status_code)
        return []
    except (httpx.RequestError, ValueError) as exc:
        logging.getLogger(__name__).warning("Serper search failed (%s)", type(exc).__name__)
        return []
    results = [{"title": i.get("title", ""), "url": i.get("link", ""), "snippet": i.get("snippet", ""),
                "date": i.get("date"), "position": i.get("position", 99), "label": label_source(i.get("link", ""))}
               for i in data.get("organic", []) if i.get("link") and not is_blocked(i["link"])]
    return rank_sources(results, prefer_recent=prefer_recent)


def normalize_url(url: str) -> str:
    parsed = urlparse(url or "")
    if not parsed.netloc:
        return ""
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path.rstrip('/')}"


def merge_results(batches: list[list[dict]]) -> list[dict]:
    seen: set[str] = set()
    merged: list[dict] = []
    for batch in batches:
        for item in batch:
            key = normalize_url(item.get("url", ""))
            if key and key not in seen:
                seen.add(key)
                merged.append(item)
    return merged
