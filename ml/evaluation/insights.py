"""Evaluate the library-level modules: python -m ml.evaluation.insights

* duplicates      - light rewrites of ten documents must be found, distinct documents must not
* inconsistencies - the two pricing plans disagree on exactly three facts; nothing else does
* topics          - clusters against the known categories (V-measure), k-means vs HDBSCAN
* recommendations - leave-one-out: open one document of a category, are the suggestions from it?
"""
import re

import numpy as np
from sklearn.metrics import adjusted_rand_score, v_measure_score

from ml.common import dataset_version, jsonl, record
from ml.evaluation.harness import CORPUS, library

SWAPS = {"because": "since", "should": "must", "every": "each", "Use": "Choose", "before": "ahead of", "We": "Our team", "small": "little"}


def rewrite(text: str) -> str:
    """Drop the last sentence, swap common words and rotate two sentences."""
    parts = re.split(r"(?<=[.])\s", text)[:-1]
    parts[1], parts[2] = parts[2], parts[1]
    text = " ".join(parts)
    for a, b in SWAPS.items():
        text = re.sub(rf"\b{a}\b", b, text)
    return text


def main() -> None:
    corpus = jsonl(CORPUS)
    copies = [{**d, "id": f"{d['id']}-copy", "title": f"Copy of {d['title']}", "text": rewrite(d["text"])} for d in corpus[:10]]
    metrics, details = {}, {}
    with library(documents=corpus + copies) as (db, user, ids):
        from app.embeddings.engine import get_embedder
        from app.services import insights
        version = get_embedder().version
        reverse = {v: k for k, v in ids.items()}
        truth = {frozenset((c["id"], c["id"].removesuffix("-copy"))) for c in copies}
        documents, matrix = insights.library(db, user)
        names = [reverse[d.id] for d in documents]
        similarity = matrix @ matrix.T
        sweep = {}
        for t in (0.85, 0.88, 0.9, 0.92, 0.94, 0.95, 0.96, 0.98):
            found = {frozenset((names[i], names[j])) for i, j in zip(*np.where(np.triu(similarity, 1) >= t), strict=True)}
            hit = len(found & truth)
            sweep[t] = {"precision": round(hit / max(1, len(found)), 3), "recall": round(hit / len(truth), 3)}
        details["duplicate_sweep"] = sweep
        found = {frozenset((reverse[p["a"]["id"]], reverse[p["b"]["id"]])) for p in insights.duplicates(db, user)}
        metrics["duplicates"] = {"threshold": insights.DUPLICATE_THRESHOLD, "precision": round(len(found & truth) / max(1, len(found)), 3),
                                 "recall": round(len(found & truth) / len(truth), 3)}
        details["duplicate_false_positives"] = [sorted(p) for p in found - truth]
    with library() as (db, user, ids):
        from app.services import insights
        reverse, category = {v: k for k, v in ids.items()}, {d["id"]: d["category"] for d in corpus}
        conflicts = insights.inconsistencies(db, user)
        pair = {"pricing-v1", "pricing-v2"}
        right = [c for c in conflicts if {reverse[c["a"]["document_id"]], reverse[c["b"]["document_id"]]} == pair]
        metrics["inconsistencies"] = {"expected": 3, "found": len(conflicts), "precision": round(len(right) / max(1, len(conflicts)), 3),
                                      "recall": round(min(1, len(right) / 3), 3)}
        details["inconsistencies"] = [[c["a"]["text"], c["b"]["text"]] for c in conflicts]
        documents, matrix = insights.library(db, user)
        gold = [category[reverse[d.id]] for d in documents]
        from sklearn.cluster import HDBSCAN
        kmeans, density = insights.cluster(matrix), HDBSCAN(min_cluster_size=3, copy=True).fit_predict(matrix)
        metrics["topics"] = {"clusters": len(set(kmeans.tolist())), "v_measure": round(v_measure_score(gold, kmeans), 3),
                             "adjusted_rand": round(adjusted_rand_score(gold, kmeans), 3),
                             "hdbscan_noise_share": round(float((density == -1).mean()), 3),
                             "hdbscan_v_measure": round(v_measure_score(gold, density), 3)}
        details["topics"] = [{"label": t["label"], "documents": [d["title"] for d in t["documents"]]} for t in insights.topics(db, user)]
        hits = chance = n = 0
        for i in range(len(documents)):
            weights = np.zeros(len(documents))
            weights[i] = 1
            top = [j for j, _ in insights.rank_recommendations(matrix, weights, 3)]
            hits += sum(gold[j] == gold[i] for j in top) / 3
            chance += (gold.count(gold[i]) - 1) / (len(gold) - 1)
            n += 1
        metrics["recommendations"] = {"precision@3": round(hits / n, 3), "random_baseline": round(chance / n, 3)}
    for k, v in metrics.items():
        print(k, v)
    record("insights", {"embedding": version, "dataset_version": dataset_version(CORPUS)}, metrics, details)


if __name__ == "__main__":
    main()
