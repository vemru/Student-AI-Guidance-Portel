# Embeddings Plan v2: your idea, reviewed and merged

Your 6-phase idea and my v1 plan agree on the main points: rules stay, embeddings add a semantic layer on top, vectors live in a JSON column (no pgvector), only the query is embedded live, documents are backfilled, and guidance gets RAG. I checked each concrete claim against your code and OpenRouter's live API. Results first, then the merged plan.

## Part 1: Review of your idea

### ✅ Correct, adopted as-is
| Claim | Verified |
|---|---|
| `OPENROUTER_API_KEY` already plumbed | [.env.example:17](file:///home/vamshi/clg%20project/Backend/.env.example#L17), [docker-compose.yml:27-28](file:///home/vamshi/clg%20project/Backend/docker-compose.yml#L27-L28) ✔ |
| Separate env var for the embed model | ✔ Good. The key is shared with `ai_scraper.py` |
| `embed_enabled` kill switch | ✔ Needed for that reason: you can't blank the key without breaking the scraper |
| Colleges have no search ([colleges.py:12-29](file:///home/vamshi/clg%20project/Backend/app/api/routers/colleges.py#L12-L29)) | ✔ `/colleges/semantic` adopted |
| Apply hard filters in SQL first, then cosine | ✔ Adopted (better than my v1, which ignored filters) |
| Fall back to ILIKE instead of 503 | ✔ Adopted (fits the project's fail-soft style better than my v1's 503) |
| Re-embed on write via a **background task** (not in the request path) | ✔ Adopted, with one fix (see below) |
| **Dedup on ingest** (Phase 5) | ✔ **Real bug today.** `seed.py:155` has *"AICTE Pragati Scholarship **Scheme** for Girls"*, `real_data.json:46` has *"AICTE Pragati Scholarship for Girls"*. The same goes for Saksham. Running `POST /external/sync` after `seed.py` inserts duplicates because [external.py:59](file:///home/vamshi/clg%20project/Backend/app/api/routers/external.py#L59) only checks exact titles |
| Log `latency_ms`, `cache_hit`, fallback | ✔ One log line, cheap |
| Truncate input at ~6000 chars | ✔ Harmless one-slice guard |

### ❌ Factually wrong (checked live)
| Claim | Reality | Fix |
|---|---|---|
| Use `nvidia/llama-nemotron-embed-vl-1b-v2` (paid) in prod | `GET /api/v1/models/nvidia/llama-nemotron-embed-vl-1b-v2/endpoints` returns **`"endpoints": []`**. No provider serves it, so every call would fail. Only `:free` exists (served by Nvidia, $0) | Default to `:free`; keep the slug configurable so you can switch when a paid endpoint appears |
| "~8 KB/row" at 2048 dims | JSON stores floats as text: **2048 floats ≈ 43 KB/row**. 1024 floats rounded to 6 decimals ≈ 11 KB | Irrelevant at ~40 rows, but see the dimension question |
| "Later: pgvector `Vector(2048)` + `<=>`" | pgvector's HNSW/IVFFlat indexes cap `vector` at **2000 dims**. `vector(2048)` can only do slow exact scans | Store 1024-dim (Matryoshka truncation) now, or plan for `halfvec(2048)` later |
| Retry on `429/529` | `529` is not an OpenRouter code (it's Anthropic's). Also, the free tier's **daily** 429 (~50 req/day) won't clear with backoff, so retrying in a live request only adds latency | Retry 429/502/503 **only in the backfill script**. Live query: one attempt, then fall back |
| `embed_model` field + `OPENROUTER_EMBED_MODEL` env var | pydantic-settings maps env `EMBED_MODEL` to field `embed_model`. `OPENROUTER_EMBED_MODEL` would be **silently ignored** | Name the field `openrouter_embed_model` |

### ⚠️ Missing or risky
1. **`openrouter_api_key` isn't in `Settings`.** [config.py](file:///home/vamshi/clg%20project/Backend/app/core/config.py) has no such field (`extra="ignore"` silently drops it). Your plan never adds it, so the service would have no key.
2. **No query/passage split.** The model is *asymmetric*: questions and documents must be encoded differently. OpenRouter lists `supported_parameters: []` (no `input_type`), so we add `"query: "` / `"passage: "` prefixes. Without them, retrieval quality drops noticeably.
3. **Phase 4 refers to code that isn't in this folder.** "OpenRouter-chat → Ollama → Gemini" is wrong here: [ai_guidance.py](file:///home/vamshi/clg%20project/Backend/app/services/ai_guidance.py#L260-L299) is only Ollama → Gemini → template. "You already do link-strip filtering" and the "btech clg hijacked" fix were in the lost `verify.py` and TUI. None of that exists, so I won't rely on it.
4. **Phase 4's separate "Semantic Retrieved" block has no eligibility gate.** You have 15 scholarships, so "top 20 semantic" means *all of them*, including SC-only or PWD-only schemes. The LLM would then recommend them to a General, non-PWD student. **Fix:** one ranked block with eligible first, then `0.6·rule + 0.4·similarity`, plus each item's eligibility flag. Colleges get their own semantic block (they have no eligibility rules).
5. **"LDCE ranks over SVNIT" isn't guaranteed.** SVNIT's `eligibility_notes` reads *"…**no diploma lateral entry** into NITs"* ([seed.py:52](file:///home/vamshi/clg%20project/Backend/seed.py#L52)). Embeddings handle negation badly, so that text sits close to the query "diploma lateral entry". Mitigation: `college_text` states `Lateral entry for diploma holders: Yes/No` explicitly, and we **test this exact query live**. If SVNIT still wins, add a small rule boost from the `lateral_entry` column.
6. **The "Pragati 0.81, Saksham 0.62" numbers are made up.** Thresholds (`COLLEGE_MIN_SIM`, dedup cut-off) must come from real scores measured during verification.
7. **Dedup at 0.92 can drop real data.** For example, "Post-Matric Scholarship for SC (Gujarat)" vs "…for ST (Gujarat)" can score >0.92 against each other. Mitigations: candidates must share `state` **and** `education_level` **and** `category`; calibrate the threshold on the real Pragati/Saksham pairs; log every skip.
8. **Background task session.** The request's `db` is closed by the time the task runs, so the task must open its own `SessionLocal()`. It must also return early when embeddings are disabled, so tests never touch it.
9. **Tests would hit the network.** pytest loads your real key from `Backend/.env`, and admin-create tests would then trigger real embed calls. `conftest.py` must blank `OPENROUTER_API_KEY`.
10. **`/health/embeddings` uses the free quota.** Each call is 1 of ~50 daily requests. Make it **admin-only** and never put it in the compose healthcheck.
11. **Small bugs to avoid:** `f"{provider}"` renders the text `"None"` for nulls (use `or ''`). `lru_cache` would **cache a failed `None`** and keep failing (use the raise-inside-cache trick). The return type should be `list[list[float]] | None`.
12. **Skip:** `embedding_updated_at` (nothing would read it; `--force` handles model changes), `scripts/` subfolder (`from app...` imports break when run from there; other scripts live in `Backend/` root), ">20 % fallback alert" (no alerting infra; the log line is enough).

---

## Part 2: Merged plan

```mermaid
flowchart TD
    subgraph Write["Write path"]
        W1["seed.py / admin POST, PATCH / external sync"] --> W2["commit row"]
        W2 --> W3["BackgroundTask: embed_rows(ids) with own SessionLocal"]
        W3 --> W4["embed_texts(passage) batch 32, truncate 1024, normalise"]
        W4 --> DB[("embedding JSON")]
        W0["external sync / ai_scraper"] --> D1{"exact title?"}
        D1 -->|no| D2["embed + cosine vs same state/level/category"]
        D2 -->|"above threshold"| SKIP["skip + log duplicate"]
    end
    subgraph Read["Read path"]
        Q["question"] --> E["embed_query (LRU, 1 try, no retry)"]
        E -->|None| F["fallback: ILIKE / rule ranking"]
        E --> C["cosine vs SQL-filtered candidates"]
        DB --> C
        C --> S1["GET /scholarships/semantic"]
        C --> S2["GET /colleges/semantic"]
        C --> G["/guidance: eligible-first hybrid + college block"]
    end
```

### 1. Config
#### [MODIFY] [config.py](file:///home/vamshi/clg%20project/Backend/app/core/config.py)
```python
    # --- Embeddings (OpenRouter) ---
    openrouter_api_key: str = ""   # shared with ai_scraper.py
    openrouter_embed_model: str = "nvidia/llama-nemotron-embed-vl-1b-v2:free"  # only served variant
    embed_enabled: bool = True     # kill switch without blanking the shared key
    embed_dim: int = 1024          # Matryoshka truncation of native 2048 (see Open Q1)
```
#### [MODIFY] `.env.example`, `docker-compose.yml`
Add `OPENROUTER_EMBED_MODEL` and `EMBED_ENABLED`.

---

### 2. Storage
#### [MODIFY] [models.py](file:///home/vamshi/clg%20project/Backend/app/db/models.py)
Add `embedding = Column(JSON, nullable=True)` to `Scholarship` and `College`. Not exposed in response schemas.
#### [NEW] `alembic/versions/7d1e4a2b9c0f_add_embeddings.py`
`down_revision = "5c7d2e9a1b3f"`.

---

### 3. Service
#### [NEW] `app/services/embeddings.py`
```python
_URL = "https://openrouter.ai/api/v1/embeddings"

def enabled() -> bool:
    return settings.embed_enabled and bool(settings.openrouter_api_key)

def embed_texts(texts: list[str], kind: str, retries: int = 0) -> list[list[float]] | None:
    """kind: 'query' | 'passage' (asymmetric model). retries>0 only from backfill."""
    if not enabled() or not texts:
        return None
    payload = {"model": settings.openrouter_embed_model, "encoding_format": "float",
               "input": [f"{kind}: {t[:6000]}" for t in texts]}
    for attempt in range(retries + 1):
        t0 = time.perf_counter()
        try:
            r = httpx.post(_URL, json=payload, timeout=30,
                           headers={"Authorization": f"Bearer {settings.openrouter_api_key}"})
            if r.status_code in (429, 502, 503) and attempt < retries:
                time.sleep(2 ** attempt * 5); continue
            r.raise_for_status()
            data = sorted(r.json()["data"], key=lambda d: d["index"])
            logger.info("embed kind=%s n=%d latency_ms=%d", kind, len(texts),
                        (time.perf_counter() - t0) * 1000)
            return [_normalise(d["embedding"][: settings.embed_dim]) for d in data]
        except Exception:
            logger.warning("embed failed (attempt %d)", attempt + 1, exc_info=True)
    return None

# _normalise (unit length, rounded to 6 dp), cosine (= dot product, both normalised),
# embed_query (lru_cache, raises inside cache so failures aren't cached),
# similarities(qvec, rows) -> {id: score}   # ponytail: O(n) scan; pgvector past ~10k rows
# scholarship_text(s), college_text(c)      # None-safe; college states lateral entry Yes/No
# embed_rows(model_cls, ids)                # BackgroundTask: own SessionLocal, batch 32
# find_duplicate(db, s_data) -> Scholarship | None   # same state+level+category, > DEDUP_SIM
```

---

### 4. Indexing
#### [NEW] `Backend/backfill_embeddings.py` (in `Backend/` root, next to `seed.py`)
Embeds rows `WHERE embedding IS NULL` (or all with `--force`), 32 per call, `retries=3`.
#### [MODIFY] [scholarships.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/scholarships.py#L79-L123), [colleges.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/colleges.py#L40-L70)
Create and update handlers take `background_tasks: BackgroundTasks`. After `commit()`, they call `background_tasks.add_task(embed_rows, models.Scholarship, [row.id])`.

---

### 5. Semantic search
#### [MODIFY] [scholarships.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/scholarships.py)
- Extract the filter block (lines 28-59) into `_apply_filters(query, …)`, used by both the old and new endpoints.
- `GET /scholarships/semantic?q=&limit=10&state=&category=&education_level=…`, **declared above `/{scholarship_id}`** (otherwise you get a 422).
- Response: `{"mode": "semantic" | "keyword", "model": "...", "results": [{"semantic_score": 0.71 | null, "scholarship": {...}}]}`. Uses `keyword` mode (existing ILIKE) when the query embedding fails.
#### [MODIFY] [colleges.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/colleges.py)
`GET /colleges/semantic?q=&limit=10&state=`, same shape. Declared above `/{college_id}`.
#### [MODIFY] [schemas.py](file:///home/vamshi/clg%20project/Backend/app/db/schemas.py)
`ScholarshipHit`, `CollegeHit`, `SemanticResponse[...]` models.

---

### 6. RAG in guidance
#### [MODIFY] [recommendations.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/recommendations.py#L147-L180)
1. `matches = get_recommendations(profile, all_scholarships)`: all rows, rule-scored.
2. `qvec = await run_in_threadpool(embed_query, question)`. **Only the question text is sent, never the profile** (privacy, see Open Q2).
3. If `qvec`: sort by `(eligible, 0.6·score/100 + 0.4·sim)`; colleges = top 3 with `sim ≥ COLLEGE_MIN_SIM`.
4. `matches[:5]` + colleges → `generate_guidance`. The response gets `retrieval: "semantic" | "rules"`.
#### [MODIFY] [ai_guidance.py](file:///home/vamshi/clg%20project/Backend/app/services/ai_guidance.py#L30-L73)
`_build_prompt` gets a `## Relevant Colleges from Our Database` block. The provider chain is unchanged.

---

### 7. Dedup on ingest
#### [MODIFY] [external.py](file:///home/vamshi/clg%20project/Backend/app/api/routers/external.py#L57-L63), [ai_scraper.py](file:///home/vamshi/clg%20project/Backend/ai_scraper.py#L156-L160)
Exact title first (kept). Otherwise `find_duplicate()` → skip and `logger.info("dedup: %r ~ %r (%.3f)")`. New rows store the vector computed during dedup, so they need no extra call. The sync response gains `skipped_as_duplicate`. `fetch_colleges.py` is skipped: its API names are canonical and exact match is enough.

---

### 8. Ops
#### [MODIFY] [main.py](file:///home/vamshi/clg%20project/Backend/app/main.py)
`GET /health/embeddings`, **admin-only**: embeds `"ping"` and returns `{model, dim, latency_ms}`. Not in the compose healthcheck.

---

### 9. Tests
#### [MODIFY] [conftest.py](file:///home/vamshi/clg%20project/Backend/tests/conftest.py)
`os.environ["OPENROUTER_API_KEY"] = ""`.
#### [NEW] `tests/test_embeddings.py`
Monkeypatches `httpx.post` and `embed_texts`. No network.
- Response parsing: index ordering, truncation to `embed_dim`, unit norm, the `"query: "` prefix in the payload.
- A 500 → `None`; no retry on the live path.
- The cache doesn't store failures.
- `/scholarships/semantic`: semantic order with fake vectors; `mode == "keyword"` when disabled; rows with NULL embedding skipped.
- `/colleges/semantic` happy path.
- `/guidance`: eligible-first ordering holds even when an ineligible row has the higher similarity (regression for item ⚠️4); `retrieval == "rules"` when the embed fails.
- `find_duplicate`: matches the same state/level/category above the threshold; ignores a different category.

## Open Questions

> [!IMPORTANT]
> **Q1: Dimensions.** I recommend **1024** (truncated + normalised): 11 KB/row and indexable with pgvector later. Pick **2048** only if you want maximum accuracy and accept `halfvec` later. At ~40 rows, accuracy differences won't be measurable.

> [!WARNING]
> **Q2: Privacy on `:free`.** There's no paid endpoint, so `:free` is the only option today. The catalog is public data, and the plan sends **only the question text** (never income/category/PWD). Is that acceptable for your demo? If not, the alternative is running the open-weight model locally, which is heavy on your 7 GB RAM box.

> [!IMPORTANT]
> **Q3: Dedup action.** Should near-duplicates be **skipped** (as you proposed) or **inserted with `is_active=False`** so an admin can review them? Skipping is simpler. Flagging can't lose data.

## Verification Plan

### Automated Tests
```bash
cd Backend && pytest -q        # existing suite + test_embeddings.py
```

### Live checks (your key, ~10 of the 50 daily requests)
1. **Probe:** embed one query and two passages. Confirm 2048 floats come back and that the relevant passage scores higher. Compare prefixes vs no prefixes to confirm the prefixes help.
2. `docker compose up --build` → migration → `python seed.py` → `python backfill_embeddings.py` → all rows non-NULL.
3. **Calibrate dedup:** score seed vs `real_data.json` Pragati and Saksham pairs (should be high), plus an unrelated pair (low). Set `DEDUP_SIM` between them. Then `POST /external/sync` should report those as `skipped_as_duplicate`.
4. `GET /scholarships/semantic?q=financial help for girl engineer` → Pragati near the top (the old `search_query` returns 0).
5. `GET /colleges/semantic?q=diploma to degree CSE lateral entry Gujarat` → check LDCE vs SVNIT (risk ⚠️5). Add a `lateral_entry` boost only if needed.
6. `/guidance` with a General, non-PWD profile asking about PWD scholarships → Saksham **must not** be presented as eligible. Then ask "how to get into LDCE" → LDCE appears in the college block.
7. `EMBED_ENABLED=false` → everything works with `mode: keyword` / `retrieval: rules`.
