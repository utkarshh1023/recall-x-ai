"""Runs the evaluation corpus through the REAL import pipeline into a throw-away library."""
import contextlib
import os
import shutil
import tempfile
from pathlib import Path

from ml.common import jsonl

CORPUS, QUERIES = "datasets/eval/corpus.jsonl", "datasets/eval/queries.jsonl"


def clear_caches() -> None:
    from app.core import config, db, ratelimit
    from app.embeddings import engine, store
    from app.rag import retrieval
    from app.services import classifier
    if store.client.cache_info().currsize:
        store.client().close()
    if db.get_engine.cache_info().currsize:
        db.get_engine().dispose()
    for cached in (config.get_settings, db.get_engine, db.session_factory, ratelimit.counter, engine.get_embedder,
                   engine.get_reranker, store.client, store.collection, classifier._model, retrieval.ranking_model):
        cached.cache_clear()


@contextlib.contextmanager
def library(embedding_model: str | None = None, documents: list[dict] | None = None):
    """Yields (session, user_id, {eval id: document id})."""
    folder = Path(tempfile.mkdtemp(prefix="recallx-eval-"))
    overrides = {"DATA_DIR": str(folder), "DATABASE_URL": f"sqlite:///{(folder / 'eval.db').as_posix()}", "QDRANT_URL": "",
                 "ENVIRONMENT": "test"}
    if embedding_model:
        overrides["EMBEDDING_MODEL"] = embedding_model
    before = {k: os.environ.get(k) for k in overrides}
    os.environ.update(overrides)
    try:
        clear_caches()
        from app.cli import migrate
        from app.core.db import session_factory
        from app.models import User
        from app.services.documents import import_bytes, run_one
        migrate()
        with session_factory()() as db:
            user = User(email="eval@example.com", name="Evaluation", password_hash="-")  # noqa: S106 - unusable on purpose
            db.add(user)
            db.commit()
            ids = {}
            for d in documents or jsonl(CORPUS):
                document, _ = import_bytes(db, user.id, name=f"{d['id']}.md", data=d["text"].encode(), extension=".md",
                                           kind="note", title=d["title"])
                ids[d["id"]] = document.id
            while run_one():
                pass
            db.expire_all()
            yield db, user.id, ids
    finally:
        clear_caches()
        for k, v in before.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        clear_caches()
        shutil.rmtree(folder, ignore_errors=True)


def ranking_metrics(ranked: list[list[str]], relevant: list[set[str]], ks=(1, 3, 5)) -> dict[str, float]:
    """Document-level Recall@K, Precision@K and MRR."""
    n = len(ranked)
    out = {}
    for k in ks:
        found = [len(set(r[:k]) & g) for r, g in zip(ranked, relevant, strict=True)]
        out[f"recall@{k}"] = sum(f / len(g) for f, g in zip(found, relevant, strict=True)) / n
        out[f"precision@{k}"] = sum(f / k for f in found) / n
    out["mrr"] = sum(next((1 / (i + 1) for i, d in enumerate(r) if d in g), 0.0)
                     for r, g in zip(ranked, relevant, strict=True)) / n
    return {k: round(v, 3) for k, v in out.items()}
