import os
import sys
import json
import re
import httpx
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from openai import OpenAI
from pydantic import BaseModel
from dotenv import load_dotenv

# Load .env so OPENROUTER_API_KEY is available
load_dotenv()

# Import database session and Scholarship model
from app.db.database import SessionLocal
from app.db.models import Scholarship

def _strip_html_tags(html: str) -> str:
    """Remove HTML tags and return clean text."""
    clean = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
    clean = re.sub(r'<style[^>]*>.*?</style>', '', clean, flags=re.DOTALL)
    clean = re.sub(r'<[^>]+>', ' ', clean)
    clean = re.sub(r'\s+', ' ', clean)
    return clean.strip()

def execute_web_search(query: str) -> str:
    """
    Executes a web search.
    Note: Since MCP tools (like the agent's web search) aren't directly available 
    as Python libraries inside the backend runtime, we use a simple DuckDuckGo HTML 
    search approach here, or you can plug in an API like Serper/Tavily.
    """
    print(f"Executing web search for: '{query}'...")
    try:
        # Simple fetch to DDG HTML (in a real production app, use Tavily/SerpAPI)
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        response = httpx.get(f"https://html.duckduckgo.com/html/?q={query}", headers=headers, timeout=10.0)
        response.raise_for_status()
        
        # Strip HTML tags and return clean text for the LLM
        text = _strip_html_tags(response.text)[:6000]  # truncate to avoid token limits
        print(f"Search returned {len(text)} characters of clean text.")
        print(f"Preview: {text[:300]}...")
        return text
    except Exception as e:
        print(f"Search failed: {e}")
        return "No search results available."

# Define the expected JSON structure using Pydantic for structured outputs
class ExtractedScholarship(BaseModel):
    title: str
    description: str
    state: str
    category: str
    amount: str

class ScholarshipExtraction(BaseModel):
    scholarships: list[ExtractedScholarship]

def extract_scholarships_via_llm(search_text: str) -> list[dict]:
    """
    Sends the raw search text to OpenRouter using the official openai library
    and forces a strict JSON response.
    """
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("Error: OPENROUTER_API_KEY environment variable is not set.")
        sys.exit(1)

    print("Sending search data to OpenRouter LLM for extraction...")
    
    # Initialize the OpenAI client pointing to OpenRouter
    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
    )
    
    prompt = f"""
    You are an expert data extractor. I will provide you with raw search results.
    Your task is to extract all engineering scholarships mentioned in the text.
    
    RAW TEXT:
    {search_text}
    """
    
    try:
        # Using the openrouter/free router — auto-selects from available free models
        response = client.chat.completions.create(
            model="openrouter/free",
            messages=[
                {
                    "role": "system",
                    "content": "You are a JSON-only data extractor. Extract scholarships from the provided text into a JSON object with a key 'scholarships' containing an array of objects. Each object MUST have exact keys: 'title', 'description', 'state', 'category', 'amount'. Output ONLY valid JSON, no markdown, no explanation."
                },
                {
                    "role": "user", 
                    "content": prompt
                }
            ],
        )
        
        content = response.choices[0].message.content
        print(f"LLM raw output ({len(content)} chars): {content[:500]}...")
        
        # Clean up: strip markdown fences, find JSON in the output
        content = content.strip()
        # Remove markdown code fences
        if "```json" in content:
            content = content.split("```json", 1)[1]
            content = content.split("```", 1)[0]
        elif "```" in content:
            content = content.split("```", 1)[1]
            content = content.split("```", 1)[0]
        
        # Try to find JSON object or array in the output
        json_match = re.search(r'(\{.*\}|\[.*\])', content, re.DOTALL)
        if json_match:
            content = json_match.group(1)
        
        content = content.strip()
            
        data = json.loads(content)
        
        # Handle cases where model wraps the array in an object
        if isinstance(data, dict):
            # Try to find the list
            for key, val in data.items():
                if isinstance(val, list):
                    print(f"Extracted {len(val)} scholarships from key '{key}'")
                    return val
            print(f"WARNING: Got dict but no list found. Keys: {list(data.keys())}")
            return []
            
        return data if isinstance(data, list) else []
        
    except json.JSONDecodeError as e:
        print(f"Failed to parse LLM output as JSON: {e}")
        print(f"Raw Output: {content}")
        return []
    except Exception as e:
        print(f"OpenRouter API error: {e}")
        import traceback
        traceback.print_exc()
        return []

def save_to_database(scholarships_data: list[dict]):
    """
    Maps the JSON data to the Scholarship model and saves to the database.
    """
    if not scholarships_data:
        print("No scholarships to save.")
        return

    print(f"Saving {len(scholarships_data)} scholarships to the database...")
    db: Session = SessionLocal()
    added = 0
    
    try:
        for item in scholarships_data:
            # Map fields safely
            title = item.get("title", "Unknown Scholarship")
            
            # Check for duplicates
            exists = db.query(Scholarship).filter(Scholarship.title == title).first()
            if exists:
                print(f" Skipping duplicate: {title}")
                continue
                
            new_scholarship = Scholarship(
                title=title,
                description=item.get("description", ""),
                state=item.get("state", "All India"),
                category=item.get("category", "All"),
                amount=item.get("amount", "Not specified"),
                # Provide defaults for required fields not generated by LLM
                education_level="UG", 
                min_marks_percent=50.0,
                max_family_income=500000,
                pwd_only=False,
                is_active=True
            )
            db.add(new_scholarship)
            added += 1
            
        db.commit()
        print(f"Successfully added {added} new scholarships!")
        
    except IntegrityError as e:
        db.rollback()
        print(f"Database integrity error: {e}")
    except Exception as e:
        db.rollback()
        print(f"Database error: {e}")
    finally:
        db.close()

def main():
    # 1. Execute web search
    search_query = "Latest engineering scholarships in India 2026"
    raw_text = execute_web_search(search_query)
    
    # 2. Extract JSON using OpenRouter
    scholarships = extract_scholarships_via_llm(raw_text)
    
    # 3. Save to PostgreSQL
    save_to_database(scholarships)

if __name__ == "__main__":
    main()
