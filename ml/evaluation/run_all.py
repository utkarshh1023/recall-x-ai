"""Everything, reproducibly: python -m ml.evaluation.run_all

Trains the classifier and the answerability gate, then runs each benchmark. The Analytics page and
docs/evaluation-report.md read what this writes to experiments/results.
"""
import json
import subprocess
import sys

from ml.common import RESULTS, ROOT
from ml.evaluation import report

STEPS = ["ml.classification.train", "ml.reranking.train", "ml.evaluation.retrieval", "ml.evaluation.rag", "ml.evaluation.insights"]


def main() -> None:
    for step in STEPS:
        print(f"\n== {step}", flush=True)
        extra = sys.argv[1:] if step == "ml.evaluation.retrieval" else []
        subprocess.run([sys.executable, "-m", step, *extra], cwd=ROOT, check=True)  # noqa: S603
    parts = {n: json.loads((RESULTS / f"{n}.json").read_text(encoding="utf-8")) for n in ("retrieval", "rag", "classification", "ranking", "insights")}
    latest = {"at": parts["retrieval"]["at"]} | {n: {k: p[k] for k in ("params", "metrics", "environment")} for n, p in parts.items()}
    (RESULTS / "latest.json").write_text(json.dumps(latest, indent=2) + "\n", encoding="utf-8")
    report.main()


if __name__ == "__main__":
    main()
