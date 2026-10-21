"""
AI-powered Student Guidance Service.

Priority chain:
  1. **Local LLM via Ollama** — fast, private, no API key needed
  2. **Google Gemini API**     — cloud-based, needs free API key
  3. **Template fallback**     — always works, no dependencies

Whichever succeeds first is used.  Failures are logged and the next
provider is tried automatically.
"""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from app.core.config import settings
from app.services.recommendation import ScholarshipMatch, StudentProfile

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Prompt builder (shared by all providers)
# ---------------------------------------------------------------------------

def _build_prompt(
    profile: StudentProfile,
    question: str,
    top_matches: list[ScholarshipMatch],
    top_colleges: list | None = None,
) -> str:
    scholarship_block = ""
    for i, m in enumerate(top_matches[:5], 1):
        apply_str = f", Apply Link: {m.apply_link}" if m.apply_link else ""
        verified_str = "yes" if getattr(m, "is_verified", False) else "no"
        scholarship_block += (
            f"  {i}. {m.title} (Provider: {m.provider or 'N/A'}, "
            f"Amount: {m.amount or 'N/A'}, Deadline: {m.deadline or 'N/A'}"
            f"{apply_str}, "
            f"Match Score: {m.match_score}%, Status: {m.status}, "
            f"Verified: {verified_str})\n"
        )
    if not scholarship_block:
        scholarship_block = "  (No matching scholarships found in the database)\n"

    college_block = ""
    for i, c in enumerate((top_colleges or [])[:3], 1):
        name = getattr(c, "name", "?")
        city = getattr(c, "city", "") or ""
        state = getattr(c, "state", "") or ""
        courses = getattr(c, "courses_offered", "") or ""
        notes = getattr(c, "eligibility_notes", "") or ""
        lateral = getattr(c, "lateral_entry", False)
        website = getattr(c, "website", "") or ""
        site_str = f", Website: {website}" if website else ""
        college_block += (
            f"  {i}. {name} ({city}, {state}{site_str}) — Courses: {courses}; "
            f"Lateral entry: {'yes' if lateral else 'no'}; Notes: {notes[:300]}\n"
        )
    if not college_block:
        college_block = "  (No college entries retrieved for this question)\n"

    prompt = f"""You are a friendly and knowledgeable AI Student Guidance Counselor for an Indian scholarship & college portal.

## Evaluated Scholarships from Our Database
{scholarship_block}

## Relevant Colleges from Our Directory
{college_block}

## Student's Question
{question}

## Instructions
1. Answer the student's question directly, referencing the pre-evaluated scholarships and colleges above.
2. Provide actionable, step-by-step advice.
3. Mention specific deadlines, amounts, and official application links where relevant.
4. Crucial rule: Only scholarships with Status: 'eligible' may be recommended as schemes the student can apply for. Any scheme with Status 'potentially_eligible', 'not_eligible', or 'insufficient_verified_data' must NEVER be phrased as 'you can apply' or confirmed as an option. Clearly explain that more information or verified criteria are required before applying.
5. Schemes with 'Verified: no' take their criteria from the unverified portal directory. Whenever you mention such a scheme, you must include the caveat that its criteria are from the unverified portal directory and must be confirmed on the official portal, and you must not say 'you can apply' without that caveat.
6. Only recommend a college when its courses / notes support the student's path. Never recommend a college whose notes explicitly exclude them.
7. Be encouraging, practical, and specific to the Indian education system.
8. Keep the response concise but thorough (300-500 words).
9. Use simple language — the student may not be fluent in English.
10. Format the response with clear sections and bullet points.
"""
    return prompt


# ---------------------------------------------------------------------------
# Provider 1: Ollama (local LLM)
# ---------------------------------------------------------------------------

async def _call_ollama(prompt: str) -> Optional[str]:
    """Call a local Ollama instance. Returns None on any failure."""
    if not settings.ollama_enabled or not settings.ollama_base_url:
        return None

    url = f"{settings.ollama_base_url}/api/chat"
    payload = {
        "model": settings.ollama_model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "options": {
            "temperature": 0.7,
            "num_predict": 1024,
        },
    }

    try:
        async with httpx.AsyncClient(timeout=300.0) as client:
            resp = await client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
            content = data.get("message", {}).get("content", "")
            if content:
                logger.info("Ollama (%s) response received.", settings.ollama_model)
                return content
            return None
    except httpx.ConnectError:
        logger.warning("Ollama not reachable at %s — skipping.", settings.ollama_base_url)
        return None
    except Exception:
        logger.exception("Ollama call failed")
        return None


# ---------------------------------------------------------------------------
# Provider 2: Google Gemini
# ---------------------------------------------------------------------------

_gemini_client = None


def _get_gemini_client():
    global _gemini_client
    if _gemini_client is not None:
        return _gemini_client
    if not settings.gemini_api_key:
        return None
    try:
        from google import genai
        _gemini_client = genai.Client(api_key=settings.gemini_api_key)
        logger.info("Gemini client initialised.")
        return _gemini_client
    except Exception:
        logger.exception("Failed to initialise Gemini client")
        return None


async def _call_gemini(prompt: str) -> Optional[str]:
    """Call Google Gemini API. Returns None on any failure."""
    client = _get_gemini_client()
    if client is None:
        return None
    try:
        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
        )
        return response.text
    except Exception:
        logger.exception("Gemini API call failed")
        return None


# ---------------------------------------------------------------------------
# Provider 3: Template fallback
# ---------------------------------------------------------------------------

def _fallback_guidance(
    profile: StudentProfile,
    question: str,
    top_matches: list[ScholarshipMatch],
) -> str:
    """Generate a structured guidance response without any LLM."""

    eligible_matches = [m for m in top_matches if m.eligible]
    partial_matches = [m for m in top_matches if not m.eligible][:3]

    sections: list[str] = []

    # --- Header ---
    sections.append(
        f"## 🎓 Personalised Guidance for You\n\n"
        f"Hello! Based on your profile — **{profile.education_level}** student from "
        f"**{profile.state}**, **{profile.category}** category with "
        f"**{profile.marks_percent}%** marks — here is my guidance.\n"
    )

    # --- Scholarship recommendations ---
    if eligible_matches:
        sections.append("### ✅ Scholarships You're Eligible For\n")
        for m in eligible_matches:
            sections.append(
                f"- **{m.title}** ({m.provider or 'N/A'})\n"
                f"  - 💰 Amount: {m.amount or 'Not specified'}\n"
                f"  - 📅 Deadline: {m.deadline or 'Check portal'}\n"
                f"  - 📊 Match Score: {m.match_score}%\n"
                f"  - 🔗 Apply: {m.apply_link or 'Check official website'}\n"
            )
    else:
        sections.append(
            "### ⚠️ No Exact Matches Found\n\n"
            "Based on your current profile, we couldn't find a perfect match. "
            "This could change — check back when new scholarships are added, "
            "or update your profile details.\n"
        )

    if partial_matches:
        sections.append("\n### 🔄 Partial Matches (Some Criteria Differ)\n")
        for m in partial_matches:
            ineligible = [c for c in m.criteria if not c["eligible"]]
            reasons = "; ".join(c["reason"] for c in ineligible)
            sections.append(
                f"- **{m.title}** ({m.match_score}% match) — {reasons}\n"
            )

    # --- General advice ---
    sections.append("\n### 📋 General Advice\n")

    advice_by_level = {
        "diploma": [
            "Look into AICTE Pragati (for girls) and Saksham (for PWD) schemes.",
            "Apply on the National Scholarship Portal (scholarships.gov.in) — most central schemes are listed there.",
            "Check your state's post-matric scholarship portal for state-specific schemes.",
            "Keep your bonafide certificate, income certificate, and caste certificate ready.",
        ],
        "ug": [
            "Explore UGC fellowships and INSPIRE scholarships for science students.",
            "Many private companies offer CSR scholarships — check Buddy4Study and Vidyasaarathi.",
            "Start preparing for GATE/CAT/GRE early if you're considering post-graduation.",
            "Maintain above 60% to stay eligible for most government schemes.",
        ],
        "pg": [
            "Apply for UGC NET JRF for research funding.",
            "Check CSIR, ICMR, and DBT fellowships for science streams.",
            "State-level fellowships often have less competition — don't ignore them.",
            "Consider teaching assistantships at your institution.",
        ],
    }

    level_key = profile.education_level.lower()
    advice = advice_by_level.get(level_key, advice_by_level["diploma"])
    for tip in advice:
        sections.append(f"- {tip}\n")

    # --- Income-specific ---
    if profile.family_income and profile.family_income <= 250000:
        sections.append(
            "\n### 💡 Low-Income Specific Tip\n"
            "With a family income under ₹2.5 lakh, you qualify for most government "
            "fee-waiver and maintenance-allowance schemes. Make sure your income "
            "certificate is up to date (issued within the last year).\n"
        )

    # --- Answer the question ---
    sections.append(
        f"\n### 🗨️ Regarding Your Question\n"
        f"*\"{question}\"*\n\n"
        f"Based on your profile and the available data, I recommend focusing on "
        f"the eligible scholarships listed above. Apply to all of them — there is "
        f"no limit on applications, and casting a wider net increases your chances. "
        f"Prioritise scholarships with the earliest deadlines first.\n"
    )

    return "\n".join(sections)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

async def generate_guidance(
    profile: StudentProfile,
    question: str,
    top_matches: list[ScholarshipMatch],
    top_colleges: list | None = None,
) -> dict:
    """Generate AI-powered guidance using the first available provider.

    Priority: Ollama (local) → Gemini (cloud) → Template (fallback).

    Returns
    -------
    dict with keys: ``response`` (str), ``ai_powered`` (bool),
    ``provider`` (str — "ollama", "gemini", or "template").
    """
    prompt = _build_prompt(profile, question, top_matches, top_colleges)

    # --- 1. Try Ollama (local LLM) ---
    ollama_response = await _call_ollama(prompt)
    if ollama_response:
        return {
            "response": ollama_response,
            "ai_powered": True,
            "provider": f"ollama/{settings.ollama_model}",
        }

    # --- 2. Try Gemini (cloud) ---
    gemini_response = await _call_gemini(prompt)
    if gemini_response:
        return {
            "response": gemini_response,
            "ai_powered": True,
            "provider": "gemini/gemini-2.0-flash",
        }

    # --- 3. Template fallback ---
    return {
        "response": _fallback_guidance(profile, question, top_matches),
        "ai_powered": False,
        "provider": "template",
    }
