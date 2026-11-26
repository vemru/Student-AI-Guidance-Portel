from unittest.mock import Mock
import pytest
import ingest
import app.retrieval as retrieval
import app.store as store


@pytest.fixture
def indexed_page(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "INDEX_DIR", str(tmp_path))
    monkeypatch.setattr(store, "_client", None)
    monkeypatch.setattr(store, "_collection", None)
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    source = {"id": "fixture", "url": "https://example.org/guide", "ttl_days": 60}
    ingest.index_source(source, "Sample source content", "Guide", "fixture-hash")
    return source


def test_chunking_and_headers():
    text = "word " * 600
    header = "Title · IN · admission"
    chunks = ingest.chunk_text(text, header, chunk_words=350, overlap=40)
    assert len(chunks) == 2
    assert chunks[0].startswith("Title · IN · admission\n\nword word")
    assert chunks[1].startswith("Title · IN · admission\n\nword word")


def test_metadata_present(indexed_page):
    chunks = store.query_chunks([0.1] * 8, n_results=1)
    meta = chunks[0]["metadata"]
    required_keys = [
            "source_id", "source_url", "title", "source_type",
            "country", "topic", "level", "language", "published_at",
            "fetched_at", "content_hash", "embed_model", "ttl_days"
    ]
    assert set(required_keys) <= meta.keys()
    assert meta["ttl_days"] == indexed_page["ttl_days"]


def test_rerank_scoring_order():
    high_sim = {"similarity": 0.85, "metadata": {"source_type": "official", "fetched_at": 1000}}
    low_sim = {"similarity": 0.30, "metadata": {"source_type": "official", "fetched_at": 1000}}
    score_high = retrieval.rank_chunk(high_sim)
    score_low = retrieval.rank_chunk(low_sim)
    assert score_high > score_low


def test_filter_fallback_on_few_results(indexed_page):
    chunks, _ = retrieval.retrieve("international classifications", country="NON_EXISTENT_COUNTRY")
    assert chunks[0]["metadata"]["source_url"] == indexed_page["url"]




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






def test_failed_index_write_preserves_old_chunks(monkeypatch):
    collection = Mock()
    collection.get.return_value = {"ids": ["fixture_0", "fixture_1"]}
    collection.count.return_value = 2
    collection.upsert.side_effect = RuntimeError("index write failed")
    monkeypatch.setattr(store, "get_collection", lambda: collection)
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    source = {"id": "fixture", "url": "https://example.org/guide"}
    with pytest.raises(RuntimeError, match="index write failed"):
        ingest.index_source(source, "Sample source content", "Guide", "new-hash")
    collection.delete.assert_not_called()


def test_unchanged_source_advances_last_checked_without_reembedding(indexed_page):
    metadata = {"fetched_at": 1800000000, "ttl_days": 90}
    assert store.refresh_unchanged_source(indexed_page["url"], indexed_page["id"],
                                          "fixture-hash", ingest.llm.EMBED_MODEL, metadata)
    stored = store.query_chunks([0.1] * 8, n_results=1)[0]["metadata"]
    assert stored["fetched_at"] == 1800000000
    assert stored["ttl_days"] == 90
    assert stored["content_hash"] == "fixture-hash"


def test_index_limit_preserves_previous_chunks(indexed_page, monkeypatch):
    monkeypatch.setattr(store, "MAX_CHUNKS", 1)
    ingest.index_source(indexed_page, "Replacement source content", "Guide", "replacement-hash")

    with pytest.raises(ValueError, match="index limit"):
        ingest.index_source(indexed_page, "sample content " * 300, "Guide", "large-hash")

    chunks = store.query_chunks([0.1] * 8)
    assert len(chunks) == 1
    assert chunks[0]["metadata"]["content_hash"] == "replacement-hash"
