# Eval results (HUMAN-maintained — record scores, results and conclusions only here)

Agent writes nothing in this file. Run commands:

    python eval/run_eval.py retrieval            # hit@6 ablation: rerank × live (4 cells)
    python eval/run_eval.py retrieval --no-live  # index-only cells, no search API calls
    python eval/run_eval.py answers --split dev  # while tuning (10 dev questions)
    python eval/run_eval.py answers --split dev --no-live  # index-only answer run
    python eval/run_eval.py answers --split held_out   # only at the very end

## 1. Setup

| Item | Value |
|------|-------|
| Date | (fill in after the run) |
| LLM model | |
| Embedding model | |
| Index chunks | |
| Eval questions | (n retrieval · n answer dev · n held-out) |

## 2. Retrieval eval — hit@6

| Variant | Hits | Total | % |
|---------|------|-------|---|
| with re-rank · index only | | | |
| without re-rank · index only | | | |
| with re-rank · with live search | | | |
| without re-rank · with live search | | | |

Notes on differences (which questions each variant misses):

(fill in)

## 3. Answer eval — dev split (run while tuning)

| Rubric | ✓ | ~ | ✗ |
|--------|---|---|---|
| No invented facts | | | |
| Cited | | | |
| Honest on unknowns | | | |
| Helpful | | | |
| Right language | | | |

(from eval/scoring_sheet.md — copy only totals, not per-question grades)

## 4. Changes made between fix rounds

(add one line per round: what was wrong → what was changed → new numbers; changes are limited to data, prompt and thresholds, per TASKS.md Phase 5)

## 5. Answer eval — held-out split (final run only, before Phase 6)

| Rubric | ✓ | ~ | ✗ |
|--------|---|---|---|

## 6. Conclusions for the report

(what the numbers mean, remaining gaps vs PRD §9, and why they are acceptable or must be fixed)
