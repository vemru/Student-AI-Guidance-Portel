from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
import asyncio
import datetime as dt
import json
import logging
import os

from app.core.deps import get_current_admin_user, get_db
from app.db.models import Scholarship, College, User

router = APIRouter(prefix="/external", tags=["External Integrations"])
logger = logging.getLogger(__name__)

# Cosine above this => near-duplicate. Measure on real data; 0.92 is a start.
DEDUP_THRESHOLD = 0.92

async def fetch_gov_api_data():
    """
    Simulates fetching data from Government APIs (NSP, Digital Gujarat, MahaDBT).
    In reality, these portals block scraping and do not offer public APIs, 
    so this loads a static JSON payload simulating a standardized Gov API response.
    """
    logger.info("Connecting to National Scholarship Portal (NSP) API...")
    await asyncio.sleep(1.5)  # Simulate network latency
    
    # Path to our mock external data payload
    file_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "real_data.json")
    
    try:
        with open(file_path, "r") as f:
            data = json.load(f)
            logger.info("Successfully fetched %d records from external sources.", len(data.get("scholarships", [])))
            return data
    except Exception as e:
        logger.error(f"Failed to fetch external data: {e}")
        return {"scholarships": [], "colleges": []}

@router.post("/sync")
async def sync_external_data(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_admin_user),
):
    """
    Trigger a synchronization job to fetch the latest scholarships and colleges
    from external Government portals.

    Dedup policy (decision: quarantine, not silent skip):
    - exact title/name match -> skip (unchanged)
    - cosine > 0.92 vs an existing row -> scholarships are inserted with
      ``is_active=False`` for admin review; colleges (no active flag) are
      skipped and counted. Without embeddings (no key/quota) falls back to
      exact-match only.
    """
    from app.core.config import settings
    from app.services import embeddings as emb

    data = await fetch_gov_api_data()

    added_scholarships = 0
    added_colleges = 0
    quarantined_scholarships = 0
    duplicate_colleges_skipped = 0

    # Pre-embed incoming payloads in one batch each (quota-friendly).
    incoming_s = data.get("scholarships", [])
    incoming_c = data.get("colleges", [])
    s_texts = [
        emb.build_scholarship_text(
            {"title": s.get("title", ""), "provider": s.get("provider", ""),
             "description": s.get("description", ""), "education_level": s.get("education_level", ""),
             "state": s.get("state", ""), "category": s.get("category", "")}
        )
        for s in incoming_s
    ]
    try:
        s_vecs = await asyncio.to_thread(emb.embed_documents, s_texts) if s_texts else []
    except Exception:  # noqa: BLE001
        s_vecs = None

    existing_s = db.query(Scholarship).all()
    existing_vecs = [
        (s.embedding, s) for s in existing_s
        if getattr(s, "embedding", None) and len(s.embedding) == settings.embed_dim
    ]

    def _max_sim(vec) -> float:
        best = 0.0
        for ev, _ in existing_vecs:
            best = max(best, emb.cosine_similarity(vec, ev))
        return best

    # Process Colleges first (since they are independent)
    for c_data in incoming_c:
        exists = db.query(College).filter(College.name == c_data["name"]).first()
        if exists:
            continue
        # Near-dup check for colleges via text similarity when possible.
        try:
            cands = db.query(College).limit(200).all()
            c_text = emb.build_college_text(
                {"name": c_data.get("name", ""), "courses_offered": c_data.get("courses_offered", ""),
                 "city": c_data.get("city", ""), "state": c_data.get("state", ""),
                 "eligibility_notes": c_data.get("eligibility_notes", ""),
                 "entrance_exams": c_data.get("entrance_exams", "")}
            )
            c_vec = (await asyncio.to_thread(emb.embed_query, c_text)) if c_text.strip() else None
            if c_vec:
                best = max(
                    (emb.cosine_similarity(c_vec, c.embedding) for c in cands
                     if getattr(c, "embedding", None) and len(c.embedding) == settings.embed_dim),
                    default=0.0,
                )
                if best > DEDUP_THRESHOLD:
                    duplicate_colleges_skipped += 1
                    logger.info("College near-duplicate skipped: %s (sim=%.3f)", c_data["name"], best)
                    continue
        except Exception:  # noqa: BLE001
            pass
        college = College(**c_data)
        db.add(college)
        added_colleges += 1

    # Process Scholarships
    for idx, s_data in enumerate(incoming_s):
        exists = db.query(Scholarship).filter(Scholarship.title == s_data["title"]).first()
        if exists:
            continue
        vec = (s_vecs[idx] if s_vecs and idx < len(s_vecs) else None)
        is_dup = bool(vec) and _max_sim(vec) > DEDUP_THRESHOLD
        scholarship = Scholarship(**s_data)
        if is_dup:
            # Quarantine for admin review instead of silent skip.
            scholarship.is_active = False
            quarantined_scholarships += 1
            logger.info("Scholarship quarantined as near-duplicate: %s", s_data.get("title"))
        else:
            added_scholarships += 1
        if vec:
            scholarship.embedding = vec
            scholarship.embedding_updated_at = dt.datetime.now(dt.timezone.utc)
        db.add(scholarship)
        if vec:
            existing_vecs.append((vec, scholarship))

    db.commit()

    return {
        "status": "success",
        "message": "Data synchronized with National Scholarship Portal (NSP) and State DBT portals.",
        "details": {
            "new_scholarships_synced": added_scholarships,
            "new_colleges_synced": added_colleges,
            "quarantined_scholarships": quarantined_scholarships,
            "duplicate_colleges_skipped": duplicate_colleges_skipped,
            "source": "Mocked Gov API Payload (real_data.json)"
        }
    }
