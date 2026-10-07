"""Backfill embeddings for scholarships + colleges.

Usage:
    python scripts/backfill_embeddings.py [--limit N] [--force]

- Batches 32 texts per OpenRouter call (saves quota).
- Skips rows that already have an embedding unless --force.
- Free tier is 50 requests/day: 15 scholarships + 25 colleges = ~2 calls.
"""

from __future__ import annotations

import argparse
import datetime as dt
import sys

sys.path.insert(0, ".")

from app.db.database import SessionLocal  # noqa: E402
from app.db import models  # noqa: E402
from app.services import embeddings as emb  # noqa: E402

BATCH = 32


def backfill(limit: int | None = None, force: bool = False) -> dict:
    db = SessionLocal()
    stats = {"scholarships": 0, "colleges": 0, "skipped": 0, "api_calls": 0}
    try:
        # --- Scholarships ---
        q = db.query(models.Scholarship)
        if not force:
            q = q.filter(models.Scholarship.embedding.is_(None))
        if limit:
            q = q.limit(limit)
        rows = q.all()
        texts = [emb.build_scholarship_text(s) for s in rows]
        texts = [t for t in texts if t.strip()]
        for i in range(0, len(texts), BATCH):
            chunk_rows = rows[i : i + BATCH]
            chunk_texts = [emb.build_scholarship_text(s) for s in chunk_rows]
            vecs = emb.embed_documents([t for t in chunk_texts if t.strip()])
            stats["api_calls"] += 1
            if not vecs:
                print("embed API returned None — stopping (quota? key?)")
                break
            now = dt.datetime.now(dt.timezone.utc)
            vi = 0
            for s in chunk_rows:
                if not emb.build_scholarship_text(s).strip():
                    stats["skipped"] += 1
                    continue
                s.embedding = vecs[vi]
                s.embedding_updated_at = now
                vi += 1
                stats["scholarships"] += 1
            db.commit()

        # --- Colleges ---
        q = db.query(models.College)
        if not force:
            q = q.filter(models.College.embedding.is_(None))
        if limit:
            q = q.limit(limit)
        rows = q.all()
        for i in range(0, len(rows), BATCH):
            chunk_rows = rows[i : i + BATCH]
            chunk_texts = [emb.build_college_text(c) for c in chunk_rows]
            if not any(t.strip() for t in chunk_texts):
                stats["skipped"] += len(chunk_rows)
                continue
            vecs = emb.embed_documents(chunk_texts)
            stats["api_calls"] += 1
            if not vecs:
                print("embed API returned None — stopping")
                break
            now = dt.datetime.now(dt.timezone.utc)
            for c, v in zip(chunk_rows, vecs):
                c.embedding = v
                c.embedding_updated_at = now
                stats["colleges"] += 1
            db.commit()
    finally:
        db.close()
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    print(backfill(limit=args.limit, force=args.force))
