"""Shared by every experiment: paths, dataset loading, dataset version and tracking."""
import hashlib
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
RESULTS = ROOT / "experiments" / "results"
ARTIFACTS = ROOT / "ml" / "artifacts"


def jsonl(path: str) -> list[dict]:
    return [json.loads(line) for line in (ROOT / path).read_text(encoding="utf-8").splitlines() if line]


def dataset_version(*paths: str) -> str:
    """Content hash (line endings ignored): the same data always has the same version."""
    digest = hashlib.sha256()
    for p in sorted(paths):
        digest.update((ROOT / p).read_text(encoding="utf-8").encode())
    return digest.hexdigest()[:12]


def environment() -> dict:
    import torch
    return {"python": platform.python_version(), "torch": torch.__version__, "cpu_threads": torch.get_num_threads(),
            "gpu": torch.cuda.get_device_name() if torch.cuda.is_available() else None}


def record(name: str, params: dict, metrics: dict, details: dict | None = None) -> None:
    """Write results as JSON (reviewed in Git) and, when installed, as an MLflow run."""
    RESULTS.mkdir(parents=True, exist_ok=True)
    result = {"name": name, "at": datetime.now(UTC).isoformat(timespec="seconds"), "params": params, "metrics": metrics,
              "environment": environment(), **(details or {})}
    (RESULTS / f"{name}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.environ.setdefault("MLFLOW_ALLOW_FILE_STORE", "true")
    os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
    os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
    try:
        import mlflow
    except ImportError:
        return
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", (ROOT / "experiments" / "mlruns").as_uri()))
    mlflow.set_experiment(f"recallx-{name}")
    with mlflow.start_run():
        mlflow.log_params({k: str(v)[:250] for k, v in params.items()})
        for key, value in metrics.items():
            for sub, v in (value.items() if isinstance(value, dict) else [("", value)]):
                if isinstance(v, int | float):
                    label = "".join(c if c.isalnum() or c in "_-./ " else "_" for c in f"{key}/{sub}".strip("/"))
                    mlflow.log_metric(label, v)
        mlflow.log_artifact(str(RESULTS / f"{name}.json"))
