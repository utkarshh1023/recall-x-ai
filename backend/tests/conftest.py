"""Fast tests: lite mode in a temporary folder with small stand-ins for the neural models.

Set TEST_DATABASE_URL and TEST_QDRANT_URL to run the same suite against PostgreSQL and Qdrant.
Tests marked `models` load the real models and are skipped unless RUN_MODEL_TESTS=1.
"""
import os
import tempfile
from pathlib import Path

import pytest

TMP = Path(tempfile.mkdtemp(prefix="recallx-test-"))
REAL = os.environ.get("RUN_MODEL_TESTS") == "1"
os.environ.update({
    "ENVIRONMENT": "test", "DATA_DIR": str(TMP), "INLINE_WORKER": "false", "SECRET_KEY": "test-secret-key-that-is-long-enough-123",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(TMP / 'test.db').as_posix()}",
    "QDRANT_URL": os.environ.get("TEST_QDRANT_URL", ""), "REDIS_URL": "", "LLM_PROVIDER": "extractive", "LLM_MODEL": "",
    "LLM_BASE_URL": "", "AUTH_RATE_LIMIT_PER_MINUTE": "100000", "RATE_LIMIT_PER_MINUTE": "100000"})
if not REAL:
    os.environ.update({"EMBEDDING_MODEL": "hashing", "RERANKER_MODEL": "overlap"})

from fastapi.testclient import TestClient  # noqa: E402

from app.cli import migrate  # noqa: E402
from app.core.db import session_factory  # noqa: E402
from app.main import app  # noqa: E402
from app.models import new_id  # noqa: E402
from app.services.documents import run_one  # noqa: E402


def pytest_collection_modifyitems(items):
    for item in items:
        if "models" in item.keywords and not REAL:
            item.add_marker(pytest.mark.skip(reason="set RUN_MODEL_TESTS=1 to load the real models"))


def pytest_configure(config):
    config.addinivalue_line("markers", "models: needs the real neural models")


@pytest.fixture(scope="session", autouse=True)
def database():
    migrate()


@pytest.fixture
def db():
    with session_factory()() as session:
        yield session


class Account:
    """A signed-in user with a small helper API."""

    def __init__(self):
        self.client = TestClient(app)
        self.email, self.password = f"{new_id()[:12]}@example.com", "correct horse battery"
        r = self.client.post("/api/auth/register", json={"email": self.email, "name": "Test User", "password": self.password})
        assert r.status_code == 201, r.text
        self.id = r.json()["user"]["id"]
        self.client.headers["Authorization"] = f"Bearer {r.json()['access_token']}"

    def __getattr__(self, name):
        return getattr(self.client, name)

    def note(self, title: str, content: str) -> str:
        r = self.client.post("/api/documents/note", json={"title": title, "content": content})
        assert r.status_code == 202, r.text
        self.work()
        return r.json()["id"]

    def upload(self, name: str, data: bytes) -> dict:
        r = self.client.post("/api/documents/upload", files=[("files", (name, data))])
        assert r.status_code == 202, r.text
        self.work()
        return r.json()[0]

    def work(self):
        while run_one():
            pass

    def ask(self, message: str, **extra) -> list[dict]:
        import json
        r = self.client.post("/api/chat", json={"message": message, **extra})
        assert r.status_code == 200, r.text
        return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def user():
    return Account()


@pytest.fixture
def other():
    return Account()


SPRING = ("The order service uses a layered Spring Boot architecture. Controllers expose REST APIs and repositories talk to "
          "PostgreSQL. Order events are published to Kafka so that billing stays decoupled.")
DOSA = "Soak three cups of rice for six hours. Grind the batter and ferment it overnight in a warm place."
