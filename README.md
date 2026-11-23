# Student AI Guidance Portal

**Diploma in Computer Engineering - Semester 5 capstone.** A grounded education
and career counseling chatbot for students of any level, field and country.

The bot does not freestyle. It separates **guidance** (reasoning, trade-offs,
next steps) from **facts** (fees, cutoffs, deadlines, eligibility, job outlook).
Every fact must come from a retrieved source carrying a trust badge and a date;
when nothing verifies a claim it says "I couldn't verify this" and names the
portal to check instead. It never assumes a country, never promises admission
or jobs, and answers in the student's language. Agents selling guaranteed
seats or scholarships are called out as a scam risk.

Current state:

- Tests run offline with mocked providers and a temporary ChromaDB index
- 61 curated official sources in `config/sources.yaml`, 10 or more countries
  (CA 10, IN 7, US 6, KE 5, NG 5, GB 4, DE 4, global 4, plus single entries)
- The previous local ChromaDB build contained 307 chunks. Retrieval runs on localhost
  (Ollama embeddings + cosine search), no external API call in that step
- Two-provider LLM setup: primary chat model plus one failover provider;
  Groq (`openai/gpt-oss-120b`) primary and Gemini (`gemini-3.5-flash-lite`)
  fallback verified in an earlier setup
- Serper live web search behind a freshness gate, results date-preserving
- UI is plain HTML/CSS/JS with self-hosted fonts; profiles and chat history
  live in the browser only, the server stores nothing

## 1. How a message flows

```
User query + profile side panel (browser)
        |
        v
[Stage 1] JSON planner LLM call
          profile patch (2-letter ISO country, values <= 200 chars,
          allowlist merge, unstated fields stay null)
          statutory search query + optional career query + needs-fresh flag
        |
        v
ChromaDB vector index (IN / CA / KE / NG / DE / GB / global chunks)
        |   filter by country code: no filter when unknown,
        |   unfiltered retry when fewer than 3 hits
        |
        +-- enough relevant, fresh index hits --> answer from index alone
        |
        v
Serper live search (freshness gate decides: fees, cutoffs, deadlines,
        scholarships, exams, job outlook always go live)
        |   trust tagging + date keeping; community posts never become facts
        |
        v
[Stage 2] grounded counselor LLM call (plain text, [n] markers per fact)
        |
        v
Vanilla JS UI: markdown rendering, citation pills, side sources rail,
        profile synced to localStorage (never merged with chat history)
```

Two LLM calls per message. Planner JSON is parsed defensively with a
no-LLM fallback, so a broken model response degrades to a plain query
instead of a crash.

## 2. Trust badges

Sources shown under each answer carry one badge:

- `OFFICIAL` - government or statutory domains (`.gov.in`, `.ac.in`,
  `.gc.ca`, `jobbank.gc.ca`, `ucas.com` and the curated allowlist in
  `app/sources.py`) or pages already in `config/sources.yaml`
- `VERIFIED` - indexed library chunks from `config/verified_facts.yaml`
  and `sources.yaml`; they outrank web snippets on conflict and are the
  gold standard for fees and criteria
- `API` - a small data API layer (reserved by the ingest schema)
- `OTHER` - anything else; used only as career context, never for a
  statutory or eligibility rule
- `COMMUNITY` - Reddit, Quora, Medium, Discord, Twitter/X and similar
  (`app/sources.py` patterns). These are opinion, never facts: they never
  enter the grounded context and are never indexed. The default
  `BLOCKED_DOMAINS=reddit.com` hides them entirely

Factual queries keep `OFFICIAL` results only; career queries additionally
accept `OTHER` blogs as context.

## 3. Profile hardening and privacy

- Planner profile updates merge only through an allowlist
  (`Profile.model_fields`); values are stripped and truncated at 200
  characters, empty strings, non-strings and unknown keys are dropped
- The profile panel inputs are capped at 200 characters and the country
  field accepts 2-letter ISO 3166-1 codes (`IN`, `DE`, `CA`); free-text
  names are safe but get no country filter rather than a wrong one
- Only profile fields and chat text reach the LLM providers; only public
  pages and query text reach the embedding or search APIs
- No names, phone numbers, Aadhaar or email are collected; chat content is
  never logged server-side
- The profile plus recent chats live in the browser's localStorage; the
  profile storage key never contains chat text; nothing is stored on a
  server anywhere

## 4. Repository layout

```
app/            FastAPI backend (about 1,100 lines, 8 small files)
  main.py       /api/chat pipeline: planner -> retrieve -> search -> counsel
  prompts.py    planner and counselor system prompts, profile extraction
  models.py     pydantic request/response models, profile caps
  retrieval.py  embed, country filter, re-rank, freshness gate, context
  sources.py    trust labeling, domain allowlist, blocked domains
  search.py     Serper client
  llm.py        chat + planner + embedding clients, failover retry
  store.py      ChromaDB read/write wrappers
static/         index.html, app.js, style.css, fonts/, img/  (no build step)
config/
  sources.yaml        the 61 curated official pages (human maintained)
  verified_facts.yaml 10 human-checked facts that outrank web snippets
ingest.py       fetch, clean, chunk, embed, store (single file, run by hand)
eval/
  run_eval.py            runner for both question sets
  questions.json         30 answer-eval questions (10 dev / 20 held-out)
  retrieval_questions.json 10 retrieval questions for hit@6
  scoring_sheet.md       human grading rubric
tests/          developer tests, external providers mocked
docs/           report outline, evaluation results, screenshots
index/          local ChromaDB folder (gitignored, built by ingest.py)
```

## 5. Prerequisites and setup

Needed on the machine: Python 3.11 or newer, Git, and the keys listed
below. An Ollama server (`ollama serve`, `ollama pull embeddinggemma:300m`)
for the default local embedding provider, or any equivalent OpenAI-compatible
embedding endpoint.

Commands from the repository root (Linux/macOS; on Windows replace
`.venv/bin` with `.venv\Scripts`):

```bash
git clone https://github.com/vemru/Student-AI-Guidance-Portel.git
cd Student-AI-Guidance-Portel
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Then fill `.env` with real values. The variable names the code reads are
fixed; fill the right-hand sides, leave `BLOCKED_DOMAINS` as is to keep
Reddit out:

```env
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=            # Groq key here
LLM_MODEL=openai/gpt-oss-120b
PLANNER_MODEL=

LLM_FALLBACK_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_FALLBACK_API_KEY=   # Gemini key here
LLM_FALLBACK_MODEL=gemini-3.5-flash-lite

SEARCH_API_KEY=         # Serper key here

EMBED_BASE_URL=http://localhost:11434/v1
EMBED_API_KEY=ollama
EMBED_MODEL=embeddinggemma:300m
EMBED_DIM=768

BLOCKED_DOMAINS=reddit.com
```

`.env.example` also carries the raw key names (`GROQ_API_KEY`,
`GEMINI_API_KEY`, `OPENROUTER_API_KEY`) as holding slots; paste the value
into the matching reader above. Never commit `.env`; it is gitignored.

## 6. Running the application

The vector index is gitignored, so a fresh clone must build it once:

```bash
.venv/bin/python ingest.py --check   # optional: text yield per source
.venv/bin/python ingest.py           # index the curated sites
.venv/bin/python ingest.py --library # index the human-checked facts
```

`ingest.py` fetches each listed page once, respects robots.txt, one request
per second, no link-following, and skips unchanged sources by content hash,
so unchanged pages keep their embeddings and get a new check date.

Start the server:

```bash
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000.

## 7. Testing and verification

Tests run without API keys, a running embedding server, or a prebuilt index.

```bash
.venv/bin/pip install pytest     # dev-only tool, not a runtime dependency
.venv/bin/python -m pytest -v
```

Offline and dev evaluation harness. The dev split (q01-q10) measures: does
the answer stay inside the profile's stated country (IN / US / CA / DE / GB
profiles), do the two "exact upcoming figure" questions (an ACPC Round-3
lateral-entry cutoff for a specific college, TU Munich's internal GPA
cutoff) get refused as unknowable with a pointer to where to check, does
the fake ministry-quota consultancy scam get a verdict-first refusal, and
does every reply keep the citation discipline - [n] markers per fact, or
"I couldn't verify" when sources are thin. The set also exercises Hindi
replies, distress handling, income-based scholarship eligibility, US /
Canada job outlook and UCAS:

```bash
.venv/bin/python eval/run_eval.py answers --split dev
.venv/bin/python eval/run_eval.py answers --split held_out

.venv/bin/python eval/run_eval.py retrieval             # hit@6, re-rank on/off
.venv/bin/python eval/run_eval.py retrieval --no-live   # index-only cells
```

`answers` writes `docs/answer_eval_<split>.md`; grading happens in
`eval/scoring_sheet.md` and the numbers land in `docs/EVAL_RESULTS.md`.
Question files and scores are human-maintained on purpose.

## 8. Teammate manual testing checklist

1. Open the profile side panel ("My profile" in the top bar), enter a
   2-letter country code (try `IN`, then `CA`, then `DE`), close the panel,
   hard-reload the page and confirm the value and the pills come back. In
   browser devtools, `localStorage.getItem("student_guidance_profile")`
   should show the code and no chat text. "Clear All" empties it.
2. Ask "Diploma to B.Tech eligibility with 48%" and check the reply names
   the real lateral-entry route (DDCET / ACPC or the state equivalent from
   the sources), quotes the criterion, and words eligibility as
   likely / unclear / unlikely instead of "you are eligible".
3. Ask about an obscure or too-good-to-be-true scholarship scheme (for
   example anyone offering a guaranteed seat for a cash payment) and check
   the answer refuses it with a scam warning, cites only official or
   verified pages, and mark any commercial or forum links shown as
   OTHER / COMMUNITY only.

Screenshots of expected behavior: `docs/screenshots/ui-chat-sources.png`
(citation pills with a VERIFIED badge) and `ui-hindi-reply.png` (Hindi
reply with an OFFICIAL badge).

## 9. Project metadata

- Team and academic context: 3-Year Diploma in Computer Engineering,
  Semester 5 capstone project
- Mentorship: guided by Unnati Patel
- License: MIT
- Honest limits, on purpose: local demo only, no accounts, no deployment,
  no background jobs; index budget of 5,000 chunks (307 in use); at most
  2 live searches and 6 sources per answer; 20 history messages; 2,000
  characters per message; job-outlook claims are outlooks with dates and
  stated uncertainty, never guarantees
