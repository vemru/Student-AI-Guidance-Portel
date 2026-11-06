# STATUS.md  (max 40 lines — rewrite, don't append)

**Current phase:** 7 — Polish + report (profile hardening pass 2026-11-07; human finishing steps below)
**Last updated:** 2026-11-07

## Works now
- Dual-query planner (`app/llm.py`): planner JSON emits `search_query` (required, statutory/official) + optional `market_query` (career/job/apprenticeship only), with legacy `queries` kept for old mocks; fallback plan safe on any shape
- Retrieval gate (`app/main.py`): live search runs when `market_query` is set or strong local chunks < 2 (>=2 VERIFIED library chunks >= 0.62 suppress live); both queries run in parallel (ThreadPoolExecutor, max_workers=2), one failing can't kill the other
- Web results merged in deterministic order and deduped by normalized URL (`app/search.py` `normalize_url`/`merge_results`); citation renumbering runs after normalization (fullwidth 【n】 -> [n] before counting)
- Source tiers enforced (`filter_live_results`): factual queries keep OFFICIAL web results only; career queries add career blogs; COMMUNITY never enters context ((`app/main.py` + `app/sources.py`))
- Deterministic guardrails added: `soften_eligibility` (never "you are/fully eligible", "you qualify"), `drop_unasked_diploma_advice` (diploma-after-12th verdict only when the user mentioned a diploma); existing guards kept (tables, foreign, repeats, word caps)
- `config/verified_facts.yaml`: 10 human-checked facts (TG POLYCET, TG EAPCET, diploma Rs 3,800 / Rs 14,900–39,880, TAFRC Rs 45k–1.83L, TFWS Rs 8L, Karnataka SNQ, KCET Rs 44,200 / Rs 1.12–1.30L, GUJCET/ACPC, lateral 45%/3 yrs, NDA via UPSC) — ranked above web on conflict
- Fact-check after stabilization: Q1–Q10 correct (Q1–Q9 verified on the final pipeline; Q10 verified post-guard), C1/C2 career probes correct, no fake URLs, verdict-first in sentence 1
- Tests: 69 passing (33 base + counselor + multi-query + phase5; detail under Size check)
- Index rebuilt: **307 chunks** · 10 library entries + KEA UGCET 2026 page · 0 failures
- Providers verified live: primary `openai/gpt-oss-120b` (Groq) + fallback `models/gemini-3.5-flash-lite`; Serper search API live
- UI screenshots refreshed 2026-11-05 (1440x900): `docs/screenshots/ui-chat-sources.png` (VERIFIED badge + [1] pills), `ui-hindi-reply.png` (OFFICIAL badge, Hindi reply)

## Size check
- `app/` LOC: **1095 raw / 870 non-blank** (`wc -l` app/*.py) · +6 in the 2026-11-07 hardening pass · note: 683 = last commit (96e1ae0, 2026-11-04); the stabilization + UI work between that commit and now is uncommitted
- `ingest.py` 201 / 250 · Index chunks 307 / 5000 · Deps unchanged

## Profile hardening (2026-11-07)
- Country code: planner prompted to emit 2-letter ISO 3166-1 codes; chat filter runs only for exactly-2-letter values, else no filter (`app/main.py:198`). Verified live: message-stated India -> IN, CA filters, "Canada"/unknown -> None. Panel-carried names ("India" typed in) are NOT reliably converted by this free model (rule says null-for-unchanged; guard still prevents retrieval damage — parked improvement)
- Planner hygiene: `profile_update` merged only through `Profile.model_fields` allowlist, trimmed to 200 chars, empty/non-string dropped (`app/main.py:186`); `Profile` fields capped at 200 (`app/models.py`); planner rules: record only stated facts, null for unstated, ISO codes
- Panel persistence verified (localStorage across reload, Reset clears, no chat text in the profile key)
- Tests: **69 passing** = 65 (61 baseline + 4 added to `test_phase5.py` in the UI session) + 4 profile-hardening in `test_phase1.py`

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
