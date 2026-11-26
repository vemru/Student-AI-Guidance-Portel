import os
import re
import subprocess
import tempfile

import httpx
import trafilatura

USER_AGENT = "StudentGuidanceBot/1.0 (+http://localhost/counselor)"
MARKERS = set("'\"^~`{}[]|£ª¡Øè;&%@#/¶¸")
CONSONANTS = set("bcdfghjklmnpqrstvwxz")
GARBLED_WORDS = set("ds dh dk dks esa eas ij gS gSA vkSj ls okys nsus vuq gSa gksxh".split())


def is_pdf(url: str, source: dict | None = None, content_type: str = "") -> bool:
    path = url.lower().split("?", 1)[0]
    return ((source or {}).get("kind") == "pdf" or "pdf" in content_type.lower()
            or path.endswith(".pdf"))


def pdf_to_text(data: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        done = subprocess.run(["pdftotext", "-layout", path, "-"],
                              capture_output=True, check=True, timeout=120)
        return done.stdout.decode("utf-8", errors="replace")
    finally:
        os.unlink(path)


def _title(source: dict | None, url: str) -> str:
    if source and source.get("title"):
        return str(source["title"])
    return url.rsplit("/", 1)[-1] or url


def fetch_text_and_title(url: str, source: dict | None = None,
                         user_agent: str = USER_AGENT) -> tuple[str, str]:
    resp = httpx.get(url, headers={"User-Agent": user_agent},
                     timeout=30.0, follow_redirects=True)
    resp.raise_for_status()
    if is_pdf(url, source, resp.headers.get("content-type", "")):
        return pdf_to_text(resp.content), _title(source, url)
    html = resp.text
    match = re.search(r"<title>(.*?)</title>", html, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", match.group(1).strip()) if match else url
    text = trafilatura.extract(html, include_comments=False, include_tables=True) or ""
    return text.strip(), title


def _is_garbled(word: str) -> bool:
    if word in GARBLED_WORDS:
        return True
    if any(ch in MARKERS for ch in word):
        return True
    if re.search(r"[a-z][A-Z]", word):
        return True
    if len(word) <= 10 and re.search(r"\.[A-Za-z]", word):
        return True
    letters = [ch for ch in word.lower() if ch.isalpha()]
    if sum(ch in "aeiou" for ch in letters) > 1:
        return False
    run = 0
    for ch in letters:
        run = run + 1 if ch in CONSONANTS else 0
        if run >= 4:
            return True
    return False


def _keep_cell(cell: str) -> bool:
    words = [w for w in cell.split() if any(ch.isalpha() for ch in w)]
    if not words:
        return False
    return sum(_is_garbled(w) for w in words) / len(words) < 0.2


def clean_garbled_text(text: str) -> str:
    lines = []
    blanks = 0
    for line in text.replace("\f", "\n\f\n").split("\n"):
        if line.strip() == "\f":
            lines.append("\f")
            continue
        cells = re.split(r" {2,}", line.strip())
        body = "  ".join(c.strip() for c in cells if _keep_cell(c)).strip()
        if not any(ch.isalpha() for ch in body):
            blanks += 1
            if blanks <= 2:
                lines.append("")
            continue
        blanks = 0
        lines.append(body)
    return "\n".join(lines).strip()


def low_text_report(text: str, min_chars: int = 100) -> list[str]:
    if "\f" in text:
        pages = [p.strip() for p in text.split("\f")]
        return [f"page {i}: {len(p)} chars" for i, p in enumerate(pages, 1)
                if p and len(p) < min_chars]
    body = text.strip()
    return [f"chunk: {len(body)} chars"] if body and len(body) < min_chars else []
