# Student AI Guidance Portal

An education and career guidance chatbot for students of any level, field and
country. The bot separates **guidance** (reasoning, pros and cons, next steps)
from **facts** (fees, cutoffs, deadlines, eligibility, job outlook). Facts come
only from retrieved sources — a local index of official pages, plus live web
search — and every fact carries a citation with a trust label
(OFFICIAL / API / VERIFIED / COMMUNITY / OTHER) and a date. When a fact cannot
be verified the bot says "I couldn't verify this" and names where to check.
It never assumes a country and answers in the student's language.

## How it works (one message)

1. A planner LLM call reads the last few messages and the profile and returns
   JSON: profile update, topic, needs-fresh flag, and 1–3 search queries.
   Bad or fenced JSON is retried once, then a no-LLM fallback builds the query.
2. The query is embedded and searched against the local ChromaDB index
   (`python ingest.py` builds it from `config/sources.yaml`). Results are
   filtered by country (no filter if unknown; unfiltered retry if too few),
   re-ranked (0.70 relevance + 0.15 recency + 0.15 source priority), capped at
   6 sources, and a freshness gate decides whether live search is needed.
3. Live search (at most 3 calls per answer) adds recent results. Each result
   keeps its published date and trust label. Reddit and forum pages are shown
   as opinion links only — never stored, embedded, or used for facts.
4. An answer LLM call writes plain text. Each fact gets an [n] marker, and the
   backend turns cited markers into the source list shown in the chat UI.

Two LLM calls per message. The profile and chat history live in the browser;
the server stores nothing.

## Run from a fresh clone

Linux/macOS commands; on Windows replace `.venv/bin` with `.venv\Scripts`.
Python 3.11 or newer is required.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env           # fill in the keys below with a text editor
.venv/bin/python ingest.py     # builds index/ from config/sources.yaml
.venv/bin/uvicorn app.main:app # serves http://127.0.0.1:8000
```

Then open http://127.0.0.1:8000 in a browser. `ingest.py` fetches each listed
page once (robots.txt respected, one request per second, no link-following) and
chunks + embeds the text into the local index. Run `.venv/bin/python ingest.py --check`
first if you want to see how much text each source produces. To refresh data,
run ingest again: unchanged sources are skipped by content hash.

Keys for `.env` (details in `.env.example`):

- `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` — one OpenAI-compatible chat provider
- `PLANNER_MODEL` — optional cheaper model for the planner call (defaults to `LLM_MODEL`)
- `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_MODEL` — optional
  second chat provider; when all three are set, `ask()` retries once there after a
  provider-side failure (402/429/5xx, timeouts, connection errors, empty choices)
- `EMBED_BASE_URL`, `EMBED_API_KEY`, `EMBED_MODEL` — one multilingual embedding
  model; changing it means deleting `index/` and re-ingesting everything
- `SEARCH_API_KEY` — one web-search provider
- `BLOCKED_DOMAINS` — optional comma list, e.g. `reddit.com` to hide a domain

## Evaluate

The question files (`eval/retrieval_questions.json`, `eval/questions.json`)
and the scores in `docs/EVAL_RESULTS.md` are human-maintained. The runner:

```bash
.venv/bin/python eval/run_eval.py retrieval             # hit@6: re-rank on/off x live on/off
.venv/bin/python eval/run_eval.py retrieval --no-live   # index-only cells, no search API calls
.venv/bin/python eval/run_eval.py answers --split dev   # 10 tuning questions
.venv/bin/python eval/run_eval.py answers --split held_out  # final only
```

`answers` runs the real pipeline and writes `docs/answer_eval_<split>.md`;
grade those answers in `eval/scoring_sheet.md` and record numbers in
`docs/EVAL_RESULTS.md`. Developer tests: `.venv/bin/python -m pytest tests/ -q`.

## Folders

- `app/` — FastAPI app: routes, planner, retrieval, search, prompts, models
- `static/` — plain HTML/CSS/JS chat page (no build step)
- `config/sources.yaml` — human-maintained list of indexed sources
- `ingest.py` — fetch, clean, chunk, embed, store (single file, run by hand)
- `index/` — local ChromaDB folder (gitignored)
- `eval/` — human-written question files, runner, scoring sheet
- `docs/` — report outline and evaluation results
- `tests/` — developer checks that mock the LLM and search

## Screenshots

### Guidance & Lateral Entry with Cited Sources
![Guidance with Cited Sources](docs/screenshots/ui-chat-sources.png)

### Multilingual Support (Hindi Scholarship Guidance)
![Multilingual Support](docs/screenshots/ui-hindi-reply.png)

## Hard limits (on purpose)

- Index capped at 5,000 chunks; one local ChromaDB folder; no other database.
- At most 3 searches and 6 sources per answer; 20 history messages; 2,000
  characters per message.
- Freshness: admission/scholarship/fees data 30 days, exams 60, API data 90;
  job-outlook answers always use recent, dated live sources — an outlook,
  never a promise of admission, a job or a salary.
- Eligibility answers use likely / unclear / unlikely plus the quoted
  criterion. Agents selling guaranteed admission or scholarships are called out.
- Distress messages get warmth first and a pointer to a trusted person or
  counselor; the bot does not diagnose.
- Community content is opinion: links and snippets only, never indexed.
- Privacy: only profile fields and chat text reach the providers; only public
  pages and query text are embedded; no names, phones, Aadhaar or email are
  collected, and chat content is never logged.
- No accounts, no deployments, no schedulers or crawlers — a local demo.
