"""Retrieval benchmark: python -m ml.evaluation.retrieval [model ...]

Two embedding models x semantic / keyword / hybrid / hybrid + cross-encoder, and a calibration of
the 'I don't know' threshold on questions the corpus cannot answer.
"""
import sys
import time

import numpy as np

from ml.common import dataset_version, jsonl, record
from ml.evaluation.harness import CORPUS, QUERIES, library, ranking_metrics

MODELS = ["BAAI/bge-small-en-v1.5", "sentence-transformers/all-MiniLM-L6-v2"]


def documents_of(hits, reverse) -> list[str]:
    return list(dict.fromkeys(reverse[h.document.id] for h in hits))


def bootstrap(values: list[float], rounds: int = 2000) -> list[float]:
    rng = np.random.default_rng(0)
    means = rng.choice(np.array(values), (rounds, len(values))).mean(1)
    return [round(float(x), 3) for x in np.percentile(means, [2.5, 97.5])]


def best_threshold(positive: np.ndarray, negative: np.ndarray) -> float:
    options = np.unique(np.concatenate([positive, negative])) - 1e-6
    return float(max(options, key=lambda t: (positive >= t).mean() + (negative < t).mean()))


def main() -> None:
    models = sys.argv[1:] or MODELS
    queries = jsonl(QUERIES)
    answerable = [q for q in queries if q["relevant"]]
    metrics, intervals, errors, threshold = {}, {}, [], {}
    for n, model in enumerate(models):
        with library(model) as (db, user, ids):
            from app.embeddings.engine import get_embedder
            from app.rag.retrieval import Filters, candidates, rerank
            reverse, embedder = {v: k for k, v in ids.items()}, get_embedder()
            name = embedder.version
            gold = [set(q["relevant"]) for q in answerable]
            for mode in ("semantic", "keyword", "hybrid", "hybrid+rerank"):
                if mode == "keyword" and n:
                    continue  # does not depend on the embedding model
                ranked, latency = [], []
                for q in answerable:
                    start = time.perf_counter()
                    vector = embedder.query(q["query"])
                    hits, _ = candidates(db, user, [q["query"]], [vector], Filters(), 30, mode.split("+")[0])
                    if "rerank" in mode:
                        hits = rerank(q["query"], hits)
                    latency.append((time.perf_counter() - start) * 1000)
                    ranked.append(documents_of(hits, reverse))
                key = mode if mode == "keyword" else f"{name} {mode}"
                metrics[key] = ranking_metrics(ranked, gold) | {
                    "latency_p50_ms": round(float(np.percentile(latency, 50)), 1),
                    "latency_p95_ms": round(float(np.percentile(latency, 95)), 1)}
                intervals[key] = {"mrr_95ci": bootstrap([next((1 / (i + 1) for i, d in enumerate(r) if d in g), 0.0)
                                                         for r, g in zip(ranked, gold, strict=True)])}
                print(f"{key:42}", metrics[key])
                if not n and mode == "hybrid+rerank":
                    errors = [{"query": q["query"], "expected": q["relevant"], "top": r[0]}
                              for q, r, g in zip(answerable, ranked, gold, strict=True) if r[0] not in g]
            if not n:
                scores = []
                for q in queries:
                    hits, _ = candidates(db, user, [q["query"]], [embedder.query(q["query"])], Filters(), 30)
                    scores.append(rerank(q["query"], hits)[0].rerank if hits else -12.0)
                scores, is_answerable = np.array(scores), np.array([bool(q["relevant"]) for q in queries])
                # Five folds: choose the threshold on four, score the fifth.
                order = np.random.default_rng(0).permutation(len(queries))
                correct = np.zeros(len(queries), bool)
                for fold in np.array_split(order, 5):
                    rest = np.setdiff1d(order, fold)
                    t = best_threshold(scores[rest][is_answerable[rest]], scores[rest][~is_answerable[rest]])
                    correct[fold] = (scores[fold] >= t) == is_answerable[fold]
                from app.core.config import get_settings
                used = get_settings().min_relevance
                threshold = {"best_on_all": round(best_threshold(scores[is_answerable], scores[~is_answerable]), 2),
                             "cv_accuracy": round(float(correct.mean()), 3), "in_use": used,
                             "answerable_kept": round(float((scores[is_answerable] >= used).mean()), 3),
                             "unanswerable_refused": round(float((scores[~is_answerable] < used).mean()), 3),
                             "wrongly_answered": [q["query"] for q, s, a in zip(queries, scores, is_answerable, strict=True)
                                                  if not a and s >= used],
                             "wrongly_refused": [q["query"] for q, s, a in zip(queries, scores, is_answerable, strict=True)
                                                 if a and s < used]}
                print("threshold", threshold)
    record("retrieval", {"documents": len(jsonl(CORPUS)), "queries": len(answerable), "unanswerable": len(queries) - len(answerable),
                         "candidates": 30, "dataset_version": dataset_version(CORPUS, QUERIES)}, metrics,
           {"confidence_intervals": intervals, "abstention": threshold, "top1_errors": errors})


if __name__ == "__main__":
    main()
