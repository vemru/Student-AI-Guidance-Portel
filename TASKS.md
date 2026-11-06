# TASKS.md — Phased plan (do ONE phase, then STOP)

Rules: `AGENTS.md`, `CODE_STYLE.md`. Scope: `PRD.md`. Code layout and flow: `ARCHITECTURE.md`. Data: `DATA_PLAN.md`.
After each phase: run your own checks, update `STATUS.md`, **leave changes uncommitted**, report with a suggested one-line commit message, **wait for "next phase"**. The human reviews the diff and commits.
Target: ~6 weeks part-time. (HUMAN) = needs you personally.

Build order follows the real flow: **index and retrieval first, live search second.**

---

## Phase 0 — Skeleton + decisions (1 day)
- [ ] Repo structure, `requirements.txt`, `.gitignore` (per `CODE_STYLE.md` §7), `.env.example`
- [ ] `GET /health`, README run instructions
- [ ] (HUMAN) lock the decisions listed in `STATUS.md` ("Lock these BEFORE Phase 1"): providers, embedding model, search API with published dates verified
- [ ] (HUMAN) start `config/sources.yaml`; test the first 10 URLs with the extractor
**Done when:** server starts, health check responds, decisions are filled in `.env`. **STOP.**

## Phase 1 — Counselor core + planner (4 days)
- [ ] `models.py`, `prompts.py` (answer rules + planner prompt, `ARCHITECTURE.md` §1 and §5), `llm.py` (`ask`, small JSON-parse helper with retry + no-LLM fallback)
- [ ] `POST /api/chat`: planner → answer (plain text, no data yet) → `{answer, sources: [], profile_update}`; input limits
- [ ] Quick dev checks in `tests/` (outside the app), LLM mocked: bad JSON, fenced JSON, missing keys, fallback
- [ ] (HUMAN) try 10 questions from different levels/languages by curl
**Done when:** curl gives sensible counselling for a class-10, a BCom and a CSE student; location is asked when missing; the planner survives a model that wraps JSON in backticks. **STOP.**

## Phase 2 — Index + retrieval (database first) (6 days)
- [ ] `embed()` in `llm.py`, `store.py` (cosine, metadata incl. `embed_model`)
- [ ] `ingest.py` (single file) per `DATA_PLAN.md` §4, incl. `--check` mode (prints extracted characters per source), robots.txt, 1 req/s, content-hash skip, failures never stop the run
- [ ] `retrieval.py`: embed → filter (**no country filter if country unknown; retry unfiltered if < 3 results**) → re-rank → gate decision (`needs_live` true/false). Live search is NOT built yet; the gate result is just passed on
- [ ] Wire retrieval into the chat flow: numbered context + [n] citations → `sources[]`
- [ ] Quick dev checks in `tests/`: chunking, metadata present, hash-skip, re-rank order, filter fallback
- [ ] (HUMAN) `sources.yaml` with 10 real official sources from ≥3 countries; `eval/retrieval_questions.json` with 10 questions + expected URLs
**Done when:** `python ingest.py` builds the index and ≥ 7/10 retrieval questions hit@6 (script prints it). **STOP.**

## Phase 3 — Live search + labels + job outlook (5 days)
- [ ] `search.py` (one provider, keeps published dates), `sources.py` (labels, ranking, BLOCKED/COMMUNITY handling)
- [ ] Gate → live search using the **planner's queries** (≤ 3 calls), merged with index chunks into the same numbered context
- [ ] Job-outlook behaviour: always live; prefer last 12 months; keep dates
- [ ] Quick dev checks in `tests/`: labelling, ranking, caps, blocked domain, no-source path, search failure → answer from index
**Done when:** a fees/scholarship question and a "will I get a job if I do X?" question return cited, dated answers; an unanswerable one returns "couldn't verify"; a Hindi question produces sensible English/local-language search queries. **STOP.**

## Phase 4 — Chat UI (3–4 days)
- [ ] `static/` chat page: messages, input, editable profile panel
- [ ] Sources under each answer with label badges (Official / API / Community / Other / Verified) and dates
- [ ] Loading + error states, mobile-friendly, `textContent` only
**Done when:** demo steps in `PRD.md` §8 work in the browser. **STOP.**

## Phase 5 — Grow the data + evaluate (HUMAN-led, 1.5–2 weeks)
- [ ] Grow `sources.yaml` to ~60 sources (≥5 countries, ≥5 fields incl. non-engineering); add 2–4 APIs after checking their terms. Check each with `--check`
- [ ] (HUMAN, not the agent) write 30 answer-eval questions: ≥5 levels, ≥5 fields, ≥5 countries, ≥2 languages, ≥6 job-outlook, 5 unknowable, 3 distress, 3 scam-style
- [ ] **Split them: 10 "dev" questions you may use while tuning the prompt and thresholds, 20 "held-out" you do not look at until the end.** Report the held-out score
- [ ] Grow retrieval eval to 20 questions; compare hit@6 with/without re-rank and with/without live search
- [ ] Agent writes only `eval/run_eval.py` and an empty `scoring_sheet.md` template (rubric: no invented facts · cited · honest on unknowns · helpful · right language)
- [ ] (HUMAN) score, fix data/prompt/thresholds (not architecture), re-run
**Done when:** results meet `PRD.md` §9, or gaps are documented in `docs/EVAL_RESULTS.md`. **STOP.**

## Phase 6 — Optional upgrades (only if the eval shows a need and the human approves)
- [ ] Keyword boost for acronyms/exact names
- [ ] Write-through: official pages used in live answers get ingested
**STOP.**

## Phase 7 — Polish + report (4 days)
- [ ] README with screenshots; `docs/REPORT_OUTLINE.md` (intro, literature, design, data pipeline, evaluation, limitations, ethics, future scope)
- [ ] Future scope = everything in `PRD.md` §7 plus the Reddit situation explained
- [ ] Final checklist in `STATUS.md` ("Before final submission")
- [ ] Profile hardening (country code, planner output checks, panel persistence)
**Done when:** a fresh clone runs from the README alone (ingest + run). **Project complete.**

---

## Parked ideas (do not build; write them here instead)
