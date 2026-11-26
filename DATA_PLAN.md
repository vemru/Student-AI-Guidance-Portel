# DATA_PLAN.md — Data sources, vectorization, storage, retrieval

Goal: answer any student's question with **fresh, cited facts** while keeping the
build small. Rule of thumb: **live search for what changes; an index for what is
stable or structured; the LLM only for reasoning and wording.**

## 1. Decisions (fixed unless the human changes them)

| Question | Choice | Why |
|---|---|---|
| Language | **Python 3.11+** (backend + ingest). Plain JS frontend. | Best libraries for LLMs, embeddings, parsing; easy to explain in a viva |
| Database | **ChromaDB, embedded, one local folder (`index/`)** — stores text + vectors + metadata | No server, no SQL, no migrations. Metadata filters built in |
| Other storage | Plain files: `config/sources.yaml`, `.env` | Nothing else needed |
| LLM + embeddings | **OpenAI-compatible client** (`openai` SDK) with `base_url`, key and model from `.env`. Works with OpenRouter, Gemini (AI Studio) or others | Switch provider by changing 3 env vars, zero code change |
| Embedding model | ONE multilingual model, chosen once (e.g. an OpenRouter-listed embedding model or Gemini's embedding model — human checks the current name, price and free-tier limits). Store the model name in every chunk's metadata | Students ask in many languages; mixing models breaks search |
| Search | ONE web-search API (human picks; check free-tier limits) | Live facts + recent news |
| Not used (v1) | Postgres/pgvector, LangChain/LlamaIndex, hybrid BM25, rerank models, scheduler | Adds complexity; revisit only if the eval proves a need |

## 2. Where data comes from

| # | Source | Used for | Stored in index? | Label shown |
|---|---|---|---|---|
| A | **Live web search** (at question time) | Admissions, deadlines, fees, scholarships, job-market news — anything that changes | No (v1). Optional write-through later | OFFICIAL / OTHER + published date |
| B | **Official pages from a human-made list** (`config/sources.yaml`): ministries, exam bodies, scholarship portals, university admission pages, labour-statistics outlook pages, from many countries | Stable guidance: how systems work, pathways, exam structure, eligibility *rules*, "what is X" | **Yes** (fetch each URL once per refresh, no link-following) | OFFICIAL |
| C | **Structured APIs** (human verifies availability, key and terms first) | Numbers that are already structured: education indicators, institution data, occupation outlook, skills | **Yes** (each record → one short text "card") | OFFICIAL / API |
| D | **Community opinion** (see Reddit note) | Student experiences and tips only. **Never** fees, cutoffs, deadlines, eligibility | **No** — shown as links only | COMMUNITY |
| E | **Verified library** (optional, human-written) | Gold-standard entries for the demo region | Yes | VERIFIED |

### Candidate APIs (starting list — human verifies each before use)
World Bank Indicators API (education indicators) · US College Scorecard API ·
O*NET Web Services and BLS data (US occupations/outlook) · ESCO API (EU skills &
occupations) · India's open government data portal (data.gov.in) · Stack Exchange
API (community Q&A with attribution rules). Pick **2–4**, not all. Each must be
checked for: free access, API key needed, rate limits, licence/attribution.
The agent must not assume an API exists or write its fields from memory.

### Reddit — read this before planning
- Reddit's own channels (as reported by several developer sites in Oct–Nov 2026,
  citing Reddit's announcement): **new public Data API requests stopped on
  31 Oct 2026**, access for unregistered apps starts closing 12 Jan 2027, and public
  access ends in **March 2027**. Free access also needed pre-approval and was
  limited to non-commercial use. Reddit's licence terms restrict how its content
  may be stored and used.
- **Conclusion: do not build on the Reddit API, and do not scrape Reddit.** A
  final-sem project would lose its data source mid-evaluation, and scraping
  breaks Reddit's terms.
- **What to do instead:** if the web-search API returns Reddit threads, show them
  as links with the label **COMMUNITY (opinion)** and use at most the snippet the
  search API gives you. Never ingest, store or embed Reddit text. Keep a
  `BLOCKED_DOMAINS` setting so reddit.com can be switched off.
- Human: re-check Reddit's current terms page before the viva; this was
  accurate as of early Nov 2026 and may change.
- For community-style content that **is** licensed for reuse, consider the Stack
  Exchange API (attribution required) as a small optional source.

## 3. `config/sources.yaml` (human-maintained)

```yaml
# The agent must NOT invent URLs or fields. The human fills this in.
- id: <short-id>
  kind: page            # page | api
  url: <official URL>
  country: <ISO code or "global">
  topic: <admission|college|scholarship|career|job_outlook|exam|finance|general>
  level: <school|diploma|ug|pg|working|any>
  ttl_days: 30
  notes: <why this source is trusted>
```
Start with ~10 sources, grow to ~60 across at least 5 countries and several fields.
(Achieved 2026-11-03: 60 entries, 15 countries/regions, 11 topics, 55 rich fetches, 294 chunks indexed — see STATUS.md.)

## 4. Vectorization pipeline (`python ingest.py`, run by hand)

1. **Fetch** each source once (respect robots.txt, 1 request/second, no link-following, descriptive User-Agent). Pages → clean text (use `trafilatura`); PDFs → text only if the human lists them; APIs → JSON.
2. **Clean**: remove menus/footers/cookie text, collapse whitespace, keep headings.
3. **Chunk** pages: split on headings/paragraphs first, then to ~400–600 tokens (≈300–450 words) with ~10–15% overlap. Prepend a header to every chunk: `Title · Country · Topic · (section heading)` — this helps acronyms and short queries match. API records: one record = one card = one chunk.
4. **Metadata** per chunk (all scalar values — Chroma requires it):
   `source_id, source_url, title, source_type (official|api|library), country, topic, level, language, published_at (epoch, optional), fetched_at (epoch), content_hash, embed_model`
5. **Embed** in batches with the single chosen model. If the model supports dimension reduction, use a smaller size (e.g. 768) to save space; use **cosine** distance in Chroma.
6. **Upsert** into one Chroma collection. An unchanged source keeps its embeddings and gets a new last-checked date. A changed source gets new chunks before obsolete chunks are removed.
7. Print a summary: sources fetched, chunks added/skipped, failures. Failures never stop the run.

**Check before you trust a source:** many portals render with JavaScript or block bots, so the extractor returns empty text. `python ingest.py --check` fetches every source in `sources.yaml` and prints how many characters were extracted; sources with almost no text are reported and skipped (no headless browser). Prefer pages with real HTML text, PDFs, or an API. Test your first 10 URLs this way **before** Phase 2 starts.

Size/cost budget for v1: **≤ 5,000 chunks** (≈ 2–3M tokens to embed once — a few cents to well under a dollar at typical embedding prices; check the chosen provider's rate limits). Changing the embedding model = **re-embed everything** (delete `index/` and re-run).

**Freshness (TTL by topic):** admission/scholarship/fees 30 days · exams 60 days · API data 90 days · job-market news is **never** answered from the index alone (always a live search). Chunks past TTL are still usable for general explanation but facts from them must show "last checked <date>" and trigger a live search.

## 5. Retrieval at question time

```
planner (see ARCHITECTURE §1) ──▶ {profile_update, topic, needs_fresh, queries}
   1. Embed the query (queries[0], or the last user message if the planner failed)
   2. Chroma query, top 20. Filter: country ∈ {student's countries, "global"} (+ topic if obvious)
      · If the country is NOT known yet (empty profile, first message): **do not apply the country filter**.
      · If the filtered query returns fewer than 3 chunks: repeat it without the filter.
   3. Re-rank in plain Python:
        score = 0.70·similarity + 0.15·recency + 0.15·source_priority
        source_priority: library 1.0 > official 0.9 > api 0.8
      drop below a minimum similarity; max 2 chunks per URL; keep top 6
   4. Freshness gate → run LIVE SEARCH (the planner's queries, ≤ 3 calls) if ANY of:
        · planner says `needs_fresh`
        · question is about a fact that changes (fees, deadline, cutoff, scholarship, job outlook)
        · best similarity is below threshold, or fewer than 2 good chunks
        · top chunks are past their TTL
   5. Build context from numbered live and indexed sources. One indexed citation can include up to two passages from the same version.
   6. LLM answers in plain text using ONLY that context for facts; cites [n] after each fact; unsupported facts are not allowed
   7. Backend reads the [n] markers → sources[]; uncited context is not shown as a source
```
Tune with the retrieval eval (hit@6, see TASKS Phase 3/5), not by guessing. If acronyms or exact names (exam codes, scheme names) are missed, add a **small keyword boost** in step 3 — only then.

## 6. Guardrails for data

- No PII in documents or embeddings. Only public pages/records and the user's question text are sent to the embedding/LLM provider.
- Respect licences: keep attribution (link + title) on everything shown; don't republish the index.
- Community text is opinion, never fact. Reddit text is never stored.
- Every chunk traces to a `source_url` and `fetched_at`. No chunk without them.
- The agent never writes facts into `sources.yaml`, prompts or tests from its own memory.

## 7. How to evaluate the data side (for the report)

- **Retrieval eval:** 20 questions, each with the expected source URL(s). Measure *hit@6* (is the expected source in the top 6?). Compare: with/without re-rank, with/without live search.
- **Answer eval:** the 30-question set in `TASKS.md` Phase 5 (grounded, cited, honest on unknowns).
- Record results in `docs/EVAL_RESULTS.md`.
