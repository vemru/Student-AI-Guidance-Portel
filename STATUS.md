# STATUS.md  (max 40 lines — rewrite, don't append)

**Current phase:** 5 — final tooling done (Phase 5 HUMAN steps remain)
**Last updated:** 2026-11-02

## Works now
- `eval/run_eval.py` (212 LOC):
  - `retrieval` — full ablation, 4 cells: {re-rank on, off} × {index-only, with live search}; live cells mirror the production gate (search only where it would fire, live results enter the numbered context first, 1 call/query). Real run: 10/10 in all 4 cells
  - `retrieval --no-live` — index-only cells; makes zero search API calls. Real run: 10/10 both
  - `answers --split dev|held_out [--no-live]` — runs through the real /api/chat pipeline; `--no-live` disables search inside the runner (lambda stub on `app.search.web_search`, restored in `finally`); header records "Live search: enabled/disabled"; per-question latency + cited sources in `docs/answer_eval_<split>.md`
- `eval/scoring_sheet.md` — empty human grading template (5 rubric columns)
- `docs/EVAL_RESULTS.md` — empty structure; §2 ablation rows now match the runner's 4-cell output
- All 5 source badges styled (`OFFICIAL`/`API`/`COMMUNITY`/`OTHER`/`VERIFIED`); `library` index chunks label as `VERIFIED`
- 25 tests pass; schemas for the human question files in the Phase-5 report/README note

## Size check
- `app/` LOC: 657 / 700 (untouched by the flag work) · `ingest.py` 168 / 250
- `eval/run_eval.py` 212 (≈200 guideline) · chunks 43 / 5000 · deps unchanged

## Next (HUMAN per AGENTS.md §4b)
- Grow `config/sources.yaml` → ~60 sources (≥5 countries/fields, 2–4 APIs), `--check` each, re-ingest
- Write `eval/questions.json` (30, split: dev×10 / held_out×20) and extend `retrieval_questions.json` → 20 (schemas in the last agent report)
- Run all ablations, record in `docs/EVAL_RESULTS.md`, grade in `eval/scoring_sheet.md`

## Parked ideas (NOT building)
- None — the with/without-live ablation is now built
