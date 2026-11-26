# Decider quota check — 26 Nov 2026

## Batching

`judge()` in `evals/decisions.py` builds one `questions` dict for all active CHECKS and makes a single POST to `https://openrouter.ai/api/alpha/decisions`. No check is sent in a separate request. `dev_baseline()` makes one `judge()` call per case plus one app reply per case. This was already batched; the only code change was a one-line docstring on `judge()`.

## What was measured

The key was read from `.env` inside Python and never printed. A temporary hook in `/tmp/opencode/decider_hook/sitecustomize.py` printed the status and `x-ratelimit*`/`retry-after`/`date` headers of the single POST; it is outside the repo.

Before — `GET https://openrouter.ai/api/v1/key`:

- HTTP 200; `free_model_daily_requests`: `{"used": 0, "limit": 50, "remaining": 50}`
- headers: `date: Thu, 26 Nov 2026 13:30:49 GMT`, `server: cloudflare`; no `x-ratelimit-*` or `retry-after` headers.

One Decider call — `echo '{"question":"...","reply":"..."}' | PYTHONPATH=/tmp/opencode/decider_hook:. .venv/bin/python evals/decisions.py`:

- First attempt with only the hook directory on `PYTHONPATH` stopped at import (`ModuleNotFoundError: No module named 'evals'`) before any network call. Adding `.` fixed it.
- Preflight stderr: `OpenRouter free requests needed: 1 (Decider 1). Quota left: 50/50.`
- Hook: `POST https://openrouter.ai/api/alpha/decisions status=200`; only `date: Thu, 26 Nov 2026 13:31:07 GMT` matched the header filter, no `x-ratelimit-*` headers.
- Two local POSTs to `http://localhost:11434/api/generate`, status 200 each, for the two checks in the 0.10–0.90 band.
- One JSON result contained all 11 checks: 9 `pass`, 2 `needs human review` with `ollama_lean: "no"`.

After — same `GET /api/v1/key`:

- HTTP 200; `free_model_daily_requests`: `{"used": 0, "limit": 50, "remaining": 50}`
- headers: `date: Thu, 26 Nov 2026 13:31:28 GMT`, `server: cloudflare`; no `x-ratelimit-*` headers.

Verdict at the moment of the call: `used` stayed 0 and `remaining` stayed 50; neither endpoint exposed rate-limit headers. **Later correction:** a recheck after the live regression work showed `remaining = 49` of 50, so the Decider call DID consume one free request with delayed accounting. Treat every Decider call as quota-bound.

## Local Ollama is not quota-bound

`local_review()` posts to `http://localhost:11434/api/generate` with model `llama3.2:3b`, only for checks whose probability is between 0.10 and 0.90. It never contacts OpenRouter. The two local POSTs above happened with an unchanged quota, which confirms it.

## Re-estimated calls for `decisions.py --dev` (32 cases)

- App: 32 replies through Gemini (`LLM_BASE_URL` is `generativelanguage.googleapis.com`), nominally 1 counselor + 2 planner calls per case. `app_requests(32)` returns `[]`, so 0 OpenRouter free requests.
- Decider: 32 calls, one batched request per case. They DO consume the free-model quota (one call showed a delayed decrement from 50/50 to 49/50). Preflight: `OpenRouter free requests needed: 32 (Decider 32). Quota left: 49/50.` — passes, leaving 17 after the run.
- Local Ollama: 0–11 per case, only for uncertain checks. Not counted, not sent to OpenRouter.
- Quota preflight number: 32 needed vs 49 left.

Separate `run_judges.py` round: judge A is a free OpenRouter model, so `check_openrouter_quota` reserves `2 * 4 * (1 + 1) * 32 = 512` calls (two grades per case, four attempts, one retry). Judge B and the app use Gemini and add 0. Preflight: 512 needed vs 50 left → blocked. That runner has no per-case batching; it is a different estimate from the 32 above.
