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


def test_alternate_query_preserves_the_strongest_match(monkeypatch):
    guide = {"id": "guide", "similarity": 0.88, "metadata": {"source_url": "https://example.org/guide"}}
    overview = {"id": "overview", "similarity": 0.64, "metadata": {"source_url": "https://example.org/overview"}}
    query = Mock(side_effect=[[guide, overview], [{**guide, "similarity": 0.32}]])
    monkeypatch.setattr(retrieval.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    monkeypatch.setattr(store, "query_chunks", query)

    chunks, _ = retrieval.retrieve("engineering application criteria", alt_query="how do I apply?")

    assert [(chunk["id"], chunk["similarity"]) for chunk in chunks] == [("guide", 0.88), ("overview", 0.64)]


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
    assert "last checked 2023-11-14" in ctx
    assert "published 2023-11-14" not in ctx


def test_numbered_context_keeps_two_passages_from_the_same_page():
    guide = {"source_url": "https://example.org/guide", "source_type": "official", "fetched_at": 1700000000}
    chunks = [
        {"text": "The guide explains who can apply.", "metadata": guide},
        {"text": "An unrelated result.", "metadata": {"source_url": "https://example.org/other"}},
        {"text": "The next section explains how to apply.", "metadata": guide},
    ]

    context, sources = retrieval.build_numbered_context(chunks, max_sources=1)

    assert [source["url"] for source in sources] == [guide["source_url"]]
    assert "The guide explains who can apply.\n\nThe next section explains how to apply." in context
    assert "An unrelated result." not in context


def test_numbered_context_keeps_different_indexed_versions_separate():
    url = "https://example.org/guide"
    chunks = [
        {"text": "The selected version of the guide.", "metadata": {"source_url": url, "content_hash": "current"}},
        {"text": "The superseded version of the guide.", "metadata": {"source_url": url, "content_hash": "prior"}},
    ]

    context, sources = retrieval.build_numbered_context(chunks)

    assert [source["url"] for source in sources] == [url]
    assert "The selected version" in context
    assert "The superseded version" not in context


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


def test_unavailable_index_requests_live_search_on_each_call(monkeypatch):
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    unavailable = Mock(side_effect=[RuntimeError("index unavailable"), AttributeError("index uninitialized")])
    monkeypatch.setattr(store, "query_chunks", unavailable)
    for _ in range(2):
        assert retrieval.retrieve("study options", country="CA") == ([], True)


@pytest.mark.parametrize("status,allowed", [(None, False), (503, False), (404, True), (200, False)])
def test_robots_unavailable_or_disallowed(monkeypatch, status, allowed):
    monkeypatch.setattr(ingest, "ROBOTS_CACHE", {})
    response = Mock(status_code=status, text="User-agent: *\nDisallow: /guide")
    get = Mock(return_value=response, side_effect=ingest.httpx.ReadTimeout("timeout") if status is None else None)
    monkeypatch.setattr(ingest.httpx, "get", get)
    assert ingest.is_allowed_by_robots("https://example.org/guide") is allowed


def test_url_change_and_shorter_source_preserve_library_same_id(indexed_page):
    ingest.ingest_library([{"id": "fixture", "text": "Verified library fact.",
                            "url": "https://example.org/library-fixture", "title": "Library fixture"}])
    ingest.index_source(indexed_page, "word " * 400, "Guide", "long-hash")
    assert store.count_chunks() == 3
    moved = {**indexed_page, "url": "https://example.org/guide-v2"}
    ingest.index_source(moved, "Short replacement content", "Guide", "short-hash")

    chunks = store.query_chunks([0.1] * 8)
    assert sorted(chunk["id"] for chunk in chunks) == ["fixture_0", "lib_fixture"]
    official = [chunk for chunk in chunks if chunk["metadata"]["source_type"] == "official"]
    library = [chunk for chunk in chunks if chunk["metadata"]["source_type"] == "library"]
    assert [(chunk["metadata"]["source_url"], chunk["metadata"]["content_hash"]) for chunk in official] \
        == [("https://example.org/guide-v2", "short-hash")]
    assert [(chunk["metadata"]["source_id"], chunk["metadata"]["source_url"]) for chunk in library] \
        == [("fixture", "https://example.org/library-fixture")]


def test_eu_source_retrieved_for_de_despite_three_other_hits(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "INDEX_DIR", str(tmp_path))
    monkeypatch.setattr(store, "_client", None)
    monkeypatch.setattr(store, "_collection", None)
    monkeypatch.setattr(ingest.llm, "embed", lambda texts: [[0.1] * 8 for _ in texts])
    for sid, country in [("eu-guide", "EU"), ("local1", "DE"), ("local2", "DE"),
                         ("local3", "DE"), ("other", "CA")]:
        ingest.index_source({"id": sid, "url": f"https://example.org/{sid}", "country": country},
                            f"{country} study guidance content", sid, f"{sid}-hash")

    chunks, _ = retrieval.retrieve("study guidance", country="DE", regional_only=True)

    assert {chunk["metadata"]["source_id"] for chunk in chunks} == {"eu-guide", "local1", "local2", "local3"}
