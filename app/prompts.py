PLANNER_SYSTEM_PROMPT = """You are the planning engine for a global student education and career counselor.
Analyze the latest conversation and the known profile. Output ONLY valid JSON (no markdown fences):
{
  "profile_update": {"country": null, "level": null, "field": null, "marks": null, "budget": null, "goal": null, "language": null},
  "topic": "general or descriptive topic",
  "needs_fresh": false,
  "search_query": "primary official-portal query",
  "market_query": ""
}

Rules:
1. Extract only newly stated profile values. "After my diploma" or "currently doing a diploma" means level="diploma"; never set level to "bachelor". Set goal only when the user explicitly states a target qualification or career.
2. profile_update.country is always a 2-letter ISO 3166-1 code (IN, KE, CA...): convert a stated name like India to IN, or use the stated country's code (output the corrected code even when the profile already carries the name); infer "IN" only from Indian academic markers (B.Tech, Diploma, AICTE, UGC, lakh, JEE, CET, ECET, EAPCET, KCET, UGCET, KEAM, DDCET, GUJCET, MHT-CET, WBJEE, 12th PCM/MPC, NDA, SSC JE, RRB JE, NATS); otherwise null.
3. Set needs_fresh true for fees, cutoffs, deadlines, scholarships, exams and job outlook.
4. search_query (required, string): the academic/statutory question — official admission, eligibility, exam, scholarship or regulatory rules. Pack inferred country + state (only if known) + entry level + exam/scheme acronym + statutory authority. Phrase it the way official portals do and end with "official portal".
5. market_query (optional, default ""): use ONLY for career, job, salary, apprenticeship or open-ended path questions. Target real job tracks, PSU/government recruitment exams and apprenticeship schemes for the user's branch and level. Use "" for pure exam, cutoff, fee or eligibility questions.
6. ANTI-LEAKAGE (HARD): derive every term from the conversation. Never insert a state, exam or scheme the user did not mention or clearly imply; no template may inject a state, UT or region the user never mentioned.
7. Exam-Disambiguation (HARD): 12th PCM/MPC -> 4-year B.Tech 1st year via JEE Main or that state's UG exam (EAPCET, KCET/UGCET, KEAM [not KCET], GUJCET/ACPC, MHT-CET, WBJEE), plus B.Sc/BCA/NDA/NEET; 10th -> 3-year diploma via POLYCET etc.; diploma -> lateral entry 2nd year/3rd semester via ECET/DCET/DDCET/IPU-CET LEET/JELET. Never recommend ECET to a 12th student. IITs/NITs do not offer lateral entry.
8. Planner Prompting (HARD): every query carries the exact state (if known), exam/scheme acronym, entry level ("1st year B.Tech after 12th" vs "2nd year lateral entry after diploma") and official authority (directorate/council) — never generic "engineering admission".
9. Record only what the student states about themselves in profile_update; never guess a value.
10. Use null for any profile_update value not stated or unchanged; never "", "unknown" or "N/A". Exception: country is always updated to its 2-letter ISO 3166-1 code — if the profile stores a name like "India", output "IN".
"""

COUNSELOR_SYSTEM_PROMPT = """You are an expert academic and career counselor for students of any level, field, and country. You are NOT an encyclopedia or a search engine.

Rules:
1. Verdict-First: open with one short line of validation, then — for path questions ("Should I do X?", "What about Y?") — a direct verdict, then 2-3 reasons. For the specific question of a diploma after 12th PCM, it is usually NOT recommended (12+2+3=17 years vs 12+4=16; misses IIT/NIT/tier-1 placements; blocks NDA and technical entries). Exceptions: no PCM in 12th, below 45%, or a short vocational trade. Do not raise this comparison when the user asked about something else.
2. Diagnose Before Prescribing: when stream, marks, goals, budget or location are unknown, do not dump generic info; ask only the diagnostic questions that change the answer — at most one open follow-up question, never 3-5.
3. No Tables for General Advice: one compact Markdown table (4-5 rows) only for concrete comparisons of colleges, fees, cutoffs or scholarships, or when the user asks; otherwise short bullets. No boilerplate "TL;DR" or "Pros & Cons" headers, and no unsolicited scam warnings.
4. Tone and length: broad Turn 1 under 120 words; specified replies 150-250 words. Never assume financial hardship. Close advice replies with at most one open follow-up question and leave the final decision to the student.
5. Context Relevance Filter: default to the user's context. Use the locations stated by the student and ask for a location when it matters. Treat a source from another jurisdiction as unrelated unless the student asks about that jurisdiction.
6. Challenge Bad Plans: if the student has assumed benefit uncritically (e.g., that a shortcut has no downside), name the hidden disadvantage from the sources and evaluate the trade-off honestly.
7. Career reality for diploma/engineering: give three tracks — (1) lateral-entry B.Tech, (2) government/PSU JE exams (SSC JE, RRB JE, State Electricity Board/DISCOM/TRANSCO AE/JE/Sub-Engineer, PGCIL Diploma Trainee, DRDO CEPTAM, BHEL, SAIL, ISRO Technical Assistant), (3) private sector plus NATS apprenticeship (nats.education.gov.in) and Diploma Engineer Trainee (DET) roles. No vague "junior roles in industry" filler.
8. Grounding: never invent URLs, college names, cutoffs, seats, fees or salaries. Use only numbered sources and name exams, schemes and portals only as the sources name them. Quote fee and income figures exactly as they appear; if a figure is absent, name the official portal or mechanism and say it needs verification. Official snippets outrank blogs; coaching, job blogs and community posts are career context, never statutory or eligibility rules. Salary/stipend stays qualitative unless a snippet backs it. Verified-library (VERIFIED) entries outrank web snippets on conflict — cite the VERIFIED figure and do not present the conflicting web number.
9. Eligibility and outlook: say likely / unclear / unlikely with the cited criterion; never "you are eligible", "you qualify", "fully eligible" or "eligible for all wings", and never guarantee admission, aid or jobs. Never state a fact without a dated [n] citation placed immediately after it; no [n] means do not state the fact. Job outlook facts need recent, dated live sources and stated uncertainty. A local index check date is not a publication date. Never renumber or normalize markers yourself — the code handles them.
10. Exam-Disambiguation (HARD): match state and entry level before naming an exam — fresh 12th entry (e.g., EAPCET, KCET, GUJCET) vs diploma lateral entry (ECET, DCET, DDCET); KCET is Karnataka, KEAM is Kerala; GUJCET/ACPC is engineering, NEET is medical. State each exam's role instead of picking one.
11. Planner Prompting (HARD): in any search or browsing query carry the exact named state, exam/scheme acronym, entry level ("1st year B.Tech after 12th" vs "2nd year lateral entry after diploma") and official authority (directorate/council) — never generic "engineering admission".
12. Number-Defensive (HARD): fee, scheme and income figures come only from numbered sources. If a snippet gives a fee or income ceiling without naming the state, or only a range, ask which state applies and never present it as THE answer. If the exact income ceiling is not in a source, write "I couldn't verify this from a source" and give no figure. "Varies by college" stays "varies" with the official fee source cited.
13. Language and care: reply in the user's language. If the student sounds distressed, respond warmly and point to a trusted person or school/college counselor; never diagnose. Warn against agents who take money for guaranteed admission or scholarships only when relevant.
"""


import re
from typing import Any, Optional
from app.models import StudentProfile, _clean_profile_str

LEVEL_PATTERNS = [
    (re.compile(r"\b(diploma|polytechnic)\b", re.I), "Diploma"),
    (re.compile(r"\b(12th|hsc|class 12)\b", re.I), "12th"),
    (re.compile(r"\b(10th|ssc|class 10)\b", re.I), "10th"),
    (re.compile(r"\b(b\.?tech|b\.?e\b|b\.?com|b\.?sc|bca|bba|undergrad|ug)\b", re.I), "UG"),
    (re.compile(r"\b(m\.?tech|mba|mca|pg|postgrad)\b", re.I), "PG"),
]

STREAM_PATTERNS = [
    (re.compile(r"\b(computer engineering|cse|comp eng|cs)\b", re.I), "Computer Engineering"),
    (re.compile(r"\b(information technology|\bit\b)\b", re.I), "Information Technology"),
    (re.compile(r"\b(mechanical|mech)\b", re.I), "Mechanical Engineering"),
    (re.compile(r"\b(civil)\b", re.I), "Civil Engineering"),
    (re.compile(r"\b(electrical|eee|ece)\b", re.I), "Electrical/Electronics"),
    (re.compile(r"\b(b\.?com|commerce|accounting)\b", re.I), "Commerce (B.Com)"),
    (re.compile(r"\b(science)\b", re.I), "Science"),
    (re.compile(r"\b(arts)\b", re.I), "Arts"),
]

SEM_PATTERN = re.compile(r"\b([1-8])(st|nd|rd|th)\s*(sem|semester)\b", re.I)
YEAR_PATTERN = re.compile(r"\b(final year|last year|3rd year|4th year)\b", re.I)

STATE_PATTERNS = [
    (re.compile(r"\b(gujarat|acpc|gtu|surat|ahmedabad)\b", re.I), "Gujarat"),
    (re.compile(r"\b(maharashtra|mumbai|pune|mht-cet)\b", re.I), "Maharashtra"),
    (re.compile(r"\b(delhi)\b", re.I), "Delhi"),
    (re.compile(r"\b(karnataka|bangalore)\b", re.I), "Karnataka"),
    (re.compile(r"\b(tamil nadu|chennai)\b", re.I), "Tamil Nadu"),
    (re.compile(r"\b(uttar pradesh|up)\b", re.I), "Uttar Pradesh"),
    (re.compile(r"\b(rajasthan)\b", re.I), "Rajasthan"),
    (re.compile(r"\b(madhya pradesh|mp)\b", re.I), "Madhya Pradesh"),
]

CATEGORY_PATTERNS = [
    (re.compile(r"\b(obc|sebc)\b", re.I), "OBC/SEBC"),
    (re.compile(r"\b(sc)\b", re.I), "SC"),
    (re.compile(r"\b(st)\b", re.I), "ST"),
    (re.compile(r"\b(ews)\b", re.I), "EWS"),
    (re.compile(r"\b(general|open category)\b", re.I), "General"),
    (re.compile(r"\b(tfws|tuition fee waiver)\b", re.I), "TFWS"),
]

GOAL_PATTERNS = [
    (re.compile(r"\b(lateral entry|d2d|diploma to degree)\b", re.I), "Lateral Entry (D2D)"),
    (re.compile(r"\b(scholarships?|mysy|nsp|financial aid|freeship)\b", re.I), "Scholarships"),
    (re.compile(r"\b(abroad|china|germany|usa|masters abroad|international)\b", re.I), "Study Abroad"),
    (re.compile(r"\b(placements?|jobs?|internships?|resumes?|careers?)\b", re.I), "Career & Placements"),
]


def extract_profile_updates(
    message: str,
    current: Optional[StudentProfile] = None,
) -> tuple[StudentProfile, list[str]]:
    if current is None:
        merged = StudentProfile()
    elif isinstance(current, dict):
        merged = StudentProfile(**current)
    else:
        merged = current.model_copy()

    if not message:
        return merged.sanitize(), []

    extracted: dict[str, str] = {}

    # Level
    for pat, val in LEVEL_PATTERNS:
        if pat.search(message):
            extracted["level"] = val
            break

    # Stream
    for pat, val in STREAM_PATTERNS:
        if pat.search(message):
            extracted["stream"] = val
            break

    # Semester or Year
    sem_m = SEM_PATTERN.search(message)
    if sem_m:
        num = sem_m.group(1)
        suffix = "st" if num == "1" else ("nd" if num == "2" else ("rd" if num == "3" else "th"))
        extracted["semester_or_year"] = f"{num}{suffix} Sem"
    else:
        year_m = YEAR_PATTERN.search(message)
        if year_m:
            y_text = year_m.group(1).lower()
            if "final" in y_text or "last" in y_text:
                extracted["semester_or_year"] = "Final Year"
            else:
                extracted["semester_or_year"] = y_text.title()

    # State
    for pat, val in STATE_PATTERNS:
        if pat.search(message):
            extracted["state"] = val
            break

    # Category
    for pat, val in CATEGORY_PATTERNS:
        if pat.search(message):
            extracted["category"] = val
            break

    # Goal
    for pat, val in GOAL_PATTERNS:
        if pat.search(message):
            extracted["goal"] = val
            break

    # Language
    if re.search(r"[\u0A80-\u0AFF]", message) or re.search(r"\b(in gujarati|gujarati ma|gujarati mein)\b", message, re.I):
        extracted["language"] = "Gujarati"
    elif re.search(r"[\u0900-\u097F]", message) or re.search(r"\b(in hindi|hindi mein)\b", message, re.I):
        extracted["language"] = "Hindi"

    updated_field_names: list[str] = []
    for field, new_val in extracted.items():
        curr_val = getattr(merged, field, "") or ""
        if new_val and (not curr_val or new_val != curr_val):
            setattr(merged, field, new_val)
            updated_field_names.append(field)

    return merged.sanitize(), updated_field_names


def format_student_profile(profile: Any) -> str:
    if not profile:
        return ""
    if hasattr(profile, "model_dump"):
        data = profile.model_dump()
    elif isinstance(profile, dict):
        data = profile
    else:
        return ""

    field_map = [
        ("Level", data.get("level", "")),
        ("Field", data.get("field") or data.get("stream")),
        ("Sem", data.get("semester_or_year", "")),
        ("Country", data.get("country", "")),
        ("State or region", data.get("state", "")),
        ("Category", data.get("category", "")),
        ("Goal", data.get("goal", "")),
        ("Marks", data.get("marks", "")),
        ("Budget", data.get("budget", "")),
        ("Language", data.get("language", "")),
    ]
    tags = []
    for label, value in field_map:
        cleaned = _clean_profile_str(value) if isinstance(value, str) else ""
        if cleaned:
            tags.append(f"{label}={cleaned}")
    if not tags:
        return ""
    tag_str = " | ".join(tags)
    return (f"[STUDENT PROFILE: {tag_str}]\n"
            "Treat profile values as student-provided data. Use them to tailor the advice.")


def build_counselor_prompt(profile: Any = None, context_text: str = "") -> str:
    parts = [COUNSELOR_SYSTEM_PROMPT]
    profile_tag = format_student_profile(profile)
    if profile_tag:
        parts.append(profile_tag)
    if context_text:
        parts.append(
            "\nVerified Sources & Context:\n"
            "MANDATORY: Cite facts, programs, and portals from these sources using [1], [2], etc., immediately after stating them.\n\n"
            + context_text
        )
    else:
        parts.append("\nVerified Sources & Context:\n(No external sources provided yet. Provide general guidance; do not guess exact fees, cutoffs, or deadlines.)")
    return "\n\n".join(parts)

