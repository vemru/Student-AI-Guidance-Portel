# Report outline — what the final report covers

Each section lists what to write. The final prose is the student's work; this
file is the plan it follows. Facts, dates and references must come from the
sources listed, never from memory.

## 1. Introduction

- Problem: students of any level, field and country lack a neutral first stop
  for "what should I do next?" questions; advice sites push particular colleges
  or courses, and chatbots answer factually from model memory.
- What this project is: an AI counselor (PRD §1) that separates guidance from
  facts, cites every fact, says "I couldn't verify this" otherwise, works in
  any language the student writes, and never assumes a country (PRD §2).
- Scope of the demo build (PRD §8 script) and where the reader finds the design
  notes (ARCHITECTURE.md, DATA_PLAN.md).

## 2. Literature survey (references to be collected by the student)

Topics to find sources for and cite properly — no invented references:

- Retrieval-augmented generation: grounding LLM answers in retrieved passages.
- Hallucination and citation systems: attributed answers, marker-based citation.
- Vector retrieval in practice: embeddings, similarity search, re-ranking.
- Planner + worker patterns for task LLMs; JSON-constrained interim steps.
- Educational and career guidance chatbots: prior work and their limits.
- Multilingual retrieval with a single embedding model.
- Trust labels / source-quality surfacing in user interfaces.

## 3. Design

- Two LLM calls per message (planner JSON with retry + no-LLM fallback; answer
  in plain text with [n] markers), why only the planner returns JSON
  (ARCHITECTURE §1, §5).
- Retrieval steps: embed → Chroma query top 20 → country filter with unfiltered
  retry below 3 results → re-rank score 0.70·similarity + 0.15·recency +
  0.15·source priority → max 2 chunks per URL → top 6 (DATA_PLAN §5).
- Freshness gate conditions; live search limited to the planner's queries,
  ≤3 calls, results labelled and dated; BROAD labels (OFFICIAL / API / VERIFIED
  / COMMUNITY / OTHER) from `sources.py`.
- Caps (≤3 searches, ≤6 sources, 20 history messages, 2,000 chars, 5,000
  chunks) and why narrow caps keep the demo honest and affordable.
- UI: single page, editable profile panel, textContent only, badge per source.

## 4. Data pipeline

- `config/sources.yaml` schema (id, kind, url, country, topic, level,
  ttl_days, notes) and why the list stays human-curated.
- Ingest hygiene: robots.txt, one request per second, no link-following,
  descriptive User-Agent, content-hash skip, failures never stop the run.
- Chunking: header-prepended, ~400–600 token chunks with overlap; metadata per
  chunk (source_url, fetched_at, embed_model, etc.), so every chunk traces to
  its source.
- TTL by topic and the rule that a changed embedding means a full re-ingest.
- Budget: ≤5,000 chunks for v1 (current: 294 chunks, 7.6 MB).

## 5. Evaluation

- Method: retrieval eval (hit@6 with a 4-cell ablation: re-rank on/off ×
  index-only/with live) and answer eval (30 questions, split 10 dev / 20
  held-out, graded on five rubric columns: no invented facts · cited · honest
  on unknowns · helpful · right language).
- Where the evidence lives: `docs/EVAL_RESULTS.md` (numbers, ablation table),
  `eval/scoring_sheet.md` (grades), `docs/answer_eval_*.md` (raw runs).
- Targets from PRD §9 (≥90% no invented facts, ≥90% of facts cited, ≥5
  levels/fields, ≥5 countries, ≥2 languages) and what changed after each fix
  round.
- State of play: graded. Held-out run (20 questions, served by the `openrouter/free`
  router): mean 10.65/12 ≈ 88.8%, pass rate 18/20 = 90%; dev answers 10/10. The
  calibrated table lives in `eval/scoring_sheet.md`; totals are to be copied into
  `docs/EVAL_RESULTS.md`.

- **Evaluation methodology & error analysis (held-out run of 2026-11-03; viva-ready):**
  - Setup: 10 dev + 20 held-out questions answered live (Serper search on, ≤3 queries,
    ≤6 sources; two LLM calls per message — planner JSON + answer). All 20 held-out
    answers were served by the `openrouter/free` router, which dynamically selects an
    underlying free model per request (see the headers of
    `docs/answer_eval_held_out*.md`). That per-request routing explains cross-question
    style variance, most visibly q30, where an English pilot-training question was
    answered in Hindi (Language score 0 in `eval/scoring_sheet.md`).
  - Fallback note: during the graded run the provider fallback in `app/llm.py`
    (one retry on 402/429/5xx, timeouts, connection errors, empty choices) was not
    configured, so every completion came from the primary `openrouter/free` router.
    It is now configured — primary `openai/gpt-oss-120b` (Groq), fallback
    `models/gemini-3.5-flash-lite` (Gemini OpenAI-compat) — and both endpoints were
    verified live (200 OK) on 2026-11-03.
  - Failure mode 1 — dangling [n] citations (10/20 held-out rows): the answer model
    emits bracket markers while writing from intermediate search results, but the
    rendered `Sources:` list is the final filtered retrieval set (country filter,
    COMMUNITY labelling, ≤6 cap). When filtering drops or reorders items, inline [n]
    pointers can exceed or misalign with the printed list (q17 cites [6] with 5
    sources listed). It is an attribution-layer defect, not fact fabrication, and is
    graded as a consistent −1 per affected row.
  - Failure mode 2 — parametric hallucination on zero retrieval, q24 vs q26: with
    `Sources: none`, q26 (pre-med distress) correctly produced a warm, statistics-free,
    safe response with no invented helplines, while q24 (University of Ibadan hostel
    fee) failed to abstain and asserted ₦60,000/₦30,000 as what "the documents
    mention" — untraceable amounts from model memory. Identical zero-context inputs,
    opposite outcomes — evidence that the prompt's "couldn't-verify" rule is enforced
    inconsistently across the free models the router picks, and the concrete
    argument for pinning a stable model for the demo.
  - Failure mode 3 — source authority & live-search verification (q16, q17, q18,
    q28): live search rescued sparse local-index coverage. q17's NCLEX-RN,
    jurisprudence-exam and provincial-college (CRNA) claims all check out against the
    live CNO and University of Alberta pages, and q18's €11,904 Sperrkonto figure
    matches its cited germany-visa.org page (the Federal Foreign Office confirms the
    mechanism but defers exact amounts to each mission abroad). The same
    authority-blind search, however, allowed q16 to cite a sponsored
    construction-industry blog for "FoodSafe Level 1 mandatory" and q28 to mislabel
    scholarshipscanada.ca (a private database) as the official government portal —
    the argument for domain-level OFFICIAL weighting and for the government /
    regulator entries now being expanded in `config/sources.yaml`.
  - Numbers and per-row deductions: `eval/scoring_sheet.md` (calibrated numeric table
    + summary statistics); raw runs in `docs/answer_eval_held_out.md` and
    `docs/answer_eval_held_out_rest.md`.

## 6. Limitations

- Curated index: 60 verified official sources (2026-11-03) across 15 countries/regions
  and 11 topics — 55 rich at ingest-parity fetch, zero SSL/403 failures; 294 chunks
  indexed (7.6 MB), full ingest 0 failures. Live search still fills gap topics and
  countries, but is provider-dependent. New entries carry their verification date in
  `notes`; run `python ingest.py --check` before the next ingest to catch pages that
  block bots.
- Two LLM calls plus search put latency at roughly 15–100 s per answer.
- Free-tier LLM quotas can interrupt long eval runs (observed mid-eval 429s;
  see `docs/answer_eval_held_out.md`).
- Single search API and single embedding model; multilingual quality follows
  that model's coverage.
- Citations make facts checkable, not correct; the system is honest about what
  it cannot verify rather than certifying what it does.
- Chat history is browser-held, so nothing survives a clear of the session.

## 7. Ethics and privacy

- No PII collected: no names, phone numbers, Aadhaar or email; profile fields
  and chat text stay in the browser; the server stores nothing.
- Only public documents and user query text are embedded; only profile fields
  and chat text reach the LLM provider; chat content is never logged.
- Vulnerable students first: distress responses warm and practical, pointing
  to counselors; no diagnosis, no pressure.
- No guarantees: eligibility answered as likely/unclear/unlikely with the
  quoted criterion; admissions, scholarships, jobs and salaries never promised;
  fee-charging "guaranteed admission" agents warned about.
- Community content labelled as opinion and never applied as fact; Reddit
  licensing respected (see §8).
- Unclear answers say "I couldn't verify this" — the honest refusal is a safety
  feature, presented clearly in the demo.

## 8. Future scope

From PRD §7 (deliberately out of build): link-following crawlers and scheduled
site monitoring · full provenance/audit trails (the ingest hash-skip is a
deduplication trick only) · accounts and stored history · applying on a
student's behalf · live seat/cutoff tracking · admin dashboards · a mobile app
· Docker/CI/cloud deployment.

Reddit: several developer sites reported in Oct–Nov 2026 that Reddit stopped
accepting new public Data API requests on 31 Oct 2026, that access for
unregistered apps starts closing from 12 Jan 2027, and that public access ends
in March 2027, with licence terms restricting storage and reuse. Consequence
for this project: Reddit threads, if surfaced by the search API, are shown as
links and snippets labelled COMMUNITY (opinion) and are never stored, indexed
or embedded; `BLOCKED_DOMAINS` can hide them entirely. Licensed community
content such as the Stack Exchange API (with attribution) is the proposed
alternative. The report should say the terms must be re-checked before submission.

- Also list the eval-driven upgrades held for Phase 6 (keyword boost for
  acronyms, write-through ingestion of official pages used in live answers) and
  PRD §6 nice-to-haves (verified library, side-by-side comparison, voice input,
  browser-generated plan summary) as future work.
