"""Qdrant access. Every function takes user_id and applies it as a filter: there is no unscoped search."""
import threading
from functools import lru_cache, wraps

import numpy as np
from qdrant_client import QdrantClient, models

from app.core.config import get_settings
from app.embeddings.engine import get_embedder

# Embedded Qdrant is a Python object shared by the API and worker threads; a server needs no lock.
_lock = threading.RLock()


def serialised(fn):
    @wraps(fn)
    def inner(*args, **kwargs):
        if get_settings().qdrant_url:
            return fn(*args, **kwargs)
        with _lock:
            return fn(*args, **kwargs)
    return inner


@lru_cache
def client() -> QdrantClient:
    s = get_settings()
    if s.qdrant_url:
        return QdrantClient(url=s.qdrant_url, api_key=s.qdrant_api_key or None, timeout=30)
    path = s.data_dir / "qdrant"
    path.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(path), force_disable_check_same_thread=True)


@lru_cache
def collection(kind: str) -> str:
    """kind is 'chunks' or 'memories'. The model version in the name keeps vector spaces apart."""
    embedder = get_embedder()
    name = f"{kind}__{embedder.version}".replace("/", "_")
    if not client().collection_exists(name):
        client().create_collection(name, vectors_config=models.VectorParams(
            size=embedder.dimension, distance=models.Distance.COSINE))
        if get_settings().qdrant_url:
            client().create_payload_index(name, "user_id", field_schema=models.KeywordIndexParams(
                type=models.KeywordIndexType.KEYWORD, is_tenant=True))
            for field in ("document_id", "source_type", "category"):
                client().create_payload_index(name, field, field_schema=models.PayloadSchemaType.KEYWORD)
            client().create_payload_index(name, "created_ts", field_schema=models.PayloadSchemaType.FLOAT)
    return name


def _filter(user_id: str, equals: dict | None = None, since: float | None = None,
            until: float | None = None) -> models.Filter:
    must = [models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))]
    for key, value in (equals or {}).items():
        if value:
            values = value if isinstance(value, list) else [value]
            must.append(models.FieldCondition(key=key, match=models.MatchAny(any=values)))
    if since or until:
        must.append(models.FieldCondition(key="created_ts", range=models.Range(gte=since, lt=until)))
    return models.Filter(must=must)


@serialised
def upsert(kind: str, user_id: str, ids: list[str], vectors: np.ndarray, payloads: list[dict]) -> None:
    points = [models.PointStruct(id=i, vector=v.tolist(), payload=p | {"user_id": user_id})
              for i, v, p in zip(ids, vectors, payloads, strict=True)]
    for start in range(0, len(points), 128):
        client().upsert(collection(kind), points[start:start + 128], wait=True)


@serialised
def search(kind: str, user_id: str, vector: np.ndarray, limit: int, equals: dict | None = None,
           since: float | None = None, until: float | None = None) -> list[tuple[str, float]]:
    hits = client().query_points(collection(kind), query=vector.tolist(), limit=limit, with_payload=False,
                                 query_filter=_filter(user_id, equals, since, until)).points
    return [(str(h.id), h.score) for h in hits]


@serialised
def vectors(kind: str, user_id: str, equals: dict | None = None) -> tuple[list[str], np.ndarray, list[dict]]:
    ids, rows, payloads, offset = [], [], [], None
    while True:
        points, offset = client().scroll(collection(kind), scroll_filter=_filter(user_id, equals), limit=512,
                                         offset=offset, with_vectors=True)
        for p in points:
            ids.append(str(p.id))
            rows.append(p.vector)
            payloads.append(p.payload)
        if offset is None:
            return ids, np.array(rows, dtype=np.float32).reshape(len(ids), get_embedder().dimension), payloads


@serialised
def set_payload(user_id: str, document_id: str, values: dict) -> None:
    client().set_payload(collection("chunks"), payload=values,
                         points=_filter(user_id, {"document_id": document_id}), wait=True)


@serialised
def delete(kind: str, user_id: str, equals: dict | None = None, ids: list[str] | None = None) -> None:
    condition = _filter(user_id, equals)
    if ids is not None:
        condition.must.append(models.HasIdCondition(has_id=ids))
    client().delete(collection(kind), points_selector=models.FilterSelector(filter=condition), wait=True)
