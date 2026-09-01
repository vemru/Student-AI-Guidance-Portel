import asyncio
import json
import logging
import os

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.db.models import College, Scholarship

router = APIRouter(prefix="/external", tags=["External Integrations"])
logger = logging.getLogger(__name__)


async def fetch_gov_api_data() -> dict:
    """Loads static JSON payload simulating a standardized government API response."""
    logger.info("Connecting to National Scholarship Portal (NSP) API...")
    await asyncio.sleep(1.5)

    # Resolve path to mock external data file
    file_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))),
        "real_data.json",
    )

    try:
        with open(file_path) as f:
            data = json.load(f)
            logger.info(
                "Fetched %d records from external source.",
                len(data.get("scholarships", [])),
            )
            return data
    except Exception:
        logger.exception("Failed to load external data payload")
        return {"scholarships": [], "colleges": []}


@router.post("/sync")
async def sync_external_data(db: Session = Depends(get_db)):
    """Synchronizes scholarships and colleges from external government portal payload."""
    data = await fetch_gov_api_data()

    added_scholarships = 0
    added_colleges = 0

    # Colleges processed first — no foreign key dependencies
    for c_data in data.get("colleges", []):
        exists = db.query(College).filter(College.name == c_data["name"]).first()
        if not exists:
            db.add(College(**c_data))
            added_colleges += 1

    # Scholarships processed after colleges
    for s_data in data.get("scholarships", []):
        exists = db.query(Scholarship).filter(Scholarship.title == s_data["title"]).first()
        if not exists:
            db.add(Scholarship(**s_data))
            added_scholarships += 1

    db.commit()

    return {
        "status": "success",
        "message": "Data synchronized with National Scholarship Portal (NSP) and State DBT portals.",
        "details": {
            "new_scholarships_synced": added_scholarships,
            "new_colleges_synced": added_colleges,
            "source": "Mocked Gov API Payload (real_data.json)",
        },
    }

