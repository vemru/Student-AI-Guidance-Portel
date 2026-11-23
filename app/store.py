import chromadb
from chromadb.config import Settings

INDEX_DIR = "./index"
COLLECTION_NAME = "guidance_chunks"
_client = None
_collection = None


def get_collection():
    global _client, _collection
    if _collection is None:
        _client = chromadb.PersistentClient(path=INDEX_DIR, settings=Settings(anonymized_telemetry=False))
        _collection = _client.get_or_create_collection(name=COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
    return _collection


def get_existing_hash(url: str) -> str | None:
    res = get_collection().get(where={"source_url": url}, limit=1, include=["metadatas"])
    return res["metadatas"][0].get("content_hash") if res and res["metadatas"] else None


def refresh_source(url: str, content_hash: str, fetched_at: int, ttl_days: int) -> None:
    collection = get_collection()
    where = {"$and": [{"source_url": url}, {"content_hash": content_hash}, {"source_type": "official"}]}
    ids = collection.get(where=where, include=[])["ids"]
    if ids:
        metadata = {"fetched_at": fetched_at, "ttl_days": ttl_days}
        collection.update(ids=ids, metadatas=[metadata] * len(ids))


def delete_by_url(url: str) -> None:
    get_collection().delete(where={"source_url": url})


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


def delete_library_chunks() -> None:
    get_collection().delete(where={"source_type": "library"})
