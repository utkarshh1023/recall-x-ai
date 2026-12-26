"""One user must never reach another user's data, through any endpoint or any index."""
import pytest
from sqlalchemy import select

from app.embeddings import store
from app.embeddings.engine import get_embedder
from app.models import DocumentChunk, Entity, Memory
from tests.conftest import SPRING

SECRET = "The Zephyr launch code name is Bluebird and Priya Sharma leads Project Zephyr with FastAPI."


@pytest.fixture
def victim(user):
    user.document_id = user.note("Zephyr secrets", SECRET)
    user.memory_id = user.post("/api/memories", json={"kind": "semantic", "content": "Zephyr is called Bluebird"}).json()["id"]
    events = user.ask("What is the Zephyr launch code name?")
    user.conversation_id, user.message_id = events[0]["conversation_id"], events[-1]["message"]["id"]
    return user


def test_every_id_route_hides_foreign_rows(victim, other, db):
    d, m, c = victim.document_id, victim.memory_id, victim.conversation_id
    chunk = db.scalar(select(DocumentChunk.id).where(DocumentChunk.document_id == d))
    entity = db.scalar(select(Entity.id).where(Entity.user_id == victim.id))
    mine = other.post("/api/memories", json={"kind": "semantic", "content": "my own"}).json()["id"]
    calls = [
        ("GET", f"/api/documents/{d}", None), ("GET", f"/api/documents/{d}/file", None), ("GET", f"/api/documents/{d}/related", None),
        ("PATCH", f"/api/documents/{d}", {"title": "x"}), ("POST", f"/api/documents/{d}/reprocess", None), ("DELETE", f"/api/documents/{d}", None),
        ("PATCH", f"/api/memories/{m}", {"content": "x"}), ("POST", f"/api/memories/{m}/approve", None),
        ("POST", f"/api/memories/{m}/supersede", {"content": "x"}), ("DELETE", f"/api/memories/{m}", None),
        ("POST", "/api/memories/merge", {"keep_id": mine, "other_ids": [m]}),
        ("POST", "/api/memories", {"kind": "semantic", "content": "x", "chunk_id": chunk}),
        ("GET", f"/api/chat/suggestions?document_id={d}", None), ("GET", f"/api/conversations/{c}", None), ("PATCH", f"/api/conversations/{c}", {"title": "x"}), ("DELETE", f"/api/conversations/{c}", None),
        ("POST", "/api/chat", {"message": "continue", "conversation_id": c}), ("POST", "/api/chat", {"message": "hi", "document_ids": [d]}),
        ("POST", f"/api/messages/{victim.message_id}/feedback", {"rating": 1}),
        ("GET", f"/api/graph?focus={entity}", None), ("GET", f"/api/graph/entities/{entity}", None),
        ("POST", "/api/agents/summarise", {"document_id": d}), ("POST", "/api/agents/memory", {"document_id": d}),
        ("POST", "/api/agents/knowledge", {"document_ids": [d]})]
    for method, url, body in calls:
        r = other.request(method, url, json=body)
        assert r.status_code == 404, (method, url, r.status_code, r.text)
    assert db.get(Memory, m).content == "Zephyr is called Bluebird"


def test_search_chat_and_lists_never_leak(victim, other):
    other.note("My own note", SPRING)
    for mode in ("hybrid", "semantic", "keyword"):
        body = other.post("/api/search", json={"query": "launch code name and who leads", "mode": mode}).json()
        assert all(r["document_id"] != victim.document_id for r in body["results"])
    assert "Bluebird" not in str(other.ask("What is the launch code name of the project?"))
    for url in ("/api/documents", "/api/memories", "/api/conversations", "/api/graph", "/api/graph/entities?q=zephyr", "/api/dashboard", "/api/chat/suggestions",
                "/api/analytics", "/api/insights/topics", "/api/insights/duplicates", "/api/insights/inconsistencies", "/api/account/export",
                "/api/agents/runs", "/api/search/history"):
        text = other.get(url).text
        assert "Zephyr" not in text and "Bluebird" not in text, url


def test_vector_index_is_scoped(victim, other):
    vector = get_embedder().query(SECRET)
    assert store.search("chunks", victim.id, vector, 5)
    assert store.search("chunks", other.id, vector, 5) == []
    assert store.search("chunks", other.id, vector, 5, {"document_id": victim.document_id}) == []


def test_database_has_the_last_word(victim, other, db, monkeypatch):
    """Even if the vector index returned a foreign id, the row check drops it."""
    from app.rag import retrieval
    chunk = db.scalar(select(DocumentChunk.id).where(DocumentChunk.document_id == victim.document_id))
    monkeypatch.setattr(retrieval.store, "search", lambda *a, **k: [(chunk, 0.99)])
    assert other.post("/api/search", json={"query": "anything", "mode": "semantic"}).json()["results"] == []


def test_all_routes_require_a_login():
    from fastapi.testclient import TestClient

    from app.main import app
    public = {"/api/auth/register", "/api/auth/login", "/api/auth/refresh", "/api/auth/logout", "/api/auth/password/forgot",
              "/api/auth/password/reset", "/api/health"}
    c, checked = TestClient(app), 0
    for path, methods in app.openapi()["paths"].items():
        if path in public:
            continue
        for method in methods:
            r = c.request(method.upper(), path.replace("{", "").replace("}", ""))
            assert r.status_code == 401, (method, path, r.status_code)
            checked += 1
    assert checked > 35
