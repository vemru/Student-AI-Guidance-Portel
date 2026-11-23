import os
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

BLOCKED_DOMAINS = [d.strip().lower() for d in os.getenv("BLOCKED_DOMAINS", "reddit.com").split(",") if d.strip()]
COMMUNITY_PATTERNS = [r"reddit\.com", r"quora\.com", r"medium\.com", r"discord\.com",
                      r"facebook\.com", r"twitter\.com", r"x\.com", r"linkedin\.com/posts"]
OFFICIAL_PATTERNS = [r"\.gov(\.[a-z]{2})?$", r"\.gob\.[a-z]{2}$", r"\.go\.[a-z]{2}$",
                     r"\.nic\.in$", r"\.ac\.in$", r"\.ac\.[a-z]{2}$", r"\.gc\.ca$"]
OFFICIAL_ALLOWLIST = ["bls.gov", "onetonline.org", "unesco.org", "uis.unesco.org", "daad.de",
                      "educanada.ca", "jobbank.gc.ca", "ucas.com", "nationalcareers.service.gov.uk",
                      "scholarships.gov.in", "samarth.edu.in", "aicte-india.org", "ugc.ac.in",
                      "worldbank.org", "oecd.org", "europa.eu"]
_YAML_DOMAINS: set[str] | None = None


def _get_yaml_domains() -> set[str]:
    global _YAML_DOMAINS
    if _YAML_DOMAINS is None:
        try:
            import yaml
            with open("config/sources.yaml", encoding="utf-8") as f:
                _YAML_DOMAINS = {re.sub(r"^www\.", "", urlparse(d["url"]).netloc.lower())
                                 for d in (yaml.safe_load(f) or []) if isinstance(d, dict) and d.get("url")}
        except Exception:
            _YAML_DOMAINS = set()
    return _YAML_DOMAINS


def get_domain(url: str) -> str:
    try:
        return re.sub(r"^www\.", "", urlparse(url).netloc.lower())
    except Exception:
        return ""


def is_blocked(url: str) -> bool:
    return any(b in get_domain(url) for b in BLOCKED_DOMAINS)


def label_source(url: str) -> str:
    domain = get_domain(url)
    if not domain:
        return "OTHER"
    if domain in _get_yaml_domains() or any(domain == a or domain.endswith("." + a) for a in OFFICIAL_ALLOWLIST):
        return "OFFICIAL"
    if any(re.search(pat, domain) for pat in OFFICIAL_PATTERNS):
        return "OFFICIAL"
    if any(re.search(pat, domain) for pat in COMMUNITY_PATTERNS):
        return "COMMUNITY"
    return "OTHER"


def publication_date(value: str | None) -> date | None:
    text = (value or "").strip()
    today = datetime.now().date()
    if text.lower() in {"today", "yesterday"}:
        return today - timedelta(days=text.lower() == "yesterday")
    relative = re.fullmatch(r"(\d+) (minute|hour|day|week|month|year)s? ago", text, re.I)
    if relative:
        unit_days = {"minute": 0, "hour": 0, "day": 1, "week": 7, "month": 30, "year": 365}
        days = int(relative[1]) * unit_days[relative[2].lower()]
        return today - timedelta(days=days) if days < today.toordinal() else None
    for fmt in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y"):
        try:
            published = datetime.strptime(text, fmt).date()
            return published if published <= today else None
        except ValueError:
            continue
    return None


def rank_sources(results: list[dict], prefer_recent: bool = False) -> list[dict]:
    cutoff = datetime.now().date() - timedelta(days=365)

    def sort_key(item: dict):
        label = item.get("label", "OTHER")
        priority = 2 if label == "OFFICIAL" else (0 if label == "COMMUNITY" else 1)
        published = publication_date(item.get("date")) if prefer_recent else None
        return (bool(published and published >= cutoff), priority,
                published or date.min, bool(item.get("date")), -item.get("position", 99))
    return sorted(results, key=sort_key, reverse=True)
