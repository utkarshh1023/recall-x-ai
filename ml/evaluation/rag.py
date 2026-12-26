"""End-to-end answer evaluation: python -m ml.evaluation.rag [--limit N]

Runs the real assistant with whatever LLM_PROVIDER is configured. Without an LLM it measures the
extractive mode; set LLM_* and run it again to measure generation. Metrics:

* answer_correct      - the reference fact appears in the answer (string match, so a lower bound)
* citation_correct    - cited documents that are relevant / all cited documents
* citation_recall     - questions where a relevant document is cited
* faithfulness        - claims backed by their cited source, judged by the same check the app runs
* answer_relevance    - cosine similarity of question and answer embeddings (a proxy, not a judge)
* refused_correctly   - unanswerable questions that get 'not enough information'
"""
import argparse

import numpy as np

from ml.common import dataset_version, jsonl, record
from ml.evaluation.harness import CORPUS, QUERIES, library


def citation_checker(corpus: list[dict]) -> dict:
    """How reliable is the claim-vs-source check itself? True sentences against their own document
    must pass; the same sentences against the most similar other document must fail."""
    from app.embeddings.engine import get_embedder
    from app.nlp.text import sentences
    from app.rag.generation import supports
    embedder = get_embedder()
    vectors = embedder.documents([d["text"] for d in corpus])
    similarity = vectors @ vectors.T - 2 * np.eye(len(corpus))
    good = bad = n = 0
    for i, d in enumerate(corpus):
        other = corpus[int(similarity[i].argmax())]
        for s in sentences(d["text"])[1:6]:
            if s in other["text"]:
                continue
            paraphrase = " ".join(s.rstrip(".").split()[1:]) + " indeed."  # not a verbatim substring
            n += 1
            good += supports(paraphrase, d["text"])
            bad += not supports(paraphrase, other["text"])
    return {"supported_accepted": round(good / n, 3), "unsupported_rejected": round(bad / n, 3), "pairs": n * 2}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    queries, rows = jsonl(QUERIES)[: args.limit], []
    with library() as (db, user, ids):
        from app.embeddings.engine import get_embedder
        from app.llm.providers import get_llm
        from app.rag.assistant import TurnResult, answer
        reverse, llm = {v: k for k, v in ids.items()}, get_llm()
        for q in queries:
            turn = TurnResult()
            for _ in answer(db, user, q["query"], [], llm, result=turn):
                pass
            cited = {reverse[s.document_id] for s in turn.sources if s.number in turn.validation["cited"] and s.document_id}
            rows.append({"q": q, "turn": turn, "cited": cited})
        checker = citation_checker(jsonl(CORPUS))
        yes = [r for r in rows if r["q"]["relevant"]]
        no = [r for r in rows if not r["q"]["relevant"]]
        answered = [r for r in yes if r["turn"].answered]
        claims = sum(r["turn"].validation["claims"] for r in answered)
        unsupported = sum(len(r["turn"].validation["unsupported"]) + r["turn"].validation["uncited"] for r in answered)
        embedder = get_embedder()
        relevance = [float(embedder.documents([r["q"]["query"]])[0] @ embedder.documents([r["turn"].answer])[0]) for r in answered]

        def rate(items, test):
            return round(sum(map(test, items)) / max(1, len(items)), 3)

        metrics = {
            "answered_when_possible": rate(yes, lambda r: r["turn"].answered),
            "answer_correct": rate(yes, lambda r: r["q"]["answer_contains"].lower() in r["turn"].answer.lower()),
            "citation_correct": round(sum(len(r["cited"] & set(r["q"]["relevant"])) for r in answered)
                                      / max(1, sum(len(r["cited"]) for r in answered)), 3),
            "citation_recall": rate(yes, lambda r: bool(r["cited"] & set(r["q"]["relevant"]))),
            "faithfulness": round(1 - unsupported / max(1, claims), 3),
            "answer_relevance": round(float(np.mean(relevance)), 3) if relevance else None,
            "refused_correctly": rate(no, lambda r: not r["turn"].answered),
            "latency_p50_ms": round(float(np.percentile([r["turn"].total_ms for r in rows], 50))),
            "latency_p95_ms": round(float(np.percentile([r["turn"].total_ms for r in rows], 95))),
            "cost_per_query_usd": round(sum(r["turn"].usage.cost_usd for r in rows) / len(rows), 6)}
        mode = llm.model if llm else "extractive (no LLM)"
        for k, v in metrics.items():
            print(f"{k:24}{v}")
        print("citation checker", checker)
        record("rag", {"mode": mode, "embedding": embedder.version, "queries": len(rows),
                       "dataset_version": dataset_version(CORPUS, QUERIES)}, metrics, {
            "citation_checker": checker,
            "failures": [{"query": r["q"]["query"], "expected": r["q"]["answer_contains"], "answer": r["turn"].answer[:400]}
                         for r in yes if r["q"]["answer_contains"].lower() not in r["turn"].answer.lower()]})


if __name__ == "__main__":
    main()
