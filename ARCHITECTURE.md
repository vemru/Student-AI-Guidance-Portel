# ARCHITECTURE.md

Small on purpose. Data details live in `DATA_PLAN.md`; this file is the code layout.

## 1. Flow

```
Chat UI ──POST /api/chat {messages, profile}──▶ FastAPI (main.py)
   1. PLANNER  llm.plan (returns JSON) → profile updates, search country, queries, freshness
   2. RETRIEVE retrieval.py ─▶ llm.embed() ─▶ store.py (ChromaDB)   ← index built by ingest.py
   3. GATE     plain Python: is the index enough, or do we need live search?
   4. LIVE     search.py (planner's queries, ≤3 calls) ─▶ sources.py (label + rank)   [only if gate says so]
   5. ANSWER   prompts.py builds system prompt + numbered context ─▶ llm.ask → plain text with [n] citations
   6. REPLY    {answer, sources[] (only the cited ones), profile_update}
```
Order matters: **database first, live search second.** Two LLM calls per message
(planner + answer). The planner may use a cheaper model (`PLANNER_MODEL`).

### Planner (step 1)
- Input: the last ~4 messages + the current profile. Output JSON only:
  `{"profile_update": {...}, "question_breadth": "broad|specific", "missing_info": [], "topic": "...", "needs_fresh": true/false, "search_query": "...", "search_country": null, "market_query": "..."}`
- Breadth and up to two relevant unknowns guide the counselor's choice between an options map and a focused answer.
- `profile_update` records newly stated profile details. The question's `search_country` takes precedence for retrieval when the student asks about a different country.
- `search_query` targets the official authority. An optional `market_query` targets recent labor data, and the app can make a final date-bounded search when earlier market results provide no usable evidence.
- Parsing (`llm.py`): strip fences and parse the JSON. After a failed parse, retry once. If the planner still fails, send the chat to the counselor without retrieval or profile updates.
- Only the planner returns JSON. The final answer is **plain text** with `[n]` markers, so a weak or free model can't break it by wrapping JSON in backticks.

## 2. Repo structure

```
student-guidance-portal/
├── AGENTS.md  CODE_STYLE.md  PRD.md  TASKS.md  ARCHITECTURE.md  DATA_PLAN.md  STATUS.md  README.md
├── requirements.txt  .gitignore  .env.example
├── app/
│   ├── main.py        # routes, static mount, input limits
│   ├── models.py      # Profile, ChatRequest, ChatResponse, Source, Chunk
│   ├── prompts.py     # system prompt (heart of the project)
│   ├── llm.py         # two functions: ask(...) and embed(texts), same OpenAI-compatible client
│   ├── store.py       # ChromaDB queries and safe index replacement
│   ├── retrieval.py   # embed → query → re-rank → freshness gate
│   ├── search.py      # ONE function: web_search(query) -> results (ONE provider)
│   └── sources.py     # label_source(url), rank, BLOCKED/COMMUNITY domain lists
├── ingest.py             # one file: fetch (robots.txt, rate limit) → clean → chunk → embed → store. python ingest.py [--only ID] [--check]
├── config/sources.yaml   # human-maintained source list
├── index/                # ChromaDB folder (gitignored)
├── static/               # index.html app.js style.css
├── tests/                # dev checks, outside the app (see CODE_STYLE.md §9)
├── eval/                 # questions.json, retrieval_questions.json, scoring_sheet.md, run_eval.py
└── docs/                 # REPORT_OUTLINE.md, EVAL_RESULTS.md
```
No other folders. No `utils/`, `core/`, `services/`, `helpers/`. Working notes (AGENTS, CODE_STYLE, TASKS, STATUS) sit in the repo root.

## 3. `.env.example`

```
LLM_BASE_URL=        # e.g. OpenRouter or Gemini's OpenAI-compatible endpoint (check provider docs)
LLM_API_KEY=
LLM_MODEL=
PLANNER_MODEL=       # optional cheaper model for the planner call; defaults to LLM_MODEL
LLM_FALLBACK_BASE_URL=
LLM_FALLBACK_API_KEY=
LLM_FALLBACK_MODEL=
EMBED_BASE_URL=      # may equal LLM_BASE_URL
EMBED_API_KEY=
EMBED_MODEL=         # ONE model; changing it means re-ingesting everything
SEARCH_API_KEY=
BLOCKED_DOMAINS=     # comma list, e.g. reddit.com to hide it entirely
```

## 4. Source labelling (`sources.py`, small and deterministic)

- `OFFICIAL`: **global patterns** for government and education domains (e.g. `.gov`, `.gov.xx`, `.gob.xx`, `.go.xx`, `.nic.in`, `.edu`, `.edu.xx`, `.ac.xx`) plus a human-maintained allowlist (exam bodies, labour-statistics offices, regulators from any country). No default country.
- `COMMUNITY`: forums/social (e.g. reddit.com) — **links + search snippet only**, never ingested or embedded, never used for facts.
- `OTHER`: everything else (news, blogs, coaching sites).
- The chat route selects official live results for the question's jurisdiction or global scope. It keeps available publication dates and requires recent dated live evidence for job outlook. The counselor receives up to six sources.

## 5. Prompt rules (`prompts.py`)

1. You are a supportive, honest education & career counselor for students of any level, field and country.
2. Ask where the student lives and where they could study or work; never assume a country. Ask at most 2 short clarifying questions when needed; otherwise answer.
3. Compare options with pros/cons and a next step; the student decides.
4. **Facts** (fees, cutoffs, deadlines, eligibility, rankings, amounts, dates, salaries, hiring trends) only from the numbered context. Otherwise say "I couldn't verify this" and name where to check. Never from memory.
5. Cite facts as [n]; mention "last checked" for indexed chunks past TTL.
6. COMMUNITY items are opinions: say "some students report…", never as fact.
7. Eligibility: likely / unclear / unlikely + the quoted criterion. Never "you are eligible".
8. **Job outlook**: demand trend, evidence with dates, in-demand skills, risks, alternatives, confidence. An outlook, never a promise.
9. Accept questions in any language and reply in English.
10. Distress → warmth first, then practical options; suggest a trusted person or counselor.
11. Warn about agents who take money for guaranteed admission/scholarships.
12. Answer in plain text (no JSON). Put the citation number in square brackets right after each fact, like [2]. The backend reads those markers to build `sources[]`.

## 6. Fixed decisions

| Decision | Choice |
|---|---|
| Storage | ChromaDB (embedded) for chunks; nothing else; no server-side chat storage |
| Backend | FastAPI |
| Frontend | Plain HTML/JS, no build step |
| LLM / embeddings | OpenAI-compatible client, provider via `.env` |
| Search | ONE provider behind `search.py` |
| Ingest | Manual CLI, no scheduler, no link-following crawler |
| Deploy | Local run for the demo |

## 7. Failure behaviour and caps

- Embedding or index failures trigger live search. If search fails, the counselor can use the remaining index evidence. If both chat providers fail, the API returns a retryable error.
- Planner returns bad JSON → retry once, then the no-LLM fallback in §1. Never crash.
- No source → honest "couldn't verify" (test it).
- Caps: 3 searches/answer, 6 sources, 20 history messages, 2,000 chars/message, 5,000 chunks in the index.

## 8. Security & privacy

Validate input (pydantic) · render with `textContent` · keys only in `.env` · never log chat content · no PII collected · only public documents are embedded.
