"""Offline-first runner for the 15 fixed failure cases (run from anywhere).

    python evals/regression.py --out docs/regression_before.md
    python evals/regression.py --out docs/regression_after.md
    python evals/regression.py --dry-run
    python evals/regression.py docs/regression_before.md docs/regression_after.md
"""
import argparse
import json
import os
import re
import sys
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from evals.quota import app_requests, budget_check, is_free_openrouter  # noqa: E402

CASES = os.path.join(ROOT, "tests", "regression_cases.json")


def load_cases():
    with open(CASES, encoding="utf-8") as f:
        cases = json.load(f)
    if len(cases) != 15:
        raise ValueError(f"Expected 15 regression cases, found {len(cases)}.")
    return cases


def preflight(case_count):
    """Same app + two-judge reserve check that run_judges uses, before any live call."""
    from evals.run_judges import JUDGE_MAX_ATTEMPTS, judge_config

    requests = app_requests(case_count)
    for judge, (client, model) in zip("AB", judge_config()):
        if is_free_openrouter(client.base_url, model):
            calls = 2 * JUDGE_MAX_ATTEMPTS * (1 + client.max_retries) * case_count
            requests.append((f"judge {judge}", client.api_key, calls))
    budget_check(requests, minimum=35)


def parse_report(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    rows = {}
    for block in re.split(r"(?m)^## ", text)[1:]:
        case_id = block.splitlines()[0].strip()
        status = "ERROR" if re.search(r"(?m)^Status: ERROR", block) else "ok"
        sources = len(re.findall(r"(?m)^  - ", block))
        rows[case_id] = (status, sources)
    return rows


def label(row):
    if not row:
        return "missing"
    status, sources = row
    return f"{status} {sources}src"


def compare(before, after):
    old, new = parse_report(before), parse_report(after)
    print(f"{'Case':<7}{'Before':<15}{'After':<15}")
    for case_id in sorted(set(old) | set(new)):
        print(f"{case_id:<7}{label(old.get(case_id)):<15}{label(new.get(case_id)):<15}")
    fixed = sum(1 for cid in old if old[cid][0] != "ok" and new.get(cid, ("", 0))[0] == "ok")
    broken = sum(1 for cid in old if old[cid][0] == "ok" and new.get(cid, ("", 0))[0] != "ok")
    print(f"Before: {len(old)} cases · After: {len(new)} cases · fixed: {fixed} · broken: {broken}")


def run(args, cases):
    from eval.run_eval import run_answers

    out = args.out or os.path.join(ROOT, "docs", "regression_before.md")
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with_live = not args.no_live
    if with_live:
        try:
            preflight(len(cases))
        except ValueError as exc:
            print(f"Stopped: {exc}", file=sys.stderr)
            return 2
    print(f"Regression: {len(cases)} cases · live={'on' if with_live else 'off'} · out={out}")
    ok = run_answers(cases, "regression", out, with_live=with_live)
    print(f"Regression {'PASS' if ok else 'FAIL'} — {out}")
    return 0 if ok else 1


def dry_run(cases):
    import evals.quota as quota

    print("Dry run: no app or judge calls; quota values simulated (50/50).", flush=True)
    with patch.object(quota, "remaining_free_requests", return_value=(50, 50)):
        try:
            preflight(len(cases))
        except ValueError as exc:
            print(f"STOP: {exc}", flush=True)
            print(f"Dry run complete — {len(cases)} cases loaded, no live calls made.", flush=True)
            return 0
    print(f"Dry run complete — {len(cases)} cases loaded, no live calls made.", flush=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", help="report path (default docs/regression_before.md)")
    parser.add_argument("--no-live", action="store_true", help="index only; no search API calls")
    parser.add_argument("--only", help="comma-separated case ids to run")
    parser.add_argument("--dry-run", action="store_true", help="preflight only; simulated quota, no live calls")
    parser.add_argument("reports", nargs="*", help="two report paths to compare (before after)")
    args = parser.parse_args()
    if args.reports:
        if len(args.reports) != 2:
            parser.error("pass either no report paths or exactly two: before after")
        compare(*args.reports)
        return 0
    cases = load_cases()
    if args.only:
        wanted = {part.strip() for part in args.only.split(",") if part.strip()}
        known = {case["id"] for case in cases}
        unknown = sorted(wanted - known)
        if unknown:
            parser.error(f"unknown case id: {', '.join(unknown)}")
        cases = [case for case in cases if case["id"] in wanted]
    if args.dry_run:
        return dry_run(cases)
    return run(args, cases)


if __name__ == "__main__":
    raise SystemExit(main())
