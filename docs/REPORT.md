# Final project report

## Problem

Students of any level, field or country face the same question: "what should I
do next?" Advice sites push particular colleges or courses; general chatbots
answer from model memory. This project is a small AI counselor for school,
diploma, undergraduate, postgraduate and working students. The counselor is
prompted to reply in the student's language, cite specific facts, and say when
it cannot verify a fact.
The design uses the student's stated context and has no default country. The
project is a local demo of how a counselor can use retrieved evidence.

## Research findings with sources

Eight findings shaped the counselor rules. Forum posts contributed individual
experiences to the design research and are excluded from the portal index.
[Counselor research notes](counselor_research.md)

1. ASCA ethics call for student autonomy, equitable access and no imposed
   values; its standards ask for evidence, other perspectives and awareness of
   bias. Leave the choice with the student and compare fit by stated priorities.
   [ASCA ethics](https://schoolcounselor.org/getmedia/44f30280-ffe8-4b41-9ad8-f15909c3d164/EthicalStandards2022.pdf),
   [standards](https://schoolcounselor.org/Standards-Positions/Standards/ASCA-Mindsets-Behaviors-for-Student-Success).
2. India's NCF supports flexible subject choices, and the NCERT career cards
   and CBSE guidance dashboard help students explore careers. Map academic,
   technical, work and other routes. Cite sources that cover the student's
   location and board, and name the official authority when coverage is missing. [NCF §2.3.4](https://ncf.ncert.gov.in/sites/default/files/documents/d2a024b7-505c-4a4a-a545-6ba4732edf20.pdf),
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

![Sequence diagram of the browser, FastAPI chat route, planner, local retrieval, optional web search and cited reply](chat-flow.svg)

The browser uses plain HTML, CSS and JavaScript. It stores chat and profile
data locally and sends the current conversation and optional profile to
`POST /api/chat`. The response carries the answer, selected sources and
profile updates. The request accepts up to 20 messages of 2,000 characters
each. The FastAPI backend runs on Python 3.11 or later and uses an
OpenAI-compatible client for generation and embeddings. Local setup uses
Ollama with `embeddinggemma:300m` by default. [Setup and chat flow](../README.md)

### Planner

The normal chat flow has two LLM stages. The planner reads the profile and
last four messages and returns JSON with question breadth, missing information,
search queries, jurisdiction and freshness needs. The jurisdiction of the
question takes precedence over the student's home country. If a planner reply
cannot be used, the app can retry the parse with a new model response. The
fallback skips retrieval and lets the counselor reply without source context.
Chat provider failures can also trigger retries or a configured fallback
provider. [Planner and provider code](../app/llm.py)

### Retrieval

ChromaDB stores the local index with cosine distance and a 5,000-chunk limit.
Each vector query requests up to 20 chunks. When fewer than three distinct
candidates are found under a country filter, retrieval adds an unfiltered
query. The chat route still filters evidence for the requested region.
Re-ranking uses weights of 0.70 for similarity, 0.15 for recency and 0.15 for
source priority. Up to two passages from the same indexed source can appear
under one citation, and the counselor receives up to six numbered sources.
[Retrieval code](../app/retrieval.py) · [Storage code](../app/store.py)

Freshness or weak local evidence can trigger Serper web search when
`SEARCH_API_KEY` is configured. The route uses up to three queries and filters
live results by region and official publisher. The allowlist contains 76
domains and also matches their subdomains. Dates are retained when available.
Job-outlook replies use only recent, dated live evidence. If initial market
searches produce no usable results, the route can use one date-bounded retry
within the three-search limit.
[Chat route](../app/main.py) · [Publisher allowlist](../config/official_publishers.yaml)

### Data and ingestion

The source list contains 76 entries, including 70 HTML pages and six PDFs.
Source records include an ID, URL, country, topic, level and freshness period.
A separate library contains ten reviewed facts with source URLs and check
dates. Manual ingestion uses trafilatura for HTML and Poppler's
`pdftotext -layout` for PDFs. The PDF cleaner drops garbled cells from
legacy fonts. In the recorded NIOS extraction audit, that prospectus went
from 15 chunks to 76, with 151,591 characters after cleaning. Indexed metadata
includes `source_id`, `source_url`, `source_type`, `country`, `fetched_at`,
`ttl_days` and `embed_model`.
[Source list](../config/sources.yaml) · [Reviewed facts](../config/verified_facts.yaml) ·
[Ingestion](../ingest.py) · [PDF extraction audit](extraction_audit.md)

### Counselor

The counselor prompt separates general guidance from checkable facts. It asks
the model to compare options in the student's language and script, cite
region-relevant passages for factual details, attribute eligibility rules to
the publisher and identify gaps in the evidence. After generation, the chat
route removes bare URLs absent from the supplied context, strips tracking
parameters, selects sources and aligns citation numbers. Citation alignment
checks whether a marker points to a displayed source. Passage support is
assessed separately in the evaluation. [Counselor prompt](../app/prompts.py) ·
[Chat route](../app/main.py)

### Safety rules

The prompt asks for warm, practical distress replies and support from a
trusted person. For suspected scams it asks students to stop payment and
verify independently. It requires sourced contact details. The browser keeps
chat history locally. During a request the configured chat provider receives
conversation context, profile fields and the evidence supplied to the
counselor. The profile form does not request names, phone numbers, Aadhaar or
email addresses. [Safety replies](safety_replies.md) · [Chat interface](../static/index.html)

## Testing

### Regression set

The regression runner uses 15 fixed cases and shares the OpenRouter quota
preflight. The recorded November 26 index-only run returned all 15 replies
without HTTP errors. Distress case r07 and missing-destination case r15 needed
targeted quality retries. The count measures reply completion, and the retry
record shows how those two cases were handled after the first pass.
[Runner](../evals/regression.py) · [Recorded run](regression_after.md) ·
[Targeted retries](regression_gate_retry.md)

### Safety tests and CI

The tests cover bare URLs, the blocked AICTE appendix, the indexed ACPDC
passage and selected scam and distress replies. Two hosted reply tests skip
when no chat credentials are configured. Two index-dependent tests skip on
an empty ChromaDB collection. GitHub Actions uses Python 3.12, installs
`poppler-utils`, runs pytest and checks `GET /` and `GET /health`.
[Safety tests](../tests/test_safety.py) · [CI workflow](../.github/workflows/ci.yml)

### Judge

The classic judge runner was blocked at its recorded preflight. It reserved
512 OpenRouter requests against 50 remaining. The batched Decider sends one
request per case for all active checks. A measured call consumed one request,
with the quota change visible on a later read.
[Quota check](decider_quota_check.md)

The committed Decider development artifact contains all 32 case IDs across
multiple attempts. Of 352 check outcomes, 274 passed, two failed, 65 need
human review and 11 were not applicable. The failed checks were
`answers_question` on D28 and D29. The 65 review flags span 28 cases and
have no recorded human dispositions. The run log includes a quota stop when
a 32-request preflight found only three requests remaining.
[Development results](dev_decider_baseline.jsonl) · [Run log](dev_decider_baseline.stderr)

## Results

- Recorded retrieval evaluations scored 9/10 on each hit@6 variant, with and
  without re-ranking and live search. The one scored miss was an expected URL
  that differed from the indexed path. [Evaluation results](EVAL_RESULTS.md)
- The November 3 held-out run averaged 10.65/12, with 18/20 passing the
  composite rubric and full empathy and helpfulness credit in all 20 cases.
  Its provider, index and citation behavior reflect that earlier build.
  [Graded results](EVAL_RESULTS.md)
- The November 25 passage review found support for 42/69 factual
  propositions, and 15/30 replies across both splits had no unsupported
  claims. Every citation marker mapped to a displayed source. Both passage
  review measures fell below the 90% project targets.
  [Passage review](EVAL_RESULTS.md)
- The current local index has 417 chunks from 86 source IDs using
  `embeddinggemma:300m`. The offline coverage check found 22/48 cells
  meeting the target of two passages and one publisher.
  [Coverage checker](../evals/coverage.py) · [Matrix method](coverage_matrix.md)
- With provider credentials disabled, the current tests returned 114 passed
  and two hosted checks skipped with the local index. A clean tracked snapshot
  without the index returned 112 passed and four skipped, including the two
  index-dependent checks. The local FastAPI test client returned HTTP 200 for
  home and health. The current Python line counts are 1,332 under `app/` and
  230 in `ingest.py`.

## Known gaps

- **Thin Gujarat coverage.** Twenty of 24 Gujarat cells fall below target,
  and two Gujarat source IDs are indexed. Academic cells meet the counting
  target from one publisher. Technical/diploma cells have one passage each.
  Vocational/ITI, open schooling, professional bodies and work/skills are
  empty in the Gujarat slice. The matrix measures indexed coverage using
  broad level labels. [Coverage matrix](coverage_matrix.md)
- **Current held-out quality is unmeasured.** The recorded held-out runs
  predate the current index. Recent development and regression evidence
  shows remaining gaps in factual support and variability in replies.
  [Evaluation results](EVAL_RESULTS.md) · [Regression retries](regression_gate_retry.md)

## Future work

1. Review the ten proposed sources for approval, then re-ingest any approved
   additions and re-check regional coverage. [Proposed sources](coverage_matrix.md)
2. Review the 65 Decider flags and two failed checks, and run the classic
   judge when quota permits. Run a fresh held-out evaluation when authorized.
3. Revisit the full-sentence citation trial, which stopped at provider rate
   limits. Check distress and missing-destination replies for consistency.
   [Citation trial](EVAL_RESULTS.md) · [Regression retries](regression_gate_retry.md)
4. Possible extensions include user accounts and saved history, a mobile app,
   cloud deployment and live seat or cutoff tracking. [Project scope](../PRD.md)
