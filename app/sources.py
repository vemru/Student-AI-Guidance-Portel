import os
import re
from urllib.parse import urlparse

BLOCKED_DOMAINS = [d.strip().lower() for d in os.getenv("BLOCKED_DOMAINS", "reddit.com").split(",") if d.strip()]

COMMUNITY_PATTERNS = [
    r"reddit\.com", r"quora\.com", r"medium\.com", r"discord\.com",
    r"facebook\.com", r"twitter\.com", r"x\.com", r"linkedin\.com/posts",
]

OFFICIAL_PATTERNS = [
    r"\.gov(\.[a-z]{2})?$", r"\.gob\.[a-z]{2}$", r"\.go\.[a-z]{2}$",
    r"\.nic\.in$", r"\.ac\.in$", r"\.ac\.[a-z]{2}$", r"\.gc\.ca$",
]

OFFICIAL_ALLOWLIST = [
    "bls.gov", "onetonline.org", "unesco.org", "uis.unesco.org", "daad.de",
    "educanada.ca", "jobbank.gc.ca", "ucas.com", "nationalcareers.service.gov.uk",
    "scholarships.gov.in", "samarth.edu.in", "aicte-india.org", "ugc.ac.in",
    "worldbank.org", "oecd.org", "europa.eu",
]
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
        netloc = urlparse(url).netloc.lower()
        return re.sub(r"^www\.", "", netloc)
    except Exception:
        return ""


def is_blocked(url: str) -> bool:
    domain = get_domain(url)
    return any(b in domain for b in BLOCKED_DOMAINS)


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


def rank_sources(results: list[dict], prefer_recent: bool = False) -> list[dict]:
    def sort_key(item: dict):
        label = item.get("label", "OTHER")
        prio = 2 if label == "OFFICIAL" else (0 if label == "COMMUNITY" else 1)
        has_date = 1 if item.get("date") else 0
        date_bonus = 2 if (prefer_recent and has_date) else has_date
        return (prio, date_bonus, -item.get("position", 99))

    return sorted(results, key=sort_key, reverse=True)
