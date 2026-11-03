from unittest.mock import patch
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


def test_metadata_present():
    chunks = store.query_chunks([0.1] * 768, n_results=1)
    if chunks:
        meta = chunks[0]["metadata"]
        required_keys = [
            "source_id", "source_url", "title", "source_type",
            "country", "topic", "level", "language", "published_at",
            "fetched_at", "content_hash", "embed_model"
        ]
        for key in required_keys:
            assert key in meta, f"Missing required metadata key: {key}"


def test_rerank_scoring_order():
    high_sim = {"similarity": 0.85, "metadata": {"source_type": "official", "fetched_at": 1000}}
    low_sim = {"similarity": 0.30, "metadata": {"source_type": "official", "fetched_at": 1000}}
    score_high = retrieval.rank_chunk(high_sim)
    score_low = retrieval.rank_chunk(low_sim)
    assert score_high > score_low


def test_filter_fallback_on_few_results():
    # If country has 0 or 1 results in DB, query falls back to unfiltered to return available global results
    chunks, _ = retrieval.retrieve("international classifications", country="NON_EXISTENT_COUNTRY")
    assert len(chunks) > 0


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


def test_content_hash_skip():
    # If the hash in the database matches the newly computed hash, existing hash is returned
    existing_hash = store.get_existing_hash("https://www.bls.gov/ooh/")
    assert existing_hash is not None and len(existing_hash) == 64
