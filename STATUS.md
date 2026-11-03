# STATUS.md  (max 40 lines — rewrite, don't append)

**Current phase:** 7 — Polish + report (tooling/artifacts done; human finishing steps below)
**Last updated:** 2026-11-03

## Works now
- Sources: 60 official entries in `config/sources.yaml` — 55 rich (≥1,000 chars at ingest-parity fetch), 0 SSL/403 failures, 15 country tags (incl. `global`), 11 topics; 8 broken/JS pages swapped, 17 added, 3 thin URLs upgraded (all fetch-verified 2026-11-03)
- Index rebuilt: **294 chunks (7.6 MB)** · full ingest 0 failures (52 indexed, 8 hash-skips) · old-URL orphan probe: 0 stray chunks
- Providers verified live (200 OK): primary `openai/gpt-oss-120b` (Groq) + fallback `models/gemini-3.5-flash-lite` (Gemini OpenAI-compat)
- Held-out eval completed and graded: 20/20 answered (served by the `openrouter/free` router; mid-run 429s resolved on re-run) — mean 10.65/12 ≈ 88.8%, pass 18/20 = 90% (`eval/scoring_sheet.md`)
- Earlier today: retrieval ablation 10/10 in all 4 cells · dev answers 10/10 with 32 citations, 0 errors (docs/answer_eval_dev.md)
- Chat UI: bot answers render as safe markdown (escape-first renderer: headings, bold/italic, lists, pipe tables, `<br>`); inline `[n]` markers renumbered to the printed Cited Sources list with dangling markers stripped; repeated paragraph blocks collapsed

## Size check
- `app/` LOC: **683 / 700** (PASS — compacted to budget; 33/33 tests pass) · `ingest.py` 168 / 250 · `eval/run_eval.py` 212
- Index chunks: **294 / 5000** (7.6 MB) · Deps unchanged

## Notes
- The fresh-clone dry-run earlier verified the README flow against the then-10-source build (43 chunks); the index has since grown to 294 — re-derive before the demo recording.

## Before final submission (HUMAN checklist)
- [x] Copy graded totals into `docs/EVAL_RESULTS.md` (2026-11-03: held-out calibration + retrieval, transcribed from `eval/scoring_sheet.md`)
- [x] Re-run retrieval on the 294-chunk index: **9/10 (90.0%) in all 4 ablation cells, PASS (≥0.70)** — sole miss q6 = stale expected URL (pre-swap `/explore-careers` base); the upgraded `/all-careers` chunks rank #1–#2, so substance is unchanged before→after. Optional: grow `eval/retrieval_questions.json` to 20 and fix q6's URL (your file).
- [x] UI screenshots into README (`docs/screenshots/ui-chat-sources.png` & `ui-hindi-reply.png` captured live at 1440x900)
- [ ] Grade PRD §9 boxes; run the PRD §8 demo live for the recording
- [ ] Re-check Reddit's current terms before the viva (DATA_PLAN §2 note)
- [ ] Review + commit uncommitted files (`config/sources.yaml`, `STATUS.md`, `DATA_PLAN.md`, `docs/REPORT_OUTLINE.md`)
- [ ] Decide what tests/notes stay for submission (CODE_STYLE §7)

## Parked ideas (NOT building)
- Phase 6 items (keyword boost, write-through) only if new retrieval numbers on the 294-chunk index show a need
