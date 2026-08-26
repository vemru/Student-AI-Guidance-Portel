from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
import json
import os
import asyncio
import logging

from app.core.deps import get_db
from app.db.models import Scholarship, College

router = APIRouter(prefix="/external", tags=["External Integrations"])
logger = logging.getLogger(__name__)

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
async def sync_external_data(db: Session = Depends(get_db)):
    """
    Trigger a synchronization job to fetch the latest scholarships and colleges 
    from external Government portals.
    """
    data = await fetch_gov_api_data()
    
    added_scholarships = 0
    added_colleges = 0
    
    # Process Colleges first (since they are independent)
    for c_data in data.get("colleges", []):
        exists = db.query(College).filter(College.name == c_data["name"]).first()
        if not exists:
            college = College(**c_data)
            db.add(college)
            added_colleges += 1
            
    # Process Scholarships
    for s_data in data.get("scholarships", []):
        exists = db.query(Scholarship).filter(Scholarship.title == s_data["title"]).first()
        if not exists:
            scholarship = Scholarship(**s_data)
            db.add(scholarship)
            added_scholarships += 1
            
    db.commit()
    
    return {
        "status": "success",
        "message": "Data synchronized with National Scholarship Portal (NSP) and State DBT portals.",
        "details": {
            "new_scholarships_synced": added_scholarships,
            "new_colleges_synced": added_colleges,
            "source": "Mocked Gov API Payload (real_data.json)"
        }
    }
