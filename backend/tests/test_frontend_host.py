import pytest
from fastapi.testclient import TestClient

from app.main import DIST, app


@pytest.mark.skipif(not DIST.exists(), reason="the frontend has not been built")
def test_frontend_is_served_safely():
    c = TestClient(app)
    home = c.get("/app/library")
    assert home.status_code == 200 and "root" in home.text and "script" not in home.headers["content-security-policy"].split("style-src")[1]
    assert c.get("/api/nothing-here").status_code == 404
    assert "SECRET" not in c.get("/..%2f..%2f.env.example").text
