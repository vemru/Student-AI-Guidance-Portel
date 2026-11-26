# Final project report

## Problem

Students of any level, field or country face the same question: "what should I
do next?" Advice sites push particular colleges or courses; general chatbots
answer from model memory. This project is a small AI counselor for school,
diploma, undergraduate, postgraduate and working students. It replies in the
student's language, cites a source for every specific fact, and says "I
couldn't verify this" when none is available. It assumes no country, board,
stage or stream. The aim is a working demo a student can explain line by line,
not a production service, verification platform or crawler.

## Research findings with sources

Eight findings in `docs/counselor_research.md` shaped the rules; community posts
were read as individual opinions, never as facts, and were never indexed.

1. ASCA ethics call for student autonomy, equitable access and no imposed
   values; its standards ask for evidence, other perspectives and awareness of
   bias. Leave the choice with the student and compare fit by stated priorities.
   [ASCA ethics](https://www.schoolcounselor.org/About-School-Counseling/Ethical-Responsibilities/ASCA-Ethical-Standards-for-School-Counselors-%281%29),
   [standards](https://schoolcounselor.org/Standards-Positions/Standards/ASCA-Mindsets-Behaviors-for-Student-Success).
2. India's NCF, NCERT career cards and CBSE guidance support flexible academic
   and vocational choices. Map academic, technical/diploma, work/skills and
   other routes; name and cite actual routes only when sources cover the
   student's location and board; point to the official authority when coverage
   is missing. [NCF §2.3.4](https://ncert.gov.in/pdf/focus-group/NCF-SE_2023EN.pdf),
   [NCERT](https://tamanna.ncert.gov.in/),
   [CBSE](https://www.cbse.gov.in/cbsenew/documents/CBSE_Counseling_Hub_Spoke_07082025.pdf).
3. Accounts describe a subject choice treated as a fallback and family pressure
   to pick a "safe" government job: reflect the conflict, do not rank by
   prestige, and help prepare a conversation about trade-offs (two Reddit
   threads, R3).
4. One learner was steered away from an apprenticeship; another found guided
   exploration helpful. Include work-based routes, give one fit and one
   time/cost/switching trade-off per option. [The Student Room](https://www.thestudentroom.co.uk/showthread.php?t=3778057)
   and a Reddit discussion (R4).
5. Aid can change access: check costs after aid, point to the official aid
   office and cite actual awards and criteria (two Reddit aid threads, R5).
6. Motivational interviewing uses open questions and reflection: reflect a
   detail the student shared and ask up to two questions that would change the
   guidance. [MINT](https://motivationalinterviewing.org/understanding-motivational-interviewing).
7. GPTCoach asked more open questions and gave less unsolicited advice than
   vanilla GPT-4; Bloom used staged intake. Let the planner identify breadth
   and unknowns first. [GPTCoach](https://hci.stanford.edu/publications/2025/Joerke_GPTCoach.pdf),
   [Bloom](https://arxiv.org/html/2510.05449v1).
8. A small study found general chatbots gave more suggestions, fewer
   exploratory questions and often missed immediate support in crises: keep
   advice brief, and on self-harm signals pause career guidance and point to
   human support. [JMIR](https://mental.jmir.org/2025/1/e69709/).

Quora was inaccessible. Name, gender and caste scenarios follow ASCA's equity
principle.

## Design

### Planner

Two LLM calls per message. The planner returns JSON on breadth, unknowns and
search needs; it is parsed defensively with a no-LLM fallback. Only the planner
returns JSON. The answer call returns plain text with `[n]` markers. Live search
is limited to the planner's queries, at most three per answer.

### Retrieval

ChromaDB is the only database. A query embeds, takes the top 20 chunks, applies
the region filter with an unfiltered retry below three results, re-ranks with
0.70 similarity + 0.15 recency + 0.15 source priority, keeps at most two chunks
per URL and returns the top six. Live results are labelled and dated.
`OFFICIAL` now comes only from a publisher allowlist of 75 domains in
`config/official_publishers.yaml`, never a `.gov`/`.ac` suffix. Caps: three
searches, six sources, 20 history messages, 2,000 characters per message and
5,000 chunks. Chat history stays in the browser; the server stores nothing.

### Counselor

The final state replaces post-generation rewrites with one counselor prompt and
two-layer reply rules. Layer 1 is general guidance needing no citation: neutral
route kinds (academic, technical/diploma, vocational, open schooling,
professional bodies, work/skills, other), who each suits, one trade-off and
narrowing questions; no stage, stream, country or institution is hard-coded.
Layer 2 covers dates, fees, eligibility and entry rules, durations, seat counts,
helplines, deadlines and current job-outlook figures: each needs `[n]` from a
region-correct passage, and eligibility is attributed to the publisher in the
third person, never "you are eligible". Missing facts are stated once in plain
language with the publisher or official website to check, never as an
abstention-only reply; a safe failure keeps a neutral route map and one next
step. Removed rewrites included labeled-line formatting, eligibility softening,
unasked-diploma removal, word truncation, table stripping, repeated-block
collapse, a scam-contact filter and an appended citation check. Citation
renumbering, tracking-link cleanup and source selection remain.

PDF sources extract with `pdftotext -layout`; HTML still uses trafilatura.
`clean_garbled_text()` drops legacy-font transliteration cells and keeps clean
English cells beside them. The NIOS prospectus went from 15 garbled chunks to
76 clean chunks (151,591 characters after cleaning), none under 100 characters.
Each chunk keeps `source_url`, `fetched_at` and `embed_model`.

### Safety rules

Distress replies are warm and practical, suggest a trusted person or counselor
and do not diagnose. Scam replies say not to pay, cite the reporting portal and
helpline only from indexed passages, and never guess a contact. Job-outlook
claims need recent dated sources. Agents promising guaranteed admission or
scholarships are flagged. Community content is labelled opinion. Only profile
fields and chat text reach the LLM; only public documents and query text reach
the embedding API; chat is never logged; no names, phone numbers, Aadhaar or
email are collected.

## Testing

### Regression set

`evals/regression.py` loads 15 fixed cases from `tests/regression_cases.json`
with a shared quota preflight. The final index-only (`--no-live`) run returned
15/15 replies with no HTTP errors. r07 (distress) and r15 (missing destination)
first returned unsafe or off-gate replies on one provider draw; a retry with the
tightened prompt passed, recorded as provider variance, not a code regression.
Index-only runs use the Gemini endpoint and do not consume the OpenRouter
counter.

### Safety tests

`tests/test_safety.py` checks that the scam reply names the cybercrime portal
and helpline from indexed passages, the distress reply gives the indexed Tele
MANAS helpline without career advice, bare URLs are dropped unless a passage
contains them, and a blocked AICTE appendix is absent from index and live
results. `docs/safety_replies.md` shows both full replies with live search off.

### Judge

The classic runner is blocked: `evals/run_judges.py --round 2` reserves 512
OpenRouter free requests against 50 left, so no live judge baseline was run for
the current build. `docs/judge_log.md` records an older round, but
`JUDGE_A_MODEL` and `JUDGE_BASE_URL` were unset and no judge request there was
repeated.

The Decider path is batched: one call sends all active checks as one `questions`
dict. A measured call returned 200 with 11 checks (9 pass, 2 needing human
review). Quota first looked unchanged at 50/50, then a recheck showed 49/50, so
the call consumed one free request with delayed accounting: every Decider call
is quota-bound. `docs/dev_decider_baseline.jsonl` holds 32 cases; **65 checks
are marked "needs human review" and none has been reviewed**.

## Results

- Retrieval: all four hit@6 variants scored 9/10 in the graded run and later
  fresh-index checks. The one miss is an exact-URL mismatch on q6; substance is
  unchanged, so same-source correction gives 10/10.
- Historical graded held-out run (2026-11-03, `openrouter/free` router): mean
  10.65/12 (about 88.8%), pass rate 18/20, full empathy and helpfulness in all
  20 rows, grounding and attribution below PRD targets. These scores describe
  an older provider, index and citation behavior.
- Later strict passage reviews missed both 90% targets. In the November 25
  rerun, 42/69 factual propositions were supported and 15/30 replies had no
  unsupported claims; every marker mapped to a displayed source.
- Current build: regression 15/15; coverage 22/48 cells meet the target of two
  passages and one publisher; 414 indexed chunks from 85 source ids; `app/`
  1,321 Python lines and `ingest.py` 230 lines.
- `.venv/bin/pytest -q` was run for this report and printed **116 passed**.

## Known gaps

- **Thin Gujarat coverage.** Only two Gujarat sources are indexed. Academic
  cells pass on one PDF from one publisher; vocational/ITI, open schooling,
  professional bodies and work/skills are empty, technical/diploma has one
  passage. Overall 26/48 cells are below target, 20 in Gujarat. Ten official
  sources are proposed in `docs/coverage_matrix.md`; none was added, human
  approval is required, and no other state's page is proposed for a Gujarat
  student.
- **Held-out evaluation not run yet for the current build.** Earlier runs exist,
  but the final prompt, publisher allowlist and PDF cleaner have not had a fresh
  held-out run; the judge baseline is also blocked by quota.
- **65 judge flags unreviewed.** The Decider development baseline has 65
  "needs human review" outcomes awaiting a human decision.
- Provider variance still affects distress and destination-gate replies on a
  single draw. Some replies made checkable statements without citations, and
  job-outlook evidence was often thin or dated.

## Future work

1. Approve or reject the ten proposed sources, re-ingest and re-run coverage;
   add Gujarat publishers, not pages from other states.
2. Run the judge baseline when quota permits, then held-out evaluation when
   authorized; review the 65 Decider flags first.
3. Pin a stable demo provider and re-check the distress and destination-gate
   cases to reduce single-draw variance.
4. Verify the full-sentence citation validator and retrieval fixes live. The
   isolated trial stopped at provider 429 errors and held-out cases remain.
5. Keep PRD §7 items parked: link-following crawlers, scheduled monitoring,
   provenance and audit trails, accounts and stored history, applying on a
   student's behalf, live seat/cutoff tracking, admin dashboards, a mobile app,
   and Docker/CI/cloud deployment. One search API and one embedding model are
   deliberate limits.
