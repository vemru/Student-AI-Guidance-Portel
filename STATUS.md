# STATUS.md  (max 40 lines — rewrite, don't append)

**Current phase:** 7 — Polish + report (tooling/artifacts done; human finishing steps below)
**Last updated:** 2026-11-03

## Works now
- Fresh-clone flow verified from the README alone: venv + pip + .env + `ingest.py` (10/10 hash-skip, 43 chunks) + `uvicorn` boot → `/health` ok
- README rewritten: how-it-works, ingest/eval instructions, folder map, hard limits
- `docs/REPORT_OUTLINE.md`: 8 sections incl. future scope (PRD §7 + Oct 2026–Mar 2027 Reddit API timeline) and literature topics (references = human's to add)
- Evals recorded today: retrieval ablation 10/10 in all 4 cells · dev answers 10/10 with 32 citations, 0 errors (docs/answer_eval_dev.md)
- Phase 5 runner committed earlier: `e4e1c75` "add no-live flag and live-search ablation cells to eval runner"

## Size check
- `app/` LOC: 657 / 700 · `ingest.py` 168 / 250 · `eval/run_eval.py` 212
- Index chunks: 43 / 5000 · Deps unchanged

## Blocker (environmental)
- Held-out run stopped at 9/20 answers: LLM provider daily free quota exhausted (`429 free-models-per-day`), recorded per-question in docs/answer_eval_held_out.md. Re-run `.venv/bin/python eval/run_eval.py answers --split held_out` when the quota resets.

## Before final submission (HUMAN checklist)
- [ ] Re-run held-out eval after quota reset; grade dev + held-out in eval/scoring_sheet.md; copy totals into docs/EVAL_RESULTS.md (agent writes none of it)
- [ ] Grow sources.yaml → ~60 sources (5+ countries/fields, 2–4 APIs), `ingest.py --check` each, re-ingest, then re-run `eval/run_eval.py retrieval` and grow retrieval_questions.json to 20
- [ ] Grade PRD §9 boxes; run the PRD §8 demo live for the recording
- [ ] Optional: 2 UI screenshots into README (TASKS Phase 7 suggestion)
- [ ] Re-check Reddit's current terms before the viva (DATA_PLAN §2 note)
- [ ] Review + commit the uncommitted files (README/outline/status/eval artifacts/questions.json)
- [ ] Decide what tests/notes stay for submission (CODE_STYLE §7)

## Parked ideas (NOT building)
- Phase 6 items (keyword boost, write-through) only if new eval numbers show a need
