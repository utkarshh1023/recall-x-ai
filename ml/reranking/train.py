"""Learning-to-rank and answerability: python -m ml.reranking.train

1. Ranker: pairwise logistic regression (RankNet with a linear scorer) over dense, keyword, fusion and
   cross-encoder scores. Question: does mixing signals beat the cross-encoder alone?
2. Gate: logistic regression that decides whether the best evidence is good enough to answer at all.

Everything is reported on held-out questions (grouped 5-fold cross-validation). The weights are only
written when cross-validated results beat the baseline.
"""
import json

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold, KFold

from ml.common import ARTIFACTS, dataset_version, jsonl, record
from ml.evaluation.harness import CORPUS, QUERIES, library, ranking_metrics

FEATURES = ["dense", "keyword", "fused", "rerank"]
GATE_FEATURES = ["top_rerank", "top_dense", "dense_margin", "pool"]
SIZES = (1, 2, 4, 10, None)  # documents in the simulated library; None is all of them


def collect():
    from app.embeddings.engine import get_embedder
    from app.rag.retrieval import Filters, candidates, rank_features, rerank
    queries, rows = jsonl(QUERIES), []
    with library() as (db, user, ids):
        reverse, embedder = {v: k for k, v in ids.items()}, get_embedder()
        for q in queries:
            hits, _ = candidates(db, user, [q["query"]], [embedder.query(q["query"])], Filters(), 30)
            hits = rerank(q["query"], hits)
            rows.append({"q": q, "docs": [reverse[h.document.id] for h in hits], "x": rank_features(hits), "hits": hits})
        return rows, embedder.version


def fit_ranker(rows) -> np.ndarray:
    pairs, labels = [], []
    for r in rows:
        good = [i for i, d in enumerate(r["docs"]) if d in r["q"]["relevant"]]
        for i in good:
            for j in range(len(r["docs"])):
                if j not in good:
                    pairs += [r["x"][i] - r["x"][j], r["x"][j] - r["x"][i]]
                    labels += [1, 0]
    return LogisticRegression(fit_intercept=False, max_iter=2000).fit(np.array(pairs), labels).coef_[0]


def simulate(rows):
    """The gate must work for a library with one file as well as for a big one, so every question is asked
    against random sub-libraries. A sub-library without the right document is a realistic 'no answer'."""
    from app.rag.retrieval import gate_features
    rng = np.random.default_rng(0)
    names = sorted({d for r in rows for d in r["docs"]})
    x, y, group, size = [], [], [], []
    for g, r in enumerate(rows):
        relevant = r["q"]["relevant"]
        for s in SIZES:
            for with_answer in ([True, False] if relevant and s else [bool(relevant)]):
                others = [n for n in names if n not in relevant]
                kept = set(names) if s is None else set(rng.choice(others, s - with_answer, replace=False)) | set(relevant[:1] if with_answer else [])
                hits = [h for h, d in zip(r["hits"], r["docs"], strict=True) if d in kept]
                if hits:
                    x.append(gate_features(hits))
                    y.append(with_answer)
                    group.append(g)
                    size.append(s or 0)
    return np.array(x), np.array(y), np.array(group), np.array(size)


def order(row, weights) -> list[str]:
    return list(dict.fromkeys(row["docs"][i] for i in np.argsort(-(row["x"] @ weights))))


def main() -> None:
    rows, version = collect()
    answerable = [r for r in rows if r["q"]["relevant"]]
    gold = [set(r["q"]["relevant"]) for r in answerable]
    learned = [None] * len(answerable)
    for train, test in KFold(5, shuffle=True, random_state=0).split(answerable):
        w = fit_ranker([answerable[i] for i in train])
        for i in test:
            learned[i] = order(answerable[i], w)
    only = np.eye(len(FEATURES))
    metrics = {"cross_encoder": ranking_metrics([order(r, only[3]) for r in answerable], gold),
               "hybrid_fusion": ranking_metrics([order(r, only[2]) for r in answerable], gold),
               "learned_cv": ranking_metrics(learned, gold)}

    x, y, group, size = simulate(rows)
    probability = np.zeros(len(y))
    for train, test in GroupKFold(5, shuffle=True, random_state=0).split(x, y, group):
        model = LogisticRegression(class_weight="balanced", max_iter=2000).fit(x[train], y[train])
        probability[test] = model.predict_proba(x[test])[:, 1]
    from app.rag.retrieval import SURE, UNSURE
    for name, chosen in (("gate_cv", size == 0), ("gate_cv_1_document", size == 1), ("gate_cv_4_documents", size == 4)):
        p, t = probability[chosen], y[chosen]
        metrics[name] = {"answered": round(float((p[t] >= SURE).mean()), 3),
                         "answered_with_warning": round(float(((p[t] < SURE) & (p[t] >= UNSURE)).mean()), 3),
                         "wrongly_refused": round(float((p[t] < UNSURE).mean()), 3),
                         "unanswerable_refused": round(float((p[~t] < UNSURE).mean()), 3),
                         "unanswerable_answered_without_warning": round(float((p[~t] >= SURE).mean()), 3)}
    for k, v in metrics.items():
        print(f"{k:16}", v)
    final = LogisticRegression(class_weight="balanced", max_iter=2000).fit(x, y)
    better = metrics["learned_cv"]["mrr"] > metrics["cross_encoder"]["mrr"]
    weights = fit_ranker(answerable) if better else only[3]
    ARTIFACTS.mkdir(exist_ok=True)
    (ARTIFACTS / f"ranker__{version}.json").write_text(json.dumps({
        "features": FEATURES, "weights": [round(float(w), 4) for w in weights], "learned": better,
        "gate_features": GATE_FEATURES, "gate_weights": [round(float(w), 4) for w in final.coef_[0]],
        "gate_bias": round(float(final.intercept_[0]), 4)}, indent=2) + "\n")
    whole = size == 0
    record("ranking", {"embedding": version, "queries": len(rows), "dataset_version": dataset_version(CORPUS, QUERIES)}, metrics, {
        "ranker_weights": dict(zip(FEATURES, map(float, weights), strict=True)),
        "missed": [r["q"]["query"] for r, p, a in zip(rows, probability[whole], y[whole], strict=True) if a and p < UNSURE],
        "wrongly_answered": [r["q"]["query"] for r, p, a in zip(rows, probability[whole], y[whole], strict=True) if not a and p >= UNSURE]})


if __name__ == "__main__":
    main()
