from app.config import database_url


def test_health_checks_database(client):  # A34
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"ok": True, "database": "up", "version": "dev"}


def test_docs_served(client):  # A34
    assert client.get("/docs").status_code == 200


def test_postgres_url_rewritten(monkeypatch):  # U21
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@h/db")
    assert database_url() == "postgresql+psycopg://u:p@h/db"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/db")
    assert database_url() == "postgresql+psycopg://u:p@h/db"
