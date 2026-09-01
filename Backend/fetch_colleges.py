import os
import sys

import httpx
from dotenv import load_dotenv
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import College

load_dotenv()

API_URL = "https://api.collegedb.in/colleges"
API_KEY = os.getenv("COLLEGEDB_API_KEY")


def fetch_and_populate_colleges() -> None:
    """Fetches college data from external API and inserts new records into the database."""
    print(f"Fetching data from {API_URL}...")
    headers = {"Authorization": f"Bearer {API_KEY}"} if API_KEY else {}
    try:
        response = httpx.get(API_URL, headers=headers, timeout=10.0)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPError as e:
        print(f"Error fetching data from API: {e}")
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)

    colleges_data = data if isinstance(data, list) else data.get("colleges", [])

    if not colleges_data:
        print("No college data found in the API response.")
        sys.exit(1)

    print(f"Found {len(colleges_data)} colleges. Populating database...")

    db: Session = SessionLocal()
    added_count = 0
    skipped_count = 0

    try:
        for item in colleges_data:
            name = item.get("name")
            state = item.get("state")
            city = item.get("city")
            # 'category' from API response mapped to 'courses_offered'
            category = item.get("category", "")

            if not name or not state or not city:
                print(f"Skipping record due to missing essential fields: {item}")
                skipped_count += 1
                continue

            # Deduplication by name + city
            exists = db.query(College).filter(
                College.name == name,
                College.city == city,
            ).first()

            if exists:
                print(f"Skipping duplicate: {name}")
                skipped_count += 1
                continue

            db.add(College(
                name=name,
                state=state,
                city=city,
                courses_offered=category,
                is_recognized=True,
            ))
            added_count += 1

        db.commit()
        print(f"\nSuccess! Added {added_count} colleges. Skipped {skipped_count} duplicates/invalid records.")

    except IntegrityError as e:
        db.rollback()
        print(f"Database integrity error: {e}")
    except Exception as e:
        db.rollback()
        print(f"Database error: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    fetch_and_populate_colleges()

