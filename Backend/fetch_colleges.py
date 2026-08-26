import httpx
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
import sys

# Import the database session and College model from the FastAPI app
from app.db.database import SessionLocal
from app.db.models import College

API_URL = "https://api.collegedb.in/colleges"  # Update with the exact endpoint if needed

def fetch_and_populate_colleges():
    # 1. Fetch data from the API
    print(f"Fetching data from {API_URL}...")
    try:
        # Using a timeout just in case the API is slow
        response = httpx.get(API_URL, timeout=10.0)
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPError as e:
        print(f"Error fetching data from API: {e}")
        # Note: Since api.collegedb.in currently returns 404, you could fallback to a raw github JSON URL here
        sys.exit(1)
    except Exception as e:
        print(f"Unexpected error: {e}")
        sys.exit(1)

    # Ensure data is a list of colleges
    colleges_data = data if isinstance(data, list) else data.get("colleges", [])
    
    if not colleges_data:
        print("No college data found in the API response.")
        sys.exit(1)

    print(f"Found {len(colleges_data)} colleges. Populating database...")
    
    # 2. Initialize database session
    db: Session = SessionLocal()
    
    added_count = 0
    skipped_count = 0

    try:
        # 3. Iterate and map fields
        for item in colleges_data:
            name = item.get("name")
            state = item.get("state")
            city = item.get("city")
            # The prompt mentioned a 'category' field in the API, we'll map it to 'courses_offered' 
            # in our current model schema, or you can add a 'category' column to the model if preferred.
            category = item.get("category", "")
            
            # Basic error handling: skip if essential data is missing
            if not name or not state or not city:
                print(f"Skipping record due to missing essential fields: {item}")
                skipped_count += 1
                continue
                
            # Check for duplicates based on name and city
            exists = db.query(College).filter(
                College.name == name,
                College.city == city
            ).first()
            
            if exists:
                print(f"Skipping duplicate: {name}")
                skipped_count += 1
                continue
                
            # Create the College record
            new_college = College(
                name=name,
                state=state,
                city=city,
                courses_offered=category, # Mapping the API's 'category' field here
                is_recognized=True
            )
            
            db.add(new_college)
            added_count += 1
            
        # 4. Commit all the new records
        db.commit()
        print(f"\nSuccess! Added {added_count} colleges. Skipped {skipped_count} duplicates/invalid records.")
        
    except IntegrityError as e:
        db.rollback()
        print(f"Database integrity error (e.g., duplicate unique key): {e}")
    except Exception as e:
        db.rollback()
        print(f"An error occurred during database operation: {e}")
    finally:
        # Always close the session!
        db.close()

if __name__ == "__main__":
    fetch_and_populate_colleges()
