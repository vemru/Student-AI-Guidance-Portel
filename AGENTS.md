# AGENTS.md — Rules for any AI coding agent working on this repo

Read this fully before every session, then `CODE_STYLE.md`, `PRD.md`, `TASKS.md`, `ARCHITECTURE.md`, `DATA_PLAN.md`.
If something you are about to do conflicts with this file, **stop and ask the human**.

## 1. What this project is (and is not)

A **college final-semester project**: an AI counselor chatbot for students of
**any level, field and country** — school, diploma, UG, PG, working. It gives
personalised guidance and cites sources for every fact.

Wide **audience** does not mean wide **engineering**. The project stays small
because the LLM + a search tool + a careful prompt do the work. It is **not** a
production system, a verification platform, a crawler, or a research project.
A working, understandable demo beats a "complete" system. The student must be
able to explain every line in a viva.

## 2. Prime directive

> Build the **smallest thing** that satisfies the current task in `TASKS.md`.
> Do not build anything that is not in `TASKS.md`.

Before writing code ask: "Is this in the current task?" If no, don't. Put the idea
under "Parked ideas" in `STATUS.md`.

**Never narrow the audience.** No default country, state or city anywhere. Do not hard-code stages, degrees, streams or
regions into code or prompts. If you catch yourself writing `if stage == ...`
or a list of allowed courses, stop: the LLM handles that.

## 3. Hard limits (never exceed without explicit human approval)

**Stack is fixed (see `DATA_PLAN.md` §1):** Python 3.11+, FastAPI, plain HTML/CSS/JS frontend served by
FastAPI, the `openai` SDK used as an OpenAI-compatible client (provider via `.env`),
ChromaDB (embedded, local folder) as the only database, `trafilatura` for HTML→text,
`pyyaml`, `httpx`, and ONE web-search API. Nothing else.

**Size limits**
- `app/`: max 1,500 lines. `ingest.py`: max ~250 lines. Files under ~200 lines, functions under ~30. Excluding tests and data files.
- Style and over-engineering rules are in `CODE_STYLE.md`; they are as binding as this file.
- Eval set: exactly as `TASKS.md` says (30 questions, written by the human).
- No new top-level files/folders beyond `ARCHITECTURE.md`.
- `STATUS.md`: max 40 lines; rewrite, don't append forever.

**Forbidden unless the human explicitly asks in the current message**
- Link-following crawlers, scrapers beyond fetching the human-listed URLs once per ingest, cron jobs, schedulers, background workers, queues
- Document hashing / "evidence" / provenance / audit-trail systems
- Any database other than the embedded ChromaDB (no Postgres, SQL, ORM, Alembic/migrations), server-side chat storage
- LangChain/LlamaIndex or agent frameworks, rerank models, BM25/hybrid search (unless eval proves a need and the human approves)
- Reddit API access or scraping of any kind; storing or embedding Reddit/community text
- Docker/Kubernetes, CI pipelines, cloud deployment
- Authentication, accounts, rate-limiting systems, caches
- Rewriting git history, `git filter-repo`, force-push
- New dependencies (ask first, one sentence why)
- Refactoring working code "for cleanliness" when no task asks for it
- Abstraction layers for fewer than 3 real use cases

## 4. How to work

1. One phase at a time. Never start the next phase.
2. Small changes; prefer editing existing files.
3. Run tests and the app after each task. Don't claim it works unless you ran it.
4. When "Done when" is met: **STOP**. Update `STATUS.md`, leave the changes uncommitted, report (with a suggested one-line commit message), and wait for "next phase".
5. If unclear, ask **one** short question rather than guessing.
6. If work is growing past the limits, stop and tell the human.

## 4a. Tests (dev only)

- Tests are your private checking tool. They live in `tests/`, outside the app, and the app never imports them. They stay in the repo during development so a teammate can run them; the human decides what to keep at submission.
- No test-only code inside `app/` or `ingest.py` (no flags, fake modes or mock classes).
- Keep them few and quick. Mock `llm.py` and `search.py` from inside the test files.
- **Do not add useless tests.** Never add tautological tests, mock-echo tests, duplicate permutations, or brittle prompt-prose substring greps. Add a test only for a real bug regression, safety/citation invariant, or nontrivial branching logic not already covered.
- **Fix or delete flaky tests immediately.** No real `sleep()`, no live network/LLM calls in unit tests; put slow integration checks in `.github/workflows/outer-loop.yml`.
- **Respect semantic CI selection.** Comment-only, whitespace-only, and docs-only edits must not trigger fresh test runs.

## 4b. What is the human's work (never write these yourself)

- Eval questions, expected answers and expected sources (`eval/*.json`): written by the human. You may write the runner script and an empty template only. The human also keeps some questions unseen while tuning (see `TASKS.md` Phase 5).
- `config/sources.yaml` entries and the official-domain allowlist.
- Scores, results and conclusions in `docs/EVAL_RESULTS.md`.

## 5. Data honesty (most important rule)

- You must NOT write facts (fees, cutoffs, deadlines, eligibility, rankings,
  amounts, dates, college names) into code, prompts, tests-as-truth or data files
  from your own memory. Facts come from search results at runtime, or from the
  human-verified library.
- The prompt must make the model separate **guidance** (reasoning, allowed) from
  **facts** (sources only), and say "I couldn't verify this" when no source exists.
- `config/sources.yaml` entries (URLs, countries, topics) and the official-domain allowlist are supplied or approved by the human, and must cover any country, not one region. The agent never invents URLs, API names or API fields; it asks.
- Every indexed chunk must carry `source_url`, `fetched_at`, `embed_model`. Changing the embedding model means wiping and re-ingesting `index/`.
- Ingest politely: respect robots.txt, max 1 request/second, no link-following.
- **Job-outlook claims** (demand, hiring trends, salaries, layoffs, "is X worth it") come only from recent, dated sources found at runtime. Never from model memory, and never written into code, prompts or tests as truth. If sources are old or thin, the bot says so.

## 6. LLM and safety rules

- All LLM calls go through `app/llm.py` (`ask`, `embed`); all searches through `app/search.py`. Tests mock both.
- Two LLM calls per message: a planner (JSON, parsed defensively with a no-LLM fallback) and the answer (plain text with [n] citations). Only the planner returns JSON.
- Eligibility answers: likely / unclear / unlikely + the quoted criterion. Never "you are eligible", never guarantee admission, scholarships, jobs, salaries or results. Job outlook is an outlook with evidence, dates and stated uncertainty.
- Distress messages: warm and practical first; suggest a trusted person or school/college counselor. Do not diagnose.
- Warn about agents who take money for guaranteed admission or scholarships.
- Reply in the student's language.
- Send only profile fields + chat text to the LLM, and only public documents + query text to the embedding API. Never log chat content. Never collect names, phone, Aadhaar or email.
- Community content (forums, Reddit) is opinion: links/snippets only, never facts, never indexed.
- Caps: 3 searches/answer, 6 sources, 20 history messages, 2,000 chars/message, 5,000 chunks in the index.

## 7. Git and secrets

- Do **not** run `git add`, `commit`, `push`, `reset`, `rebase` or change git config. Read-only commands (`status`, `diff`, `log`) are fine. The human reviews the diff and commits.
- In your report, suggest one-line commit messages (style in `CODE_STYLE.md` §6).
- If the human ever asks you to commit: never add `Co-authored-by`, "Generated with" or any trailer/footer, and never mention the coding tool or assistant anywhere in code, docs or commits.
- `.gitignore` must cover `.env`, keys, `index/`, caches and logs from the start.
- Never print secrets in logs/docs/commits. Don't push unless asked.

## 8. Report format (end of every session, max 12 lines)

```
Done: <what works now, 1-3 bullets>
Ran: <commands you actually ran + result>
Files changed: <list>
Size check: <app LOC, ingest LOC, index chunks, deps added>
To explain in a viva: <3 short lines on anything non-obvious>
Parked ideas: <things you did NOT build>
Question/blocker: <or "none">
```
No essays, teaching reports or diagrams unless asked.

## 9. Self-check before finishing a task

- [ ] Every change required by the current task?
- [ ] Under the limits? Nothing forbidden added?
- [ ] No facts from memory? Audience not narrowed?
- [ ] Could the student explain this in 2 minutes?
- [ ] Does it follow `CODE_STYLE.md` (simple, no filler words, no AI trailers, no dead code)?
- [ ] Did I actually run it?
