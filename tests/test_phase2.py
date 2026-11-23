import pytest
import ingest
import app.retrieval as retrieval
import app.store as store


def test_chunking_and_headers():
    text = "word " * 600
    header = "Title · IN · admission"
    chunks = ingest.chunk_text(text, header, chunk_words=350, overlap=40)
    assert len(chunks) == 2
    assert chunks[0].startswith("Title · IN · admission\n\nword word")
    assert chunks[1].startswith("Title · IN · admission\n\nword word")


@pytest.fixture
def seeded_index(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "INDEX_DIR", str(tmp_path / "index"))
    monkeypatch.setattr(store, "_client", None)
    monkeypatch.setattr(store, "_collection", None)
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    source = {"id": "sample", "url": "https://example.gov/sample", "country": "CA"}
    ingest.index_source(source, "Sample source text " * 12, "Sample", "a" * 64)
    return source


def test_metadata_present(seeded_index):
    chunks = store.query_chunks([0.1] * 8, n_results=1)
    assert len(chunks) == 1
    meta = chunks[0]["metadata"]
    required_keys = {
        "source_id", "source_url", "title", "source_type",
        "country", "topic", "level", "language", "published_at",
        "fetched_at", "content_hash", "embed_model",
    }
    assert required_keys <= meta.keys()
    assert meta["source_url"] == seeded_index["url"]


def test_rerank_scoring_order():
    high_sim = {"similarity": 0.85, "metadata": {"source_type": "official", "fetched_at": 1000}}
    low_sim = {"similarity": 0.30, "metadata": {"source_type": "official", "fetched_at": 1000}}
    score_high = retrieval.rank_chunk(high_sim)
    score_low = retrieval.rank_chunk(low_sim)
    assert score_high > score_low


def test_filter_fallback_on_few_results(seeded_index):
    chunks, _ = retrieval.retrieve("sample source", country="DE")
    assert [chunk["metadata"]["source_url"] for chunk in chunks] == [seeded_index["url"]]


def test_context_building():
    sample_chunks = [{
        "text": "Eligibility for scholarship is merit based.",
        "metadata": {
            "title": "National Scholarships",
            "source_url": "https://scholarships.gov.in/All-Scholarships",
            "source_type": "official",
            "fetched_at": 1700000000,
        },
        "similarity": 0.75,
    }]
    ctx, sources = retrieval.build_numbered_context(sample_chunks)
    assert "[1] National Scholarships" in ctx
    assert len(sources) == 1
    assert sources[0]["url"] == "https://scholarships.gov.in/All-Scholarships"


def test_content_hash_skip(seeded_index):
    assert store.get_existing_hash(seeded_index["url"]) == "a" * 64


def test_optional_lookup_failures_keep_primary_chunks(seeded_index, monkeypatch):
    primary = store.query_chunks([0.1] * 8)

    def query(embedding, n_results, where):
        if where is None:
            raise RuntimeError("unfiltered lookup unavailable")
        return primary

    def embed(texts):
        if texts == ["alternate"]:
            raise RuntimeError("alternate embedding unavailable")
        return [[0.1] * 8]

    monkeypatch.setattr(store, "query_chunks", query)
    monkeypatch.setattr(retrieval.llm, "embed", embed)
    chunks, needs_live = retrieval.retrieve("primary", country="CA", alt_query="alternate")
    assert chunks[0]["metadata"]["source_url"] == seeded_index["url"]
    assert needs_live


def test_unchanged_ingest_refreshes_metadata_without_embedding(seeded_index, monkeypatch):
    import hashlib

    text = "Sample source text " * 12
    source = {**seeded_index, "ttl_days": 90}
    monkeypatch.setattr(ingest.time, "time", lambda: 1_700_000_000)
    ingest.index_source(source, text, "Sample", hashlib.sha256(text.encode()).hexdigest())
    monkeypatch.setattr(ingest.time, "time", lambda: 1_710_000_000)
    monkeypatch.setattr(ingest.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(ingest.yaml, "safe_load", lambda file: [source])
    monkeypatch.setattr(ingest, "is_allowed_by_robots", lambda url: True)
    monkeypatch.setattr(ingest, "fetch_text_and_title", lambda url: (text, "Sample"))
    calls = []
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: calls.append(texts))

    ingest.run()
    metadata = store.query_chunks([0.1] * 8)[0]["metadata"]
    assert metadata["fetched_at"] == 1_710_000_000
    assert metadata["ttl_days"] == 90
    assert metadata["source_id"] == source["id"]
    assert calls == []
