import chromadb
from chromadb.config import Settings

INDEX_DIR = "./index"
COLLECTION_NAME = "guidance_chunks"
MAX_CHUNKS = 5000
_client = None
_collection = None


def get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=INDEX_DIR, settings=Settings(anonymized_telemetry=False))
        _collection = _client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    return _collection


def refresh_unchanged_source(url, source_id, content_hash, embed_model, metadata):
    collection = get_collection()
    current = collection.get(where=_page_filter(url), include=["metadatas"])
    matches = all(row.get("source_id") == source_id and row.get("content_hash") == content_hash
                  and row.get("embed_model") == embed_model for row in current["metadatas"])
    if current["ids"] and matches:
        collection.update(ids=current["ids"], metadatas=[metadata] * len(current["ids"]))
        return True
    return False


def _page_filter(url):
    return {"$and": [{"source_url": url}, {"source_type": "official"}]}


def replace_chunks(ids, docs, embeddings, metadatas, *, url=None):
    if not ids or len(set(ids)) != len(ids) or len(embeddings) != len(ids) or not all(embeddings):
        raise ValueError("Index replacement requires one embedding per unique chunk")
    where = _page_filter(url) if url is not None else {"source_type": "library"}
    collection = get_collection()
    stale_ids = set(collection.get(where=where, include=[])["ids"])
    if url is not None and metadatas and metadatas[0].get("source_id"):
        same_source = {"$and": [{"source_type": "official"}, {"source_id": metadatas[0]["source_id"]}]}
        stale_ids.update(collection.get(where=same_source, include=[])["ids"])
    if collection.count() - len(stale_ids) + len(ids) > MAX_CHUNKS:
        raise ValueError(f"Replacement would exceed the {MAX_CHUNKS}-chunk index limit")
    upsert_chunks(ids, docs, embeddings, metadatas)
    obsolete = sorted(stale_ids - set(ids))
    if obsolete:
        collection.delete(ids=obsolete)


def upsert_chunks(ids, docs, embeddings, metadatas) -> None:
    if ids:
        get_collection().upsert(ids=ids, documents=docs, embeddings=embeddings, metadatas=metadatas)


def query_chunks(query_embedding: list[float], n_results: int = 20, where: dict | None = None) -> list[dict]:
    coll = get_collection()
    count = coll.count()
    if count == 0:
        return []
    kwargs = {"query_embeddings": [query_embedding], "n_results": min(n_results, count),
              "include": ["documents", "metadatas", "distances"]}
    if where:
        kwargs["where"] = where
    res = coll.query(**kwargs)
    if not res or not res["ids"] or not res["ids"][0]:
        return []
    return [{"id": i, "text": d, "metadata": m, "similarity": max(0.0, min(1.0, 1.0 - dist))}
            for i, d, m, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0])]


def count_chunks() -> int:
    return get_collection().count()
