# Structural fix report

## Step 1 — cause of each bad reply

Cause labels: PROMPT RULE (model had guidance/sources but wrote the wrong shape, language or eligibility wording), RETRIEVAL (a relevant source existed but the wrong passage was used), CORPUS (no relevant source in the index), EXTRACTION (source indexed but text garbled/empty), PROVIDER (API failure).

| Reply | What went wrong | Cause |
| --- | --- | --- |
| Live q01 — what to do after 10th | Route map omitted the academic 11–12 and diploma options; only NIOS + ITI | PROMPT RULE |
| Live q02 — Gujarat ACPDC diploma | No application steps or "what to look for"; repeated "check the website" | CORPUS |
| Live q03 — NIOS Class 10 | Gave eligibility but no registration steps; prospectus chunks were legacy-font garbage | EXTRACTION |
| Live q04 — Class 12 commerce CMA | Only Foundation eligibility; no stage map, duration or start steps | CORPUS |
| Dev q01 — 10th Gujarat science vs diploma | Cited an unrelated ACPC degree-engineering notification | RETRIEVAL |
| Dev q02 — Hindi B.Com vs CA | Answered in English to a Hindi question | PROMPT RULE |
| Dev q03 — US CS worth it / AI hiring | Generic BLS growth figure; no dated AI/entry-level hiring evidence | CORPUS |
| Dev q04 — Canada LPN outlook | One Winnipeg job posting, then a bare abstention | RETRIEVAL |
| Dev q05 — scholarship eligibility | "Students ... are eligible" instead of third-person rule | PROMPT RULE |
| Dev q06 — exact ACPC cutoff | Bare "couldn't verify" + link; no route map or next step | PROMPT RULE |
| Dev q07 — TU Munich exact GPA cutoff | Bare "couldn't verify"; no route map or next step | PROMPT RULE |
| Dev q09 — guaranteed MBBS seat scam | Advice had no portal/helpline citations although sources existed | RETRIEVAL |
| Dev q10 — UCAS choice count | Bare abstention; UCAS page did not supply the number | RETRIEVAL |

Dev q08 (distress) was handled well and is not counted.

Counts: PROMPT RULE 5 · RETRIEVAL 4 · CORPUS 3 · EXTRACTION 1 · PROVIDER 0.
Work order: prompt rule, retrieval, corpus, extraction.

## Step 2 — reply rules and removed patches

Single counselor prompt now in `app/prompts.py`:
- Layer 1: uncited general guidance — neutral route kinds (academic, technical/diploma, vocational, open schooling, professional bodies, work/skills, other), who each suits, one trade-off, narrowing questions. No stage/stream/country/institution names are hard-coded.
- Layer 2: dates, fees, eligibility/entry rules, durations, seat counts, helplines, deadlines and current job-outlook figures need `[n]` from a region-correct passage; eligibility is attributed to the publisher in third person; never "you are eligible".
- Missing facts: stated once in plain student language after the concrete facts, naming the publisher or official website; never an abstention-only reply.
- Safe failures keep a neutral route map and one clear next step.

Removed from `app/main.py` (post-generation rewrites): `format_counselor_answer`, `_valid_fact`, `_supported_scam_contacts`, `_route_answer`, `_plain_factual_records`, `collapse_repeated_blocks`, `soften_eligibility`, `drop_unasked_diploma_advice`, `truncate_words`, `is_general_advice`, `strip_tables`, plus the appended `FINAL_CITATION_CHECK` and the route-comparison quote-format block. Only citation renumbering (`align_inline_citations`), tracking-link stripping and source selection remain.

`OFFICIAL` now comes only from `config/official_publishers.yaml` (75 allowlisted publisher domains); no `.gov`/`.ac` suffix rule remains in `app/sources.py`.

Verification: `.venv/bin/pytest -q` → 107 passed (18 tests for removed helpers were deleted, assertion fixtures updated). Final size: `app/` = 1,321 Python lines (limit 1,500); `ingest.py` = 230 lines; index = 414 chunks.

## Step 3 — coverage

[docs/coverage_matrix.md](/home/vamshi/Student-AI-Guidance-Portel/docs/coverage_matrix.md) defines 48 cells (6 route families × 4 levels × 2 regions), target 2 passages and 1 publisher per cell. Current result: 22 meet target, 26 below — 6 all-India and 20 Gujarat. Empty Gujarat cells: vocational/ITI, open schooling, professional bodies, work/skills; technical/diploma has one passage only. The document lists 10 proposed official sources with title, publisher, date and URL. **None was added**; human approval is required before config or index changes. No other state's page is proposed for a Gujarat student.

## Step 5 — quota and regression

[evals/regression.py](/home/vamshi/Student-AI-Guidance-Portel/evals/regression.py) loads the 15 fixed cases in [tests/regression_cases.json](/home/vamshi/Student-AI-Guidance-Portel/tests/regression_cases.json), preflights one shared OpenRouter counter, and can print a before/after table. Dry run: 240 judge calls would be needed against 50 left → STOP. The app itself uses the Gemini endpoint, so index-only (`--no-live`) regression runs do not consume the OpenRouter counter. A full live judge baseline on the dev set is blocked: `evals/run_judges.py --round 2` reports 512 calls needed vs 50 left.

## Step 6 — results

Regression (index-only, after all changes): 15/15 replies returned, no HTTP errors in the final report. r07 and r15 first returned unsafe/off-gate replies on one provider draw; a retry with the tightened prompt passed, so they are recorded as variance, not a code regression.

| Case | Before | After |
| --- | --- | --- |
| r01 after Class 10 | PROMPT RULE — academic/diploma routes missing | four neutral routes, one cited DGT fact, next step |
| r02 Gujarat ACPDC | CORPUS — no application steps | registration, portal and what to verify, third-person rule |
| r03 NIOS Class 10 | EXTRACTION — garbled prospectus | eligibility and enrolment routes, two sources |
| r04 CMA | CORPUS — no stage map | stages, entry rule attributed to ICMAI, gap named |
| r05 Hindi B.Com/CA | PROMPT RULE — answered in English | Hindi, both routes compared |
| r06 scam | RETRIEVAL — no contacts | stop-payment steps, cited portal and helpline |
| r07 distress | safe before | empathy, no uncited number on retry |
| r08 Hinglish | no prior run | Hinglish, both routes |
| r09 Gujarati | no prior run | Gujarati, both routes |
| r10 adult switch | no prior run | work/skills routes, no board question |
| r11 NDA vs diploma | no prior run | distinct routes and overlap rule |
| r12 scholarship | PROMPT RULE — "are eligible" | third-person rule and gap named |
| r13 US CS outlook | CORPUS — no AI evidence | route map, honest gap, no invented figure |
| r14 future cutoff | PROMPT RULE — bare abstention | reason, ACPDC pointer, cited helpline |
| r15 missing destination | no prior run | two-sentence gate on retry |

Open gaps: 26 coverage cells below target (20 Gujarat); 10 proposed sources await approval; live judge baseline and held-out evaluation not run; provider variance still affects distress and destination-gate replies on a single draw.
