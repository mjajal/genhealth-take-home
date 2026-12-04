"""Both daily caps hold under concurrent uploads (Postgres advisory lock).

Needs a disposable Postgres: TEST_DATABASE_URL=postgresql+psycopg://... (its tables are dropped and recreated).
Skipped without it. CI runs it against a Postgres service container.
"""

import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine, select

from app import config, orders
from app.db import get_session
from app.extractor import get_extractor
from app.main import app
from app.models import UploadAttempt
from tests.conftest import make_user, pdf_bytes
from tests.factories import good

PG = os.getenv("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not PG, reason="needs TEST_DATABASE_URL pointing at a disposable Postgres")


class CountingFake:
    def __init__(self):
        self.calls, self._lock = 0, threading.Lock()

    def extract(self, pdf):
        with self._lock:
            self.calls += 1
        return good()


@pytest.fixture
def pg(monkeypatch):
    engine = create_engine(PG, pool_size=40, max_overflow=10)
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    fake = CountingFake()

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_extractor] = lambda: fake
    # Widen the race: pause between counting and inserting. Without the lock, every concurrent request would
    # see the same count and all of them would get through.
    real_count = orders._count_today

    def slow_count(*args, **kwargs):
        n = real_count(*args, **kwargs)
        time.sleep(0.05)
        return n

    monkeypatch.setattr(orders, "_count_today", slow_count)
    with TestClient(app) as client:
        yield client, engine, fake
    app.dependency_overrides.clear()
    SQLModel.metadata.drop_all(engine)
    engine.dispose()


def burst(client, headers_list):
    """Fire one upload per headers entry, all at once."""
    data = pdf_bytes()
    start = threading.Barrier(len(headers_list))

    def one(h):
        start.wait()
        r = client.post("/orders/upload", headers=h, files={"file": ("o.pdf", data, "application/pdf")})
        return r.status_code, (r.json().get("detail") or {}) if r.status_code != 201 else {}

    with ThreadPoolExecutor(len(headers_list)) as pool:
        return list(pool.map(one, headers_list))


def reservations(engine):
    with Session(engine) as s:
        return len(s.exec(select(UploadAttempt)).all())


def test_user_cap_holds_under_concurrency(pg, monkeypatch):
    client, engine, fake = pg
    monkeypatch.setattr(config, "USER_DAILY_UPLOADS", 3)
    monkeypatch.setattr(config, "GLOBAL_DAILY_UPLOADS", 100)
    alice = make_user(client, "alice@example.com")
    results = burst(client, [alice] * 12)
    assert sorted(code for code, _ in results).count(201) == 3
    assert [d["code"] for code, d in results if code == 429] == ["user_quota"] * 9
    assert fake.calls == 3 and reservations(engine) == 3


def test_global_cap_holds_under_concurrency(pg, monkeypatch):
    client, engine, fake = pg
    monkeypatch.setattr(config, "USER_DAILY_UPLOADS", 20)
    monkeypatch.setattr(config, "GLOBAL_DAILY_UPLOADS", 4)
    users = [make_user(client, f"user{i}@example.com") for i in range(4)]
    results = burst(client, users * 3)
    assert [code for code, _ in results].count(201) == 4
    assert {d["code"] for code, d in results if code == 429} == {"global_quota"}
    assert fake.calls == 4 and reservations(engine) == 4
