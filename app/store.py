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
        _collection = _client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def get_existing_hash(url: str) -> str | None:
    coll = get_collection()
    res = coll.get(where={"source_url": url}, limit=1, include=["metadatas"])
    if res and res["metadatas"]:
        return res["metadatas"][0].get("content_hash")
    return None


def delete_by_url(url: str) -> None:
    coll = get_collection()
    coll.delete(where={"source_url": url})


def upsert_chunks(ids: list[str], docs: list[str], embeddings: list[list[float]], metadatas: list[dict]) -> None:
    if not ids:
        return
    coll = get_collection()
    coll.upsert(ids=ids, documents=docs, embeddings=embeddings, metadatas=metadatas)


def query_chunks(query_embedding: list[float], n_results: int = 20, where: dict | None = None) -> list[dict]:
    coll = get_collection()
    count = coll.count()
    if count == 0:
        return []
    limit = min(n_results, count)

    kwargs = {
        "query_embeddings": [query_embedding],
        "n_results": limit,
        "include": ["documents", "metadatas", "distances"],
    }
    if where:
        kwargs["where"] = where

    res = coll.query(**kwargs)
    out = []
    if not res or not res["ids"] or not res["ids"][0]:
        return out

    ids = res["ids"][0]
    docs = res["documents"][0]
    metas = res["metadatas"][0]
    dists = res["distances"][0]

    for i in range(len(ids)):
        dist = dists[i]
        sim = max(0.0, min(1.0, 1.0 - dist))
        out.append({
            "id": ids[i],
            "text": docs[i],
            "metadata": metas[i],
            "similarity": sim,
        })
    return out


def count_chunks() -> int:
    return get_collection().count()
