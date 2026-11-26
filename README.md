# Student AI Guidance Portal

A college capstone demo: an AI counselor for students at any level, field and
country. It gives guidance on courses, colleges, scholarships and career paths,
and cites sources for every fact. When evidence is thin it says what it could
not verify. There are no accounts and no server-side chat history: the profile
and chat stay in the browser.

## Setup

Python 3.11 or newer. Embeddings run locally in Ollama, so start it once with
`ollama serve` and `ollama pull embeddinggemma:300m`. The chat and web search
need API keys; fill them in `.env` using `.env.example` as the template.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
.venv/bin/python ingest.py
```

The last command builds `index/`, which is gitignored, so a fresh clone needs
it once. `ingest.py --check` reports text extracted per source; `--library`
adds the human-checked facts. Ingest fetches each listed page once, respects
robots.txt, waits one second between requests and follows no links.

## Run

```bash
.venv/bin/uvicorn app.main:app --reload --port 8000
```

`python -m uvicorn app.main:app --reload` works too. Open http://localhost:8000.

## How a message flows

A planner call reads the recent chat and profile, then the app queries the
local ChromaDB index. A freshness gate decides whether to call live web search
for current facts or weak local evidence. A second call writes the answer in
plain text with `[n]` markers, which the UI turns into source cards. If the
planner fails, the counselor answers without retrieved sources. Sources carry
badges (official, library, API, other, community); community posts are opinion
and never become facts.

## Layout

- `app/` — FastAPI route, prompts, LLM clients, retrieval, source labeling, ChromaDB wrapper
- `ingest.py` — fetch, clean, chunk, embed, store; run by hand
- `config/` — human-maintained source list and verified facts
- `static/` — plain HTML/CSS/JS, no build step
- `tests/`, `eval/`, `evals/` — developer checks and evaluation harnesses
- `docs/` — report outline and results

## Tests and evaluation

The test suite uses mocked providers, so it runs offline. The evaluation
runners also work offline with `--no-live` where noted.

```bash
.venv/bin/pytest -q                                     # 116 passed
.venv/bin/python eval/run_eval.py retrieval
.venv/bin/python eval/run_eval.py retrieval --no-live
.venv/bin/python eval/run_eval.py answers --split dev
.venv/bin/python eval/run_eval.py answers --split held_out
```

`answers` writes `docs/answer_eval_<split>.md`. Question files and scores are
human-maintained. Results and grading live in `docs/EVAL_RESULTS.md` and
`eval/scoring_sheet.md`.

## Limits

Local demo only: no accounts, no deployment, no background jobs. At most 3 live
searches and 6 sources per answer, 20 history messages, 2,000 characters per
message, and a 5,000-chunk index budget. Job-outlook answers are dated outlooks
with stated uncertainty, never promises. See `STATUS.md` for the current review
state.

## Known gaps

- Thin Gujarat coverage
- Held-out evaluation not run yet
- 65 judge flags unreviewed
