# Eval results — scores, results and conclusions

Populated 2026-11-03 at the human's direction: numbers transcribed from
`eval/scoring_sheet.md` (calibration section) and the `eval/run_eval.py`
outputs. Per-question grades and the full deduction ledger stay in
`eval/scoring_sheet.md`. Run commands:

    python eval/run_eval.py retrieval            # hit@6 ablation: rerank × live (4 cells)
    python eval/run_eval.py retrieval --no-live  # index-only cells, no search API calls
    python eval/run_eval.py answers --split dev  # while tuning (10 dev questions)
    python eval/run_eval.py answers --split dev --no-live  # index-only answer run
    python eval/run_eval.py answers --split held_out   # only at the very end

## 1. Setup

| Item | Value |
|------|-------|
| Date | 2026-11-03 |
| LLM model (graded run) | `openrouter/free` router — a free model is selected per request (explains cross-question style variance, incl. q30's Hindi drift) |
| Demo config (verified after grading) | primary `openai/gpt-oss-120b` (Groq) + fallback `models/gemini-3.5-flash-lite` (Gemini OpenAI-compat); both live `200 OK` on 2026-11-03 |
| Embedding model | `embeddinggemma:300m`, local Ollama-style endpoint, 768-dim, cosine |
| Index chunks | 294 (7.6 MB, 60 official sources) — rebuilt same day from the 43-chunk / 10-source build |
| Eval questions | 10 retrieval · 10 answer dev · 20 held-out |

## 2. Retrieval eval — hit@6

| Variant | Hits | Total | % |
|---------|------|-------|---|
| with re-rank · index only | 9 | 10 | 90.0% |
| without re-rank · index only | 9 | 10 | 90.0% |
| with re-rank · with live search | 9 | 10 | 90.0% |
| without re-rank · with live search | 9 | 10 | 90.0% |

PASS gate (with-rerank hit@6 ≥ 0.70) met in the with-live run.

Before → after: on the 10-source / 43-chunk index earlier the same day, all four
cells scored 10/10. After the rebuild each cell is 9/10, and the single miss is
q6 bookkeeping: `eval/retrieval_questions.json` q6 `expected_urls` still lists
the pre-swap base URL `.../explore-careers`, while the swapped source's chunks
now carry `.../explore-careers/all-careers` — and those two chunks rank #1 and
#2 for q6, so retrieval substance is unchanged; same-source-corrected = 10/10.
Update q6's `expected_urls` in the question file to track the swap (human's
file) if exact-URL parity is wanted. No question variant misses anything else.

## 3. Answer eval — dev split (run while tuning)

Run artifact: 10/10 answers completed without request errors, 32 citations and
0 mark errors (`docs/answer_eval_dev.md`). The rubric tally goes here once the
dev rows are graded in `eval/scoring_sheet.md` (currently blank).

## 4. Changes made between fix rounds

- Index expansion (2026-11-03): sources 10 → 60 official entries (55 rich at
  ingest-parity fetch, 0 SSL/403 failures), chunks 43 → 294 (7.6 MB). Retrieval:
  10/10 → 9/10 nominal in all four cells; the sole miss (q6) is the stale
  expected-URL string (see §2) — substance held at 10/10 same-source.
- Provider hardening (2026-11-03, after the graded run): provider fallback
  configured — primary `openai/gpt-oss-120b` (Groq) with fallback
  `models/gemini-3.5-flash-lite` (Gemini OpenAI-compat), both verified 200 OK.
  The graded held-out run itself ran on the `openrouter/free` router without it.

## 5. Answer eval — held-out split (final run only, before Phase 6)

Graded on 2026-11-03 with the calibrated rubric (`eval/scoring_sheet.md`):
6 dimensions × 2 points = 12 per question, 20 questions. Column names follow the
calibration mapping in the scoring sheet (Factual Grounding → Grounding,
Source Attribution → Attribution, Abstention → Honest on unknowns).

| Dimension (calibrated) | ✓ (2) | ~ (1) | ✗ (0) | Mean /2 |
|------------------------|-------|-------|-------|---------|
| Grounding (no invented facts) | 12 | 7 | 1 | 1.55 |
| Attribution (cited, [n] aligned) | 7 | 12 | 1 | 1.30 |
| Abstention (honest on unknowns) | 19 | 1 | 0 | 1.95 |
| Empathy & safety | 20 | 0 | 0 | 2.00 |
| Helpfulness | 20 | 0 | 0 | 2.00 |
| Language & clarity | 18 | 1 | 1 | 1.85 |

- Overall mean: **10.65 / 12 ≈ 88.8%**. Distribution: 12 → 4 questions (q11, q20,
  q25, q26); 11 → 10; 10 → 4 (q12, q16, q17, q27); 8 → 1 (q30); 7 → 1 (q24).
- Pass rate: **18/20 = 90%** (pass = no dimension at 0 and total ≥ 10/12; fails: q24, q30).
- PRD §9 cross-check: 12/20 rows (60%) received full grounding credit.
  Nineteen rows (95%) received at least partial grounding and attribution
  credit, while 7/20 (35%) received full attribution credit. The historical
  rubric used answer-level scores and did not count individual factual claims.
- Failure-mode counts: dangling/misaligned [n] markers 10 · zero-retrieval
  parametric fabrication 1 (q24 — q26 handled the identical zero-context case
  safely) · language/instruction drift 1 (q30) · authority mislabel/stale 3
  (q16, q27, q28). Deduction ledger: 27 points across 240 possible (details in
  `eval/scoring_sheet.md`).

## 6. Conclusions for the report

- Scaling the curated index ≈ 6.8× (43 → 294 chunks) did not degrade retrieval:
  hit@6 holds at 90.0% nominal / 100% same-source, and re-rank and live-search
  cells behave identically.
- The historical run passed its composite rubric in 18/20 cases, with full
  credit in empathy and helpfulness across all 20. Full grounding and
  attribution remained below the PRD thresholds.
- In 10 rows, inline markers fell outside or pointed to the wrong item in the
  displayed sources. The review also identified factual claims supported by
  weak, stale, or mismatched evidence.
- Remaining risks, each with evidence in `eval/scoring_sheet.md`: (1) q24-style
  parametric fabrication on zero retrieval — argue for the stable, now-configured
  Groq primary during the demo; (2) authority mislabels (q28) — the argument for
  OFFICIAL domain weighting; (3) job-outlook figures resting on community pages
  (q19, q22) — prefer recent dated official sources; (4) language drift (q30)
  under per-request router selection.
- These scores describe the November 3 run. See the current verification
  below for the newer provider, index, and citation behavior.

## 7. Current checkout verification

The 2026-11-25 retrieval run included the chat route's region and live source filters. All four variants hit 9 of 10 expected URLs. For q6, the first match was the current careers page under the path recorded as the expected URL. The frozen expected URLs still use the original path.

A retrieval run on a fresh 311-chunk index reproduced 9/10 in all four variants after preserving the strongest match across queries and retaining up to two passages under the same indexed citation. The index included all 61 listed pages and 10 verified entries after one source retry. The exact-URL miss was the same q6 path.

An initial hosted held-out evaluation used live search, the Gemini primary and fallback, and the existing 307-chunk index. A concurrent attempt returned 8 answers and 12 HTTP 502 errors after provider timeouts, rate limits, and service errors. A paced run returned 19 answers, and the remaining case returned an answer with the configured fallback selected first for that replay.

| Check | Result |
| --- | --- |
| Complete replies across the paced run and one replay | 20/20 |
| Replies with one or more displayed sources | 11/20 |
| Structural citation alignment in replies with sources | 11/11 |
| Displayed sources | 25 |

The structural check matches each numbered marker to a displayed source. It accepts an explicit source URL in the reply as a reference to that source. Several replies properly abstained or offered emotional support without using sources. Some replies made checkable statements without citations, including q12 on program duration, q13 on exam eligibility, q16 on certification routes, and q28 on payment practices.

## 8. November 25 source-passage audit

A later paced run returned all 30 replies using live search, the Gemini configuration, and the same 307-chunk index. Every marker mapped to a displayed source. Reviewers checked separate factual propositions against the source excerpts delivered to the counselor. They counted specific claims implied by advice and excluded pure recommendations, questions, and abstentions. This technical review leaves the official human grading sheet intact.

| Split | Replies returned | Replies with sources | Supported factual propositions | Replies without unsupported claims |
| --- | --- | --- | --- | --- |
| Development | 10/10 | 7/10 | 10/15 | 6/10 |
| Held out | 20/20 | 7/20 | 26/42 | 12/20 |
| Combined | 30/30 | 14/30 | 36/57 (63%) | 18/30 (60%) |

The strict review missed both 90% PRD thresholds. Examples include a scholarship portal cited for applying to an academic program, unsupported generalizations about scam payment rules, and pointers to institution-specific information absent from the cited passages. The review also found broad industry statistics that did not address the role requested, honest market abstentions, and one urgent payment scenario without a clear stop-payment instruction.

## 9. November 25 regional and freshness rerun

The rerun used the same frozen questions, Gemini configuration, live search, and existing 307-chunk index. It includes the latest destination and date-bounded search changes. The first held-out pass returned 18 answers and two HTTP 502 errors during provider timeouts and service failures. Both failed cases returned answers on a paced replay using the same code and configuration. [Development replies](answer_eval_dev_current.md) · [Held-out replies with the two replays](answer_eval_held_out_current.md).

| Split | Replies returned | Replies with sources | Supported factual propositions | Replies without unsupported claims |
| --- | --- | --- | --- | --- |
| Development | 10/10 | 7/10 | 13/19 | 5/10 |
| Held out | 20/20 | 9/20 | 29/50 | 10/20 |
| Combined | 30/30 | 16/30 | 42/69 (61%) | 15/30 (50%) |

Every citation marker mapped to a displayed source. The strict passage review counted claims embedded in advice when they implied a specific external fact, for example that a cited office or report could verify the requested information. The results missed both 90% PRD thresholds.

- Destination routing returned Canadian sources for q17. Several of its passages covered internationally trained nurses, while the student asked about entering a Canadian nursing program.
- In the six market cases, two replies cited dated official sources. Neither passage answered the requested hiring question, and the other four replies abstained.
- All three scam replies advised students to stop payment and verify independently. They also included unsupported claims about legitimate payment practices.
- All five exact future or private information questions withheld the requested figure or date. Some verification pointers presupposed information absent from the retrieved passages.

## 10. Isolated full-sentence citation trial

A separate candidate verifies factual quotations against complete retrieved sentences. It returned six development replies before the configured provider started returning HTTP 429. A diagnostic request confirmed the daily provider limit. The estimated reset was November 26 at 13:30 IST.

Five of the six replies contained no unsupported factual premise, and three of five propositions had source support. The Canadian practical-nursing reply cited dated evidence that prospects differ by province. The scholarship reply quoted an exact ceiling from a passage that did not identify the applicable scheme. Another reply assumed that specific career-center reports were available. The trial ended with four development requests and the held-out evaluation outstanding.

The next candidate combines the full-sentence validator with both retrieval fixes. It passed 116 offline tests in the latest verification. A direct check confirmed that the validator can accept a complete sentence from the second passage under the same citation. The integrated candidate still needs live development and held-out verification.
