import json
import os
import re
import sys
import traceback

import httpx
from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.database import SessionLocal
from app.db.models import Scholarship

load_dotenv()


def _strip_html_tags(html: str) -> str:
    """Strips script blocks, style blocks, and all HTML tags from input."""
    clean = re.sub(r'<script[^>]*>.*?</script>', '', html, flags=re.DOTALL)
    clean = re.sub(r'<style[^>]*>.*?</style>', '', clean, flags=re.DOTALL)
    clean = re.sub(r'<[^>]+>', ' ', clean)
    clean = re.sub(r'\s+', ' ', clean)
    return clean.strip()


def execute_web_search(query: str) -> str:
    """Fetches DuckDuckGo HTML results and returns clean plain text."""
    print(f"Executing web search for: '{query}'...")
    try:
        headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
        response = httpx.get(
            f"https://html.duckduckgo.com/html/?q={query}",
            headers=headers,
            timeout=10.0,
        )
        response.raise_for_status()
        # Truncate to avoid LLM token limits
        text = _strip_html_tags(response.text)[:6000]
        print(f"Search returned {len(text)} characters.")
        print(f"Preview: {text[:300]}...")
        return text
    except Exception as e:
        print(f"Search failed: {e}")
        return "No search results available."


# Structured extraction schema

class ExtractedScholarship(BaseModel):
    title: str
    description: str
    state: str
    category: str
    amount: str


class ScholarshipExtraction(BaseModel):
    scholarships: list[ExtractedScholarship]


def extract_scholarships_via_llm(search_text: str) -> list[dict]:
    """Sends raw search text to OpenRouter and returns extracted scholarship dicts."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        print("Error: OPENROUTER_API_KEY environment variable is not set.")
        sys.exit(1)

    print("Sending search data to OpenRouter LLM for extraction...")

    # Initialized OpenAI client pointing to OpenRouter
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
        response = client.chat.completions.create(
            model="openrouter/free",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a JSON-only data extractor. Extract scholarships from the provided text "
                        "into a JSON object with a key 'scholarships' containing an array of objects. "
                        "Each object MUST have exact keys: 'title', 'description', 'state', 'category', 'amount'. "
                        "Output ONLY valid JSON, no markdown, no explanation."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
        )

        content = response.choices[0].message.content
        print(f"LLM raw output ({len(content)} chars): {content[:500]}...")

        # Strip markdown fences
        content = content.strip()
        if "```json" in content:
            content = content.split("```json", 1)[1].split("```", 1)[0]
        elif "```" in content:
            content = content.split("```", 1)[1].split("```", 1)[0]

        # Extract JSON object or array from output
        json_match = re.search(r'(\{.*\}|\[.*\])', content, re.DOTALL)
        if json_match:
            content = json_match.group(1)

        content = content.strip()
        data = json.loads(content)

        # Handle model wrapping list in a dict
        if isinstance(data, dict):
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
        traceback.print_exc()
        return []


def save_to_database(scholarships_data: list[dict]) -> None:
    """Maps extracted scholarship dicts to ORM objects and persists to the database."""
    if not scholarships_data:
        print("No scholarships to save.")
        return

    print(f"Saving {len(scholarships_data)} scholarships to the database...")
    db: Session = SessionLocal()
    added = 0

    try:
        for item in scholarships_data:
            title = item.get("title", "Unknown Scholarship")

            # Skip duplicates by title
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
                # Default fields not captured by LLM extraction
                education_level="UG",
                min_marks_percent=50.0,
                max_family_income=500000,
                pwd_only=False,
                is_active=True,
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


def main() -> None:
    search_query = "Latest engineering scholarships in India 2026"
    raw_text = execute_web_search(search_query)
    scholarships = extract_scholarships_via_llm(raw_text)
    save_to_database(scholarships)


if __name__ == "__main__":
    main()

