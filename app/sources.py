import os
import re
from datetime import date, datetime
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
_YAML_SOURCES: list[dict] | None = None


def _get_yaml_sources() -> list[dict]:
    global _YAML_SOURCES
    if _YAML_SOURCES is None:
        try:
            import yaml
            with open("config/sources.yaml", encoding="utf-8") as f:
                _YAML_SOURCES = [row for row in (yaml.safe_load(f) or [])
                                 if isinstance(row, dict) and row.get("url")]
        except Exception:
            _YAML_SOURCES = []
    return _YAML_SOURCES


def get_domain(url: str) -> str:
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or parsed.username is not None:
            return ""
        return re.sub(r"^www\.", "", parsed.hostname or "")
    except Exception:
        return ""


COUNTRY_NAMES = {
    "australia": "AU", "canada": "CA", "germany": "DE", "india": "IN",
    "ireland": "IE", "japan": "JP", "kenya": "KE", "new zealand": "NZ",
    "nigeria": "NG", "philippines": "PH", "south africa": "ZA",
    "united kingdom": "GB", "united states": "US", "united states of america": "US",
    "usa": "US", "uk": "GB", "u.s.": "US", "u.k.": "GB", "global": "GLOBAL",
}


def country_code(value: str | None) -> str | None:
    name = value.strip().lower() if isinstance(value, str) else ""
    if name in COUNTRY_NAMES:
        return COUNTRY_NAMES[name]
    if re.fullmatch(r"[a-z]{2}", name):
        return name.upper()
    return None


def source_region(url: str, title: str = "", metadata_region: str | None = None) -> str | None:
    region = country_code(metadata_region)
    if region:
        return region
    domain = get_domain(url)
    if not domain:
        return None
    for row in _get_yaml_sources():
        if row["url"].rstrip("/") == url.rstrip("/") and country_code(row.get("country")):
            return country_code(row["country"])
    suffix = domain.rsplit(".", 1)[-1]
    if suffix in ("gov", "mil"):
        return "US"
    if "." in domain and re.fullmatch(r"[a-z]{2}", suffix):
        return country_code(suffix)
    matches = {code for name, code in COUNTRY_NAMES.items()
               if len(name) > 3 and code != "GLOBAL" and re.search(r"\b" + re.escape(name) + r"\b", title, re.I)}
    return matches.pop() if len(matches) == 1 else None


def matches_region(country, url, title="", metadata_region=None):
    region = source_region(url, title, metadata_region)
    return region == "GLOBAL" or (region is not None and region == country)


def is_blocked(url: str) -> bool:
    return any(b in get_domain(url) for b in BLOCKED_DOMAINS)


def label_source(url: str) -> str:
    domain = get_domain(url)
    if not domain:
        return "OTHER"
    if any(get_domain(row["url"]) == domain for row in _get_yaml_sources()) or any(
        domain == a or domain.endswith("." + a) for a in OFFICIAL_ALLOWLIST
    ):
        return "OFFICIAL"
    if any(re.search(pat, domain) for pat in OFFICIAL_PATTERNS):
        return "OFFICIAL"
    if any(re.search(pat, domain) for pat in COMMUNITY_PATTERNS):
        return "COMMUNITY"
    return "OTHER"


def is_recent_publication(value):
    if not isinstance(value, str):
        return False
    value = re.sub(r"\bsept\b", "sep", value.strip().lower())
    if re.match(r"^\d{4}-\d{2}-\d{2}[t ]", value):
        value = value[:10]
    if value in ("today", "yesterday", "just now"):
        return True
    relative = re.fullmatch(r"(\d{1,4}) (minute|hour|day|week|month|year)s? ago", value)
    if relative:
        days_per_unit = {"minute": 1 / 1440, "hour": 1 / 24, "day": 1, "week": 7, "month": 30, "year": 365}
        return int(relative[1]) * days_per_unit[relative[2]] <= 365
    for pattern in ("%Y-%m-%d", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            published = datetime.strptime(value, pattern).date()
        except ValueError:
            continue
        return 0 <= (date.today() - published).days <= 365
    return False


def rank_sources(results: list[dict], prefer_recent: bool = False) -> list[dict]:
    def sort_key(item: dict):
        label = item.get("label", "OTHER")
        prio = 2 if label == "OFFICIAL" else (0 if label == "COMMUNITY" else 1)
        has_date = 1 if item.get("date") else 0
        recent = prefer_recent and is_recent_publication(item.get("date"))
        return (prio, recent, has_date, -item.get("position", 99))
    return sorted(results, key=sort_key, reverse=True)
