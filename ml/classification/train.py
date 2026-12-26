"""Train the document classifier: python -m ml.classification.train

Compares TF-IDF + logistic regression with two heads on frozen embeddings (logistic regression and
a small PyTorch MLP). Model selection uses cross-validation on the snippets only; the 33 evaluation
documents are touched once, at the end. The chosen head is saved as plain arrays for the API.
"""
import csv

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline

from ml.common import ARTIFACTS, ROOT, dataset_version, jsonl, record

from app.embeddings.engine import get_embedder  # isort: skip

TRAIN, TEST = "datasets/classification/snippets.csv", "datasets/eval/corpus.jsonl"


def mlp_predict(x_train, y_train, x_test, classes: int, seed: int = 0) -> np.ndarray:
    import torch
    from torch import nn
    torch.manual_seed(seed)
    model = nn.Sequential(nn.Dropout(0.2), nn.Linear(x_train.shape[1], 64), nn.ReLU(), nn.Dropout(0.3), nn.Linear(64, classes))
    optimiser = torch.optim.AdamW(model.parameters(), lr=3e-3, weight_decay=0.05)
    x, y = torch.tensor(x_train), torch.tensor(y_train)
    model.train()
    for _ in range(150):
        optimiser.zero_grad()
        nn.functional.cross_entropy(model(x), y, label_smoothing=0.05).backward()
        optimiser.step()
    model.eval()
    with torch.no_grad():
        return model(torch.tensor(x_test)).argmax(1).numpy()


def main() -> None:
    with (ROOT / TRAIN).open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    labels = sorted({r["label"] for r in rows})
    texts, y = [r["text"] for r in rows], np.array([labels.index(r["label"]) for r in rows])
    embedder = get_embedder()
    x = embedder.documents(texts)
    folds = StratifiedKFold(5, shuffle=True, random_state=0)
    metrics: dict[str, dict] = {}

    tfidf = make_pipeline(TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, stop_words="english"),
                          LogisticRegression(alpha=0.1, max_iter=2000))
    head = LogisticRegression(alpha=0.1, max_iter=2000)
    out_of_fold = {"tfidf_logreg": cross_val_predict(tfidf, texts, y, cv=folds),
                   "embedding_logreg": cross_val_predict(head, x, y, cv=folds)}
    mlp = np.zeros_like(y)
    for train, test in folds.split(x, y):
        mlp[test] = mlp_predict(x[train], y[train], x[test], len(labels))
    out_of_fold["embedding_mlp"] = mlp

    corpus = jsonl(TEST)
    gold = np.array([labels.index(d["category"]) for d in corpus])
    full = [f"{d['title']}\n{d['text']}" for d in corpus]
    x_test = embedder.documents(full)
    head.fit(x, y)
    held_out = {"tfidf_logreg": tfidf.fit(texts, y).predict(full), "embedding_logreg": head.predict(x_test),
                "embedding_mlp": mlp_predict(x, y, x_test, len(labels))}
    for name in out_of_fold:
        metrics[name] = {"cv_accuracy": accuracy_score(y, out_of_fold[name]),
                         "cv_macro_f1": f1_score(y, out_of_fold[name], average="macro"),
                         "test_accuracy": accuracy_score(gold, held_out[name]),
                         "test_macro_f1": f1_score(gold, held_out[name], average="macro")}
        metrics[name] = {k: round(float(v), 3) for k, v in metrics[name].items()}
        print(name, metrics[name])
    # Logistic regression is what the API can load without pickle; the MLP must win clearly to replace it.
    ARTIFACTS.mkdir(exist_ok=True)
    path = ARTIFACTS / f"classifier__{embedder.version}.npz"
    np.savez(path, coef=head.coef_.astype(np.float32), intercept=head.intercept_.astype(np.float32), labels=np.array(labels))
    chosen = held_out["embedding_logreg"]
    record("classification", {"embedding": embedder.version, "train_rows": len(rows), "test_documents": len(corpus),
                              "dataset_version": dataset_version(TRAIN, TEST)}, metrics, {
        "labels": labels, "confusion_matrix": confusion_matrix(gold, chosen, labels=range(len(labels))).tolist(),
        "report": classification_report(gold, chosen, labels=range(len(labels)), target_names=labels, output_dict=True, zero_division=0),
        "errors": [{"title": d["title"], "expected": d["category"], "predicted": labels[p]}
                   for d, p, g in zip(corpus, chosen, gold, strict=True) if p != g]})
    print("saved", path.relative_to(ROOT))


if __name__ == "__main__":
    main()
