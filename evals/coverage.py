"""Offline coverage matrix: route family x level x region, counted from the index."""
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlparse

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app.store as store

TARGET_CHUNKS = 2
ROUTES = ["academic", "technical/diploma", "vocational/ITI", "open schooling",
          "professional bodies", "work/skills"]
LEVELS = ["after class 10", "after class 12", "current diploma", "graduate"]
REGIONS = ["all-India", "Gujarat"]
TOPIC_ROUTE = {
    "college": "academic", "admission": "academic", "general": "academic",
    "vocational": "vocational/ITI", "open_school": "open schooling",
    "professional_qualification": "professional bodies", "licensing": "professional bodies",
    "career": "work/skills", "job_outlook": "work/skills",
    "government_exam": "work/skills", "skills": "work/skills",
}
LEVEL_COVER = {
    "any": LEVELS,
    "ug": ["after class 12"],
    "diploma": ["after class 10", "current diploma"],
    "working": ["graduate"],
    "school": ["after class 10", "after class 12"],
}


def load_config():
    with open("config/sources.yaml", encoding="utf-8") as f:
        sources = {s["id"]: s for s in yaml.safe_load(f) or []}
    with open("config/verified_facts.yaml", encoding="utf-8") as f:
        library = {e["id"]: e for e in yaml.safe_load(f) or []}
    with open("config/official_publishers.yaml", encoding="utf-8") as f:
        publishers = yaml.safe_load(f) or {}
    return sources, library, publishers


def publisher_of(host, publishers, source):
    for domain, info in publishers.items():
        if host == domain or host.endswith("." + domain):
            return info["publisher"]
    return source.get("publisher") or host or "unknown"


def route_of(topic, sid, title, level):
    text = (sid + " " + title).lower()
    if topic == "open_school" or re.search(r"\bnios\b|open school", text):
        return "open schooling"
    if topic == "vocational" or re.search(r"\biti\b|craftsmen", text):
        return "vocational/ITI"
    if level == "diploma" or re.search(r"diploma|polytechnic|polycet", text):
        return "technical/diploma"
    return TOPIC_ROUTE.get(topic)


def build_matrix():
    sources, library, publishers = load_config()
    cells = defaultdict(lambda: {"chunks": 0, "publishers": set(), "sources": set()})
    for meta in store.get_collection().get(include=["metadatas"])["metadatas"]:
        sid = meta.get("source_id") or ""
        source = sources.get(sid) or library.get(sid) or {}
        topic = meta.get("topic") or source.get("topic") or "general"
        level = meta.get("level") or source.get("level") or "any"
        region = meta.get("region") or source.get("region") or source.get("country")
        if region not in ("IN", "IN-GJ"):
            continue
        route = route_of(topic, sid, str(meta.get("title") or source.get("title") or ""), level)
        if not route:
            continue
        url = str(meta.get("source_url") or source.get("url") or "")
        pub = meta.get("publisher") or publisher_of(urlparse(url).hostname or "", publishers, source)
        for lev in LEVEL_COVER.get(level, []):
            cell = cells[(route, lev, "Gujarat" if region == "IN-GJ" else "all-India")]
            cell["chunks"] += 1
            cell["publishers"].add(pub)
            cell["sources"].add(sid)
    return cells


def main():
    cells = build_matrix()
    failed = []
    for region in REGIONS:
        print(f"\n{region}")
        print(f"{'route':22s} " + " ".join(f"{lev:>18s}" for lev in LEVELS))
        for route in ROUTES:
            parts = []
            for lev in LEVELS:
                cell = cells.get((route, lev, region), {"chunks": 0, "publishers": set()})
                ok = cell["chunks"] >= TARGET_CHUNKS and len(cell["publishers"]) >= 1
                if not ok:
                    failed.append((region, route, lev, cell["chunks"], len(cell["publishers"])))
                parts.append(f"{cell['chunks']:>3d}c/{len(cell['publishers'])}p")
            print(f"{route:22s} " + " ".join(f"{p:>18s}" for p in parts))
    total = len(ROUTES) * len(LEVELS) * len(REGIONS)
    print(f"\nmeets target: {total - len(failed)}/{total} cells "
          f"(>= {TARGET_CHUNKS} passages, >= 1 publisher)")
    if failed:
        print("below target:")
        for region, route, lev, chunks, pubs in failed:
            print(f"  {region:9s} {route:21s} {lev:16s} {chunks} passages, {pubs} publishers")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
