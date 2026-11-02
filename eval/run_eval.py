"""Eval runner for the human-written eval/ question files (run from the repo root).

    python eval/run_eval.py retrieval [--no-live]              # hit@6 ablation cells
    python eval/run_eval.py answers --split dev [--no-live]    # > docs/answer_eval_dev.md

Prints the numbers recorded in docs/EVAL_RESULTS.md. AGENTS.md 4b applies to the files, not the runner.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath("."))
import app.llm as llm  # noqa: E402
import app.retrieval as retrieval  # noqa: E402
import app.search as search  # noqa: E402

QUESTIONS_FILE = "eval/questions.json"
RETRIEVAL_FILE = "eval/retrieval_questions.json"


def hitmiss(ok: bool) -> str:
    return "HIT" if ok else "MISS"


def load_questions(path: str) -> list:
    if not os.path.exists(path):
        print(f"{path} not found — write the questions first (AGENTS.md 4b).")
        sys.exit(2)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def pick_split(questions: list, split: str) -> list:
    return [q for q in questions if q.get("split", "dev") == split]


def live_context_urls(chunks: list, q_text: str) -> list:
    try:
        live = search.web_search(q_text, num_results=5,
                                 prefer_recent="job" in q_text.lower())
    except Exception:
        live = []
    _, ctx_sources = retrieval.build_numbered_context(
        chunks, live_results=live, max_sources=6)
    return [s.get("url") for s in ctx_sources]


def eval_retrieval_item(item: dict, with_live: bool) -> tuple:
    q_text, country = item["question"], item.get("country")
    expected = set(item.get("expected_urls", []))
    marks, got_urls = {}, {}
    for label, use_rerank in (("rerank_on", True), ("rerank_off", False)):
        chunks, needs_live = retrieval.retrieve(
            query=q_text, country=country, top_k=6, rerank=use_rerank)
        urls = [c.get("metadata", {}).get("source_url") for c in chunks]
        marks[f"{label}_index"] = any(u in expected for u in urls)
        got_urls[f"{label}_index"] = urls
        if with_live and needs_live:
            # production gate would fire; live results enter first, like main.py
            urls = live_context_urls(chunks, q_text)
        if with_live:
            marks[f"{label}_live"] = any(u in expected for u in urls)
            got_urls[f"{label}_live"] = urls
    return marks, got_urls, expected


def run_retrieval(questions: list, with_live: bool = True) -> dict:
    n = len(questions)
    cells = {k: 0 for k in ("rerank_on_index", "rerank_off_index",
                            "rerank_on_live", "rerank_off_live")}
    for item in questions:
        marks, got_urls, expected = eval_retrieval_item(item, with_live)
        for name, hit in marks.items():
            cells[name] += hit
        line = (f"[{item['id']}] index on={hitmiss(marks['rerank_on_index'])} "
                f"off={hitmiss(marks['rerank_off_index'])}")
        if with_live:
            line += f" | live on={hitmiss(marks['rerank_on_live'])} off={hitmiss(marks['rerank_off_live'])}"
        print(line)
        if not marks["rerank_on_index"]:
            print(f"    expected: {sorted(expected)}")
            print(f"    got (index, rerank on): {got_urls['rerank_on_index'][:3]}")

    live_cells = (None, None) if not with_live else (
        (cells["rerank_on_live"], n), (cells["rerank_off_live"], n))
    return {"total": n, "cells": {
        "rerank_on_no_live": (cells["rerank_on_index"], n),
        "rerank_off_no_live": (cells["rerank_off_index"], n),
        "rerank_on_with_live": live_cells[0],
        "rerank_off_with_live": live_cells[1],
    }}


def run_answers(questions: list, split: str, out_path: str, with_live: bool = True) -> None:
    from fastapi.testclient import TestClient
    from app.main import app

    client = TestClient(app)
    original = search.web_search
    if not with_live:
        search.web_search = lambda *a, **k: []
    try:
        rows = []
        for q in questions:
            body = {"messages": [{"role": "user", "content": q["question"]}]}
            if q.get("profile"):
                body["profile"] = q["profile"]
            t0 = time.monotonic()
            try:
                resp = client.post("/api/chat", json=body)
                try:
                    data = resp.json()
                except Exception:
                    data = {}
            except Exception as exc:
                rows.append((q, None, None, f"request failed: {exc}", []))
                print(f"[{q['id']}] ERROR request failed")
                continue
            latency = time.monotonic() - t0
            if resp.status_code != 200:
                detail = data.get("detail", "unknown error")
                rows.append((q, None, latency, f"HTTP {resp.status_code}: {detail}", []))
                print(f"[{q['id']}] ERROR HTTP {resp.status_code}")
            else:
                rows.append((q, data.get("answer", ""), latency, None, data.get("sources", [])))
                print(f"[{q['id']}] {latency:.1f}s, {len(rows[-1][4])} source(s)")
        write_report(rows, split, out_path, with_live)
    finally:
        search.web_search = original
    print(f"\nReport written to {out_path} — grade it against eval/scoring_sheet.md")


def write_report(rows: list, split: str, out_path: str, with_live: bool) -> None:
    lines = [
        f"# Answer eval — {split} split",
        f"Generated: {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}",
        f"LLM: `{llm.LLM_MODEL}` · Embeddings: `{llm.EMBED_MODEL}`",
        f"Split: {split} · Live search: {'enabled' if with_live else 'disabled (--no-live)'}",
        f"Questions: {len(rows)}",
        "",
        "Grade each answer against the rubric (eval/scoring_sheet.md).",
        "",
    ]
    for q, answer, latency, error, sources in rows:
        lines.append(f"## {q.get('id')}")
        lines.append(f"Question: {q['question']}")
        if q.get("profile"):
            lines.append(f"Profile: {json.dumps(q['profile'])}")
        if error:
            lines.append(f"Status: ERROR — {error}")
        else:
            lines.append(f"Latency: {latency:.2f} s")
            lines.append("Answer:")
            for para in (answer or "").splitlines():
                lines.append(f"> {para}".rstrip())
            if sources:
                lines.append("Sources:")
                for s in sources:
                    lines.append(f"  - {s['label']} · {s.get('date') or 'no date'} · {s['title']} · {s['url']}")
            else:
                lines.append("Sources: none")
        lines.append("")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("mode", choices=["retrieval", "answers"])
    parser.add_argument("--split", choices=["dev", "held_out"], default="dev")
    parser.add_argument("--out", default=None)
    parser.add_argument("--no-live", action="store_true", help="index-only runs; no search API calls")
    args = parser.parse_args()
    with_live = not args.no_live

    if args.mode == "answers":
        if args.out is None:
            os.makedirs("docs", exist_ok=True)
            args.out = f"docs/answer_eval_{args.split}.md"
        picked = pick_split(load_questions(QUESTIONS_FILE), args.split)
        run_answers(picked, args.split, args.out, with_live=with_live)
        return

    result = run_retrieval(load_questions(RETRIEVAL_FILE), with_live=with_live)
    n, cells = result["total"], result["cells"]

    def pct(h: int) -> str:
        return f"({100 * h / n:.1f}%) hit@6" if n else "hit@6"

    labels = [
        ("with re-rank · index only:    ", cells["rerank_on_no_live"]),
        ("without re-rank · index only: ", cells["rerank_off_no_live"]),
    ]
    if with_live:
        labels += [("with re-rank · with live:     ", cells["rerank_on_with_live"]),
                   ("without re-rank · with live:  ", cells["rerank_off_with_live"])]
    print("\n" + "-" * 46)
    for label, cell in labels:
        print(f"{label}{cell[0]}/{n} {pct(cell[0])}")
    if not with_live:
        print("with/without live cells: skipped (--no-live)")
    print("-" * 46)
    if n and cells["rerank_on_no_live"][0] / n < 0.70:
        print("FAIL: with-rerank hit@6 below 0.70")
        sys.exit(1)
    print("PASS: with-rerank hit@6 >= 0.70")


if __name__ == "__main__":
    main()
