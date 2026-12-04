"""FT3: the frontend mount must never change the API. With a built app present, / serves HTML and every API
route behaves as before; without it (tests, native run) / is a 404 and nothing else changes."""

from fastapi.testclient import TestClient

from app.main import app, mount_frontend


def test_without_frontend_root_is_404_and_api_unchanged(client):
    assert client.get("/").status_code == 404
    assert client.get("/health").json()["ok"] is True


def test_with_frontend_api_routes_still_win(tmp_path, engine):
    (tmp_path / "index.html").write_text("<!doctype html><title>Order Intake</title>", encoding="utf-8")
    before = list(app.router.routes)
    try:
        assert mount_frontend(app, tmp_path)
        from sqlmodel import Session

        from app.db import get_session

        def _session():
            with Session(engine) as s:
                yield s

        app.dependency_overrides[get_session] = _session
        with TestClient(app) as c:
            r = c.get("/")
            assert r.status_code == 200 and "Order Intake" in r.text
            assert c.get("/health").json()["ok"] is True
            assert c.get("/docs").status_code == 200
            assert c.get("/openapi.json").json()["info"]["title"]
            assert c.get("/orders").status_code == 401  # auth still enforced, not swallowed by the static mount
            assert c.post("/auth/token", data={"username": "x@example.com", "password": "nope-nope"}).status_code == 401
    finally:
        app.router.routes[:] = before
        app.dependency_overrides.clear()


def test_missing_folder_mounts_nothing(tmp_path):
    before = len(app.router.routes)
    assert mount_frontend(app, tmp_path / "nope") is False
    assert len(app.router.routes) == before
