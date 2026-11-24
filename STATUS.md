# STATUS.md  (max 40 lines — rewrite, don't append)

**Current phase:** 7 — Counselor behavior update, ready for review

## Works now
- Chat composer alignment verified on phone and desktop. See [project code review](docs/project_code_review.md) for open findings.
- GitHub Actions runs `Portal checks` on pull requests and pushes to `main`. The `Protect main` ruleset requires pull requests to be up to date and pass the check before merging.
- The planner emits question breadth, up to two relevant unknowns and optional search queries. After a planner failure, the counselor can answer without retrieval or guessed profile fields.
- Retrieval gate (`app/main.py`): live search runs when `market_query` is set or strong local chunks < 2 (>=2 VERIFIED library chunks >= 0.62 suppress live); both queries run in parallel (ThreadPoolExecutor, max_workers=2), one failing can't kill the other
- Web results merged in deterministic order and deduped by normalized URL (`app/search.py` `normalize_url`/`merge_results`); citation renumbering runs after normalization (fullwidth 【n】 -> [n] before counting)
- Source tiers enforced (`filter_live_results`): factual queries keep OFFICIAL web results only; career queries add career blogs; COMMUNITY never enters context ((`app/main.py` + `app/sources.py`))
- The counselor maps broad choices and gives focused, source-grounded answers to specific questions. Separate instructions handle family pressure and self-harm.
- `config/verified_facts.yaml`: 10 human-checked facts (TG POLYCET, TG EAPCET, diploma Rs 3,800 / Rs 14,900–39,880, TAFRC Rs 45k–1.83L, TFWS Rs 8L, Karnataka SNQ, KCET Rs 44,200 / Rs 1.12–1.30L, GUJCET/ACPC, lateral 45%/3 yrs, NDA via UPSC) — ranked above web on conflict
- Research and manual cases: `docs/counselor_research.md` and `evals/questions.jsonl` (10 cases).
- Latest checks: 74 tests passed. Live `/health` and `/` returned 200. Live chat checks used the configured fallback for the test process after the primary returned 401.
- Index rebuilt: **307 chunks** · 10 library entries + KEA UGCET 2026 page · 0 failures
- The primary returned 401. The fallback served initial chat probes, then returned 503 during the final prompt recheck. Search returned no results in the live diagnostic.
- UI screenshots refreshed 2026-11-05 (1440x900): `docs/screenshots/ui-chat-sources.png` (VERIFIED badge + [1] pills), `ui-hindi-reply.png` (OFFICIAL badge, Hindi reply)

## Size check
- `app/` LOC: **1114 raw** (`wc -l app/*.py`), baseline was 1106 at the start of this pass
- `ingest.py` 201 / 250 · Index chunks 307 / 5000 · Deps unchanged

## Profile hardening (2026-11-07)
- Country code: planner prompted to emit 2-letter ISO 3166-1 codes; chat filter runs only for exactly-2-letter values, else no filter (`app/main.py:198`). Verified live: message-stated India -> IN, CA filters, "Canada"/unknown -> None. Panel-carried names ("India" typed in) are NOT reliably converted by this free model (rule says null-for-unchanged; guard still prevents retrieval damage — parked improvement)
- Planner hygiene: `profile_update` merged only through `Profile.model_fields` allowlist, trimmed to 200 chars, empty/non-string dropped (`app/main.py:186`); `Profile` fields capped at 200 (`app/models.py`); planner rules: record only stated facts, null for unstated, ISO codes
- Panel persistence verified (localStorage across reload, Reset clears, no chat text in the profile key)

## Before / after fact-check (Q1–Q10)
- Before (audit probe, `/tmp/opencode/probe_results.txt`): TRUE Q1, Q9 · PARTLY Q3, Q4 · FALSE Q2, Q5, Q6, Q7, Q8, Q10 (6/10 false)
- After (2026-11-05): 10/10 TRUE with VERIFIED/OFFICIAL citations; C1 = 3 concrete tracks (JE exams / NATS / DET / lateral entry), C2 = verdict-first against diploma-after-12th

## Before final submission (HUMAN checklist)
- [ ] Grade PRD §9 boxes; run the PRD §8 demo live for the recording
- [ ] Re-check Reddit's current terms before the viva (DATA_PLAN §2 note)
- [ ] Review + commit uncommitted files (app/*, config/*, ingest.py, tests/, STATUS.md, docs/screenshots/*, static/*)
- [ ] Decide what tests/notes stay for submission (CODE_STYLE §7)

## Parked ideas (NOT building)
- Deterministic LLM-output linting beyond the current 2 guardrails too brittle; rely on prompts + source tiers
