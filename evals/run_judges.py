import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from urllib.parse import urlsplit

from dotenv import dotenv_values
from fastapi.testclient import TestClient
from openai import OpenAI, OpenAIError

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "docs" / "judge_log.md"
APP_FILES = tuple(sorted((ROOT / "app").glob("*.py")))
CONFIG_FILES = tuple(sorted((ROOT / "config").glob("*.yaml")))
RUBRIC = ROOT / "evals" / "judge_rubric.md"
DEV = ROOT / "evals" / "questions_dev.jsonl"
HELDOUT = ROOT / "evals" / "questions_heldout.jsonl"

JUDGE_PACE_SECONDS = float(os.getenv("JUDGE_PACE_SECONDS") or
                           dotenv_values(ROOT / ".env").get("JUDGE_PACE_SECONDS") or "6")
JUDGE_MAX_ATTEMPTS = 4
_last_judge_call = 0.0


def _pace_judge():
    global _last_judge_call
    wait = JUDGE_PACE_SECONDS - (time.monotonic() - _last_judge_call)
    if wait > 0:
        time.sleep(wait)
    _last_judge_call = time.monotonic()


def _judge_completion(client, model, messages):
    for attempt in range(1, JUDGE_MAX_ATTEMPTS + 1):
        _pace_judge()
        try:
            return client.chat.completions.create(model=model, messages=messages, temperature=0)
        except OpenAIError as exc:
            code = getattr(exc, "status_code", None)
            if code not in (429, 503) or attempt == JUDGE_MAX_ATTEMPTS:
                raise
            backoff = JUDGE_PACE_SECONDS * 2 ** attempt
            print(f"judge {model} returned {code}; retrying in {backoff:.0f}s "
                  f"(attempt {attempt}/{JUDGE_MAX_ATTEMPTS})", file=sys.stderr)
            time.sleep(backoff)


def digest(*paths):
    result = hashlib.sha256()
    for path in paths:
        result.update(path.read_bytes())
    return result.hexdigest()


def judge_config():
    config = {**dotenv_values(ROOT / ".env"), **os.environ}
    url_a = (config.get("JUDGE_BASE_URL") or "").strip()
    url_b = (config.get("JUDGE_B_BASE_URL") or url_a).strip()
    model_a = (config.get("JUDGE_A_MODEL") or "").strip()
    model_b = (config.get("JUDGE_B_MODEL") or "").strip()
    missing = [name for name, value in (("JUDGE_BASE_URL", url_a), ("JUDGE_A_MODEL", model_a),
                                        ("JUDGE_B_MODEL", model_b)) if not value]
    if missing:
        raise ValueError("Missing judge settings: " + ", ".join(missing))
    if model_a == model_b:
        raise ValueError("The two judge model IDs must be different.")
    return [judge_endpoint(config, url_a, "JUDGE_API_KEY", model_a),
            judge_endpoint(config, url_b, "JUDGE_B_API_KEY", model_b)]


def judge_endpoint(config, url, key_name, model):
    key = (config.get(key_name) or "").strip()
    if not key and url.rstrip("/") == (config.get("LLM_BASE_URL") or "").rstrip("/"):
        key = config.get("LLM_API_KEY")
    if not key:
        raise ValueError(f"Set {key_name} for the {url} judge endpoint.")
    return OpenAI(base_url=url, api_key=key, timeout=60, max_retries=1), model


def get_reply(client, case):
    from app import retrieval

    evidence = {}
    numbered_context = retrieval.build_numbered_context

    def capture(*args, **kwargs):
        context, sources = numbered_context(*args, **kwargs)
        evidence.update(numbered_context=context, sources=sources)
        return context, sources

    payload = {"message": case["question"], "profile": case["profile"]}
    with patch.object(retrieval, "build_numbered_context", side_effect=capture):
        response = client.post("/api/chat", json=payload)
    if response.status_code != 200:
        raise ValueError(f"App returned HTTP {response.status_code}.")
    reply = response.json()
    return {"question": case["question"], "profile": case["profile"], "retrieved": evidence,
            "reply": reply["answer"], "displayed_sources": reply["sources"]}


def grade(client, model, rubric, answer, on_invalid=None):
    messages = [{"role": "system", "content": rubric},
                {"role": "user", "content": json.dumps(answer, ensure_ascii=False)}]
    for attempt in range(2):
        response = _judge_completion(client, model, messages)
        choice = response.choices[0] if response.choices else None
        raw = (choice.message.content or "") if choice else ""
        try:
            return parse_grade(raw)
        except ValueError as exc:
            if on_invalid:
                on_invalid(attempt + 1, getattr(choice, "finish_reason", None), raw, exc)
            messages.append({"role": "user", "content": "Return only the rubric JSON object."})
    return None


def parse_grade(raw):
    clean = re.sub(r"<(think|reasoning)\b[^>]*>.*?(?:</\1\s*>|\Z)", "", raw,
                   flags=re.IGNORECASE | re.DOTALL)
    clean = re.sub(r"```(?:json)?", "", clean, flags=re.IGNORECASE)
    for start in re.finditer(r"\{", clean):
        try:
            result, _ = json.JSONDecoder().raw_decode(clean[start.start():])
            break
        except json.JSONDecodeError:
            continue
    else:
        raise ValueError("No complete JSON object.")
    if not isinstance(result, dict) or set(result) != {"score", "hard_fails", "flaws", "suggested_fix"}:
        raise ValueError("Judge returned an invalid object.")
    if type(result["score"]) is not int or not 1 <= result["score"] <= 10:
        raise ValueError("Judge returned an invalid score.")
    for field in ("hard_fails", "flaws"):
        if not isinstance(result[field], list) or not all(isinstance(item, str) for item in result[field]):
            raise ValueError(f"Judge returned invalid {field}.")
    if not isinstance(result["suggested_fix"], str):
        raise ValueError("Judge returned an invalid suggested_fix.")
    if result["hard_fails"]:
        result["score"] = min(result["score"], 5)
    if result["score"] == 10 and (result["flaws"] or result["suggested_fix"]):
        raise ValueError("Judge scored 10 with a reported flaw or fix.")
    return result


def check_openrouter_quota(judges, case_count):
    from evals.quota import app_requests, is_free_openrouter, require_quota

    requests = app_requests(case_count)
    for judge, (client, model) in zip("AB", judges):
        if is_free_openrouter(client.base_url, model):
            calls = 2 * JUDGE_MAX_ATTEMPTS * (1 + client.max_retries) * case_count
            requests.append((f"judge {judge}", client.api_key, calls))
    require_quota(requests, minimum=35)


def round_progress(split, number, fingerprint):
    header = f"## {split} round {number}\n"
    _, found, tail = LOG.read_text(encoding="utf-8").partition(header)
    section = tail.split("\n## ", 1)[0]
    if found and re.search(r"^## (?:dev|heldout) round \d+$", tail, re.M):
        raise ValueError("Only the latest round can be resumed.")
    saved = re.search(r"<!-- candidate ([a-f0-9]+) -->", section)
    if found and (not saved or saved[1] != fingerprint):
        raise ValueError("This round has no matching candidate fingerprint.")
    scores = {}
    for case_id, judge, score in re.findall(r"^\| (\S+) \| ([AB]) \| (\d+) \|$", section, re.M):
        scores.setdefault(case_id, {})[judge] = int(score)
    return found, {case_id: pair for case_id, pair in scores.items() if len(pair) == 2}


def score_case(log, case_id, judges, rubric, answer):
    scores = []
    for judge, (client, model) in zip("AB", judges):
        def report(attempt, finish, raw, exc):
            diagnostic = json.dumps({"attempt": attempt, "finish_reason": finish,
                                     "reason": str(exc), "raw": raw}, ensure_ascii=False)
            log.write(f"\n- {case_id}, judge {judge}, invalid reply — {diagnostic}\n")
            log.flush()

        scores.append(grade(client, model, rubric, answer, report))
    lines = []
    for judge, result in zip("AB", scores):
        score = "error" if result is None else result["score"]
        lines.append(f"| {case_id} | {judge} | {score} |\n")
    for judge, result in zip("AB", scores):
        if result and result["score"] != 10:
            lines.append(f"\n- {case_id}, judge {judge} — `{json.dumps(result, ensure_ascii=False)}`\n")
    log.write("".join(lines))
    log.flush()
    return all(result and result["score"] == 10 for result in scores)


def run_round(args, judges, cases_path, fingerprint):
    split = "heldout" if args.heldout else "dev"
    candidate = hashlib.sha256((fingerprint + digest(cases_path) + repr(
        [(str(client.base_url), model) for client, model in judges])).encode()).hexdigest()
    found, scores = round_progress(split, args.round, candidate)
    cases = [json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines()]
    pending = [case for case in cases if case["id"] not in scores]
    if not pending:
        raise ValueError("This split and round already has both scores for every case.")
    check_openrouter_quota(judges, len(pending))
    from app.main import app

    rubric = RUBRIC.read_text(encoding="utf-8")
    perfect = all(score == 10 for pair in scores.values() for score in pair.values())
    with LOG.open("a", encoding="utf-8") as log, TestClient(app, raise_server_exceptions=False) as app_client:
        if not found:
            log.write(f"\n## {split} round {args.round}\n\nChange and reason — {' '.join(args.reason.split())}\n\n")
            log.write(f"<!-- candidate {candidate} -->\n\n")
        log.write("| Case | Judge | Score |\n| --- | --- | ---: |\n")
        log.flush()
        for case in pending:
            try:
                answer = get_reply(app_client, case)
                perfect &= score_case(log, case["id"], judges, rubric, answer)
            except (OpenAIError, ValueError, TypeError) as exc:
                error = f"{case['id']}: {type(exc).__name__} (HTTP {getattr(exc, 'status_code', 'unavailable')})."
                log.write(f"\nStopped — {error}\n")
                raise ValueError(error) from None
        if not args.heldout and perfect:
            log.write(f"\n<!-- dev-perfect {args.round} {fingerprint} -->\n")
    print(f"{split} round {args.round}: processed {len(pending)} cases.")
    return 0 if perfect else 1


def main():
    parser = argparse.ArgumentParser(description="Score one evaluation round with the two configured judges.")
    parser.add_argument("--round", type=int, choices=range(1, 11))
    parser.add_argument("--reason")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--heldout", action="store_true")
    mode.add_argument("--smoke", action="store_true", help="Print five real app replies without scoring.")
    args = parser.parse_args()
    try:
        if args.smoke:
            from app.main import app

            smoke = ROOT / "evals" / "questions_smoke.jsonl"
            from evals.quota import app_requests, require_quota

            lines = smoke.read_text(encoding="utf-8").splitlines()
            require_quota(app_requests(len(lines)))
            with TestClient(app, raise_server_exceptions=False) as app_client:
                for line in lines:
                    case = json.loads(line)
                    answer = get_reply(app_client, case)
                    print(f"## {case['id']}\n{case['question']}\n\n{answer['reply']}\n")
            return 0
        if args.round is None or not args.reason:
            parser.error("Scoring requires --round and --reason.")
        log_text = LOG.read_text(encoding="utf-8")
        split = "heldout" if args.heldout else "dev"
        if f"`{digest(RUBRIC)}`" not in log_text:
            raise ValueError("Frozen judge rubric checksum changed.")
        fingerprint = digest(*APP_FILES, *CONFIG_FILES, DEV, RUBRIC)
        cases = HELDOUT if args.heldout else DEV
        if args.heldout:
            if f"<!-- dev-perfect {args.round} {fingerprint} -->" not in log_text:
                raise ValueError("Heldout requires a perfect dev run on the same app, config and rubric.")
            if f"`{digest(HELDOUT)}`" not in log_text:
                raise ValueError("Heldout checksum changed.")
        elif f"`{digest(DEV)}`" not in log_text:
            raise ValueError("Dev checksum changed.")
        judges = judge_config()
        return run_round(args, judges, cases, fingerprint)
    except ValueError as exc:
        parser.exit(2, f"Stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
