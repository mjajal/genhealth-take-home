import io
import os

# Tests never touch a developer database: startup init_db() runs against a throwaway in-memory engine.
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

import app.models  # registers tables
from app.db import get_session
from app.extractor import get_extractor
from app.main import app
from tests.factories import good


@pytest.fixture
def engine():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    return eng


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


class FakeExtractor:
    """Stands in for Claude. Set .result to an Extraction or an exception; .calls counts model calls."""

    def __init__(self):
        self.result = good()
        self.calls = 0

    def extract(self, pdf: bytes):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


@pytest.fixture
def fake():
    return FakeExtractor()


@pytest.fixture
def client(engine, fake):
    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_extractor] = lambda: fake
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def make_user(client, email="a@example.com", password="password123") -> dict:
    assert client.post("/auth/register", json={"email": email, "password": password}).status_code == 201
    r = client.post("/auth/token", data={"username": email, "password": password})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def alice(client):
    return make_user(client, "alice@example.com")


@pytest.fixture
def bob(client):
    return make_user(client, "bob@example.com")


def pdf_bytes(pages: int = 1, password: str | None = None) -> bytes:
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=612, height=792)
    if password:
        w.encrypt(password)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def upload(client, headers, data: bytes | None = None, content_type="application/pdf", name="order.pdf"):
    return client.post("/orders/upload", headers=headers,
                       files={"file": (name, data if data is not None else pdf_bytes(), content_type)})
