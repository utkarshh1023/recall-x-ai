"""Real models. RUN_MODEL_TESTS=1 pytest -m models"""
import os
from pathlib import Path

import numpy as np
import pytest

pytestmark = pytest.mark.models


def test_embeddings_capture_meaning():
    from app.embeddings.engine import get_embedder
    e = get_embedder()
    q = e.query("How do I ship my Java web service?")
    good, bad = e.documents(["Deploying a Spring Boot application to production", "A recipe for banana bread"])
    assert q @ good > q @ bad and np.isclose(np.linalg.norm(q), 1, atol=1e-3)


def test_reranker_orders_passages():
    from app.embeddings.engine import get_reranker
    good, bad = get_reranker().score("How long do I soak the rice?", ["Soak three cups of rice for six hours.", "The rail pass is cheap."])
    assert good > 0 > bad


def test_classifier_artifact_is_used():
    from app.embeddings.engine import get_embedder
    from app.services.classifier import _model, predict
    assert _model()[3].startswith("classifier__")
    assert predict(get_embedder().documents(["Rotate the leaked API key and check the logs for an intrusion."])[0])[0] == "Cybersecurity"


@pytest.mark.skipif(not os.environ.get("TEST_SPEECH_WAV"), reason="set TEST_SPEECH_WAV to a spoken English recording")
def test_speech_to_text():
    from app.ingestion.parsers import parse
    parsed = parse("audio", Path(os.environ["TEST_SPEECH_WAV"]).read_bytes())
    assert len(parsed.text.split()) > 5 and parsed.blocks[0].start_seconds is not None
