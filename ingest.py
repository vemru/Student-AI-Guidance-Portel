import argparse
import hashlib
import os
import re
import sys
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser
import httpx
import trafilatura
import yaml

import app.llm as llm
import app.store as store

USER_AGENT = "StudentGuidanceBot/1.0 (+http://localhost/counselor)"
ROBOTS_CACHE: dict[str, RobotFileParser] = {}


def is_allowed_by_robots(url: str) -> bool:
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    if base not in ROBOTS_CACHE:
        rp = RobotFileParser()
        rp.set_url(f"{base}/robots.txt")
        try:
            resp = httpx.get(f"{base}/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=5.0)
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
            else:
                rp.allow_all = True
        except Exception:
            rp.allow_all = True
        ROBOTS_CACHE[base] = rp
    return ROBOTS_CACHE[base].can_fetch(USER_AGENT, url)


def fetch_text_and_title(url: str) -> tuple[str, str]:
    resp = httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=15.0, follow_redirects=True)
    resp.raise_for_status()
    html = resp.text
    title_match = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = title_match.group(1).strip() if title_match else url
    title = re.sub(r"\s+", " ", title)
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    return text.strip(), title


def chunk_text(text: str, header: str, chunk_words: int = 350, overlap: int = 40) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks = []
    i = 0
    step = max(1, chunk_words - overlap)
    while i < len(words):
        chunk_slice = words[i : i + chunk_words]
        chunk_body = " ".join(chunk_slice)
        chunks.append(f"{header}\n\n{chunk_body}")
        if i + chunk_words >= len(words):
            break
        i += step
    return chunks


def index_source(s: dict, text: str, title: str, chash: str) -> int:
    sid = s.get("id", "unknown")
    url = s.get("url", "")
    header = f"{title} · {s.get('country', 'global')} · {s.get('topic', 'general')}"
    chunks = chunk_text(text, header)
    if not chunks:
        return 0

    ids = [f"{sid}_{idx}" for idx in range(len(chunks))]
    metadata = {
            "source_id": sid,
            "source_url": url,
            "title": title[:200],
            "source_type": "official",
            "country": str(s.get("country", "global")),
            "region": str(s.get("region", s.get("country", "global"))),
            "publisher": str(s.get("publisher", "")),
            "current_url": str(s.get("current_url", "")),
            "topic": str(s.get("topic", "general")),
            "level": str(s.get("level", "any")),
            "language": "en",
            "published_at": 0,
            "fetched_at": int(time.time()),
            "retrieved_on": date.today().isoformat(),
            "ttl_days": int(s.get("ttl_days", 30)),
            "content_hash": chash,
            "embed_model": llm.EMBED_MODEL,
    }

    embeddings = []
    for b in range(0, len(chunks), 16):
        embeddings.extend(llm.embed(chunks[b : b + 16]))

    store.replace_chunks(ids, chunks, embeddings, [metadata] * len(chunks), url=url)
    return len(chunks)


def run(check_only: bool = False, only_id: str | None = None) -> None:
    with open("config/sources.yaml", "r", encoding="utf-8") as f:
        sources = yaml.safe_load(f) or []

    if only_id:
        sources = [s for s in sources if s.get("id") == only_id]
        if not sources:
            print(f"No source found matching id '{only_id}'")
            return

    total = len(sources)
    fetched_count, added_chunks, skipped_count, fail_count = 0, 0, 0, 0

    print(f"Processing {total} source(s) (check_only={check_only})...")
    for s in sources:
        sid, url = s.get("id", "unknown"), s.get("url")
        if not url:
            continue
        time.sleep(1.0)
        try:
            if not is_allowed_by_robots(url):
                print(f"[{sid}] Skipped: disallow by robots.txt ({url})")
                fail_count += 1
                continue

            text, title = fetch_text_and_title(url)
            length = len(text)
            if check_only:
                status = "OK" if length >= 100 else "LOW TEXT (<100 chars - check if JS-rendered)"
                print(f"[{sid}] {length} chars extracted | {status} | {url}")
                continue

            if length < 100:
                print(f"[{sid}] Warning: Only {length} characters extracted. Skipping indexing.")
                fail_count += 1
                continue

            chash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            freshness = {"fetched_at": int(time.time()), "retrieved_on": date.today().isoformat(),
                         "ttl_days": int(s.get("ttl_days", 30))}
            if store.refresh_unchanged_source(url, sid, chash, llm.EMBED_MODEL, freshness):
                print(f"[{sid}] Content unchanged, updated last checked date.")
                skipped_count += 1
                continue

            chunk_cnt = index_source(s, text, title, chash)
            added_chunks += chunk_cnt
            fetched_count += 1
            print(f"[{sid}] Indexed {chunk_cnt} chunks from {url}")

        except Exception as e:
            print(f"[{sid}] Failed: {str(e)} ({url})")
            fail_count += 1

    print("\n--- Summary ---")
    print(f"Sources checked: {total}")
    if not check_only:
        print(f"Sources indexed: {fetched_count}")
        print(f"Chunks added: {added_chunks}")
        print(f"Sources skipped (hash unchanged): {skipped_count}")
        print(f"Failures / Warnings: {fail_count}")
        print(f"Total chunks in database: {store.count_chunks()}")


LIBRARY_FILE = "config/verified_facts.yaml"


def load_library(path: str = LIBRARY_FILE) -> list[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return [e for e in (yaml.safe_load(f) or [])
                if isinstance(e, dict) and e.get("id") and e.get("text") and e.get("url")]


def ingest_library(entries: list[dict]) -> int:
    ids, bodies, metadatas = [], [], []
    now = int(time.time())
    for e in entries:
        header = f"{e.get('title', e['id'])} · {e.get('country', 'global')} · {e.get('topic', 'general')}"
        body = f"{header}\n\n{e['text'].strip()}"
        ids.append(f"lib_{e['id']}")
        bodies.append(body)
        metadatas.append({
            "source_id": e["id"], "source_url": e["url"], "title": e.get("title", e["id"])[:200],
            "source_type": "library", "country": str(e.get("country", "global")),
            "topic": str(e.get("topic", "general")), "level": str(e.get("level", "any")),
            "language": "en", "published_at": 0, "fetched_at": now,
            "verified_on": str(e.get("checked") or ""), "ttl_days": int(e.get("ttl_days", 30)),
            "content_hash": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            "embed_model": llm.EMBED_MODEL,
        })
    store.replace_chunks(ids, bodies, llm.embed(bodies), metadatas)
    return len(entries)


@contextmanager
def index_writer():
    index = Path(store.INDEX_DIR)
    index.mkdir(parents=True, exist_ok=True)
    # The operating system releases the lock even if ingestion is interrupted.
    with (index / "ingest.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("An ingest command is already writing to the index.") from None
        yield


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest sources into ChromaDB")
    parser.add_argument("--check", action="store_true", help="Check extraction without indexing")
    parser.add_argument("--only", type=str, default=None, help="Process only source with this id")
    parser.add_argument("--library", action="store_true", help="Ingest config/verified_facts.yaml only")
    args = parser.parse_args()
    if args.check and not args.library:
        run(check_only=True, only_id=args.only)
    else:
        with index_writer():
            if args.library:
                print(f"Library entries indexed: {ingest_library(load_library())}")
                print(f"Total chunks in database: {store.count_chunks()}")
            else:
                run(only_id=args.only)
