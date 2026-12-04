"""A1–A39 in docs/04-test-cases.md. The extractor is always the fake: no test calls Claude."""

import logging
from datetime import timedelta

import jwt
import pytest
from sqlmodel import select

from app import config
from app.extractor import ExtractionFailed, get_extractor
from app.main import app
from app.models import Order, User, utcnow
from tests.conftest import make_user, pdf_bytes, upload
from tests.factories import good, reading, sample

VALID = {"patient_first_name": "Jane", "patient_last_name": "Doe", "patient_dob": "1980-03-15",
         "provider_name": "Alan Grant MD", "provider_npi": "1234567893"}


def codes(order, field=None):
    return {i["code"] for i in order["issues"] if field is None or i["field"] == field}


def order_count(session):
    return len(session.exec(select(Order)).all())


# ---- auth ---------------------------------------------------------------------------------------------------

def test_register_returns_no_secret(client):  # A1
    r = client.post("/auth/register", json={"email": "New@Example.com", "password": "password123"})
    assert r.status_code == 201
    assert set(r.json()) == {"id", "email"}
    assert r.json()["email"] == "new@example.com"


def test_register_duplicate_case_insensitive(client, alice):  # A2
    r = client.post("/auth/register", json={"email": "ALICE@example.com", "password": "password123"})
    assert r.status_code == 409


@pytest.mark.parametrize("body", [{"email": "x@example.com", "password": "short77"},
                                  {"email": "not-an-email", "password": "password123"}])
def test_register_invalid(client, body):  # A3
    assert client.post("/auth/register", json=body).status_code == 422


def test_login(client, alice):  # A4
    r = client.post("/auth/token", data={"username": "alice@example.com", "password": "password123"})
    assert r.status_code == 200 and r.json()["token_type"] == "bearer"


def test_login_failures_look_the_same(client, alice):  # A5
    wrong = client.post("/auth/token", data={"username": "alice@example.com", "password": "nope-nope"})
    unknown = client.post("/auth/token", data={"username": "ghost@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


EXPIRED = jwt.encode({"sub": "00000000-0000-0000-0000-000000000000", "exp": utcnow() - timedelta(minutes=1)},
                     config.JWT_SECRET, algorithm="HS256")


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer garbage"},
                                     {"Authorization": f"Bearer {EXPIRED}"}])
@pytest.mark.parametrize("method,path", [("post", "/orders"), ("get", "/orders"),
                                         ("get", "/orders/00000000-0000-0000-0000-000000000000"),
                                         ("patch", "/orders/00000000-0000-0000-0000-000000000000"),
                                         ("delete", "/orders/00000000-0000-0000-0000-000000000000")])
def test_every_endpoint_requires_auth(client, method, path, headers):  # A6
    kwargs = {"json": {}} if method in ("post", "patch") else {}
    assert getattr(client, method)(path, headers=headers, **kwargs).status_code == 401


def test_upload_requires_auth(client, fake):  # A6
    assert upload(client, {}).status_code == 401
    assert fake.calls == 0


def test_password_is_hashed(client, alice, session):  # A7
    user = session.exec(select(User)).first()
    assert user.password_hash != "password123" and user.password_hash.startswith("$argon2")


# ---- CRUD ---------------------------------------------------------------------------------------------------

def test_create_complete_order_is_ready(client, alice):  # A8
    r = client.post("/orders", headers=alice, json=VALID)
    assert r.status_code == 201
    o = r.json()
    assert o["status"] == "ready" and o["issues"] == [] and o["id"]
    assert o["field_origins"]["provider_npi"] == "manual" and o["extraction"] is None


def test_create_partial_order_needs_review(client, alice):  # A9
    o = client.post("/orders", headers=alice, json={"patient_last_name": "Doe"}).json()
    assert o["status"] == "needs_review"
    assert codes(o) == {"missing"}


@pytest.mark.parametrize("body", [{"provider_npi": "9182734556"}, {"patient_dob": "2099-01-01"}])
def test_create_invalid_value_rejected(client, alice, session, body):  # A10
    r = client.post("/orders", headers=alice, json=body)
    assert r.status_code == 422
    assert order_count(session) == 0


def test_get_persisted(client, alice):  # A11
    oid = client.post("/orders", headers=alice, json=VALID).json()["id"]
    o = client.get(f"/orders/{oid}", headers=alice).json()
    assert {k: o[k] for k in VALID} == VALID


def test_list_filter_and_limit(client, alice):  # A12
    client.post("/orders", headers=alice, json=VALID)
    client.post("/orders", headers=alice, json={"patient_last_name": "Doe"})
    client.post("/orders", headers=alice, json={"patient_last_name": "Roe"})
    r = client.get("/orders", headers=alice, params={"status": "needs_review", "limit": 1}).json()
    assert len(r) == 1 and r[0]["status"] == "needs_review"
    assert len(client.get("/orders", headers=alice).json()) == 3


def test_patch_fixes_sample_npi_and_keeps_original_read(client, alice, fake):  # A13
    fake.result = sample()
    oid = upload(client, alice).json()["id"]
    r = client.patch(f"/orders/{oid}", headers=alice, json={"provider_npi": "1234567893"})
    assert r.status_code == 200
    o = client.get(f"/orders/{oid}", headers=alice).json()
    assert o["provider_npi"] == "1234567893" and o["field_origins"]["provider_npi"] == "manual"
    assert codes(o) == {"implausible_age"}
    assert o["status"] == "needs_review"
    read = o["extraction"]["fields"]["provider_npi"]
    assert read["value_as_read"] == "9182734556" and read["page"] == 1 and read["outcome"] == "invalid_npi"


def test_patch_invalid_value_leaves_order_unchanged(client, alice):  # A14
    oid = client.post("/orders", headers=alice, json=VALID).json()["id"]
    assert client.patch(f"/orders/{oid}", headers=alice, json={"provider_npi": "9182734556"}).status_code == 422
    assert client.get(f"/orders/{oid}", headers=alice).json()["provider_npi"] == "1234567893"


@pytest.mark.parametrize("body", [{"status": "ready"}, {"owner_id": "00000000-0000-0000-0000-000000000000"}])
def test_patch_cannot_set_status_or_owner(client, alice, body):  # A15
    oid = client.post("/orders", headers=alice, json={"patient_last_name": "Doe"}).json()["id"]
    assert client.patch(f"/orders/{oid}", headers=alice, json=body).status_code == 422
    assert client.get(f"/orders/{oid}", headers=alice).json()["status"] == "needs_review"


def test_delete(client, alice):  # A16
    oid = client.post("/orders", headers=alice, json=VALID).json()["id"]
    assert client.delete(f"/orders/{oid}", headers=alice).status_code == 204
    assert client.get(f"/orders/{oid}", headers=alice).status_code == 404


def test_other_users_order_is_404(client, alice, bob):  # A17, A18
    oid = client.post("/orders", headers=alice, json=VALID).json()["id"]
    assert client.get(f"/orders/{oid}", headers=bob).status_code == 404
    assert client.patch(f"/orders/{oid}", headers=bob, json={"provider_npi": None}).status_code == 404
    assert client.delete(f"/orders/{oid}", headers=bob).status_code == 404
    assert client.get("/orders", headers=bob).json() == []
    assert client.get(f"/orders/{oid}", headers=alice).json()["provider_npi"] == "1234567893"


def test_bad_id_not_500(client, alice):  # A19
    assert client.get("/orders/not-a-uuid", headers=alice).status_code in (404, 422)


def test_patch_null_empties_omitted_unchanged(client, alice):  # A36
    oid = client.post("/orders", headers=alice, json=VALID).json()["id"]
    o = client.patch(f"/orders/{oid}", headers=alice, json={"provider_npi": None}).json()
    assert o["provider_npi"] is None and codes(o) == {"missing"} and o["status"] == "needs_review"
    assert o["patient_last_name"] == "Doe"


def test_age_warning_survives_same_dob(client, alice, fake):  # A37
    fake.result = sample()
    oid = upload(client, alice).json()["id"]
    o = client.patch(f"/orders/{oid}", headers=alice, json={"patient_dob": "1900-12-05"}).json()
    assert "implausible_age" in codes(o) and o["status"] == "needs_review"


def test_assumed_month_first_survives_unrelated_patch(client, alice, fake):  # A39
    fake.result = good(patient_dob=reading("1980-04-05", "04/05/1980"))
    oid = upload(client, alice).json()["id"]
    client.patch(f"/orders/{oid}", headers=alice, json={"patient_last_name": "Doe"})
    assert codes(client.get(f"/orders/{oid}", headers=alice).json()) == {"assumed_month_first"}
    client.patch(f"/orders/{oid}", headers=alice, json={"patient_dob": "1980-04-05"})
    o = client.get(f"/orders/{oid}", headers=alice).json()
    assert o["issues"] == [] and o["status"] == "ready"


# ---- upload -------------------------------------------------------------------------------------------------

def test_upload_good(client, alice, fake):  # A20
    r = upload(client, alice)
    assert r.status_code == 201
    o = r.json()
    assert o["status"] == "ready" and o["provider_npi"] == "1234567893"
    assert o["source_pages"] == 1 and len(o["source_sha256"]) == 64
    assert o["extraction"]["fields"]["patient_last_name"] == {
        "value_as_read": "Doe", "quote": "Patient: Jane Doe", "page": 1, "confidence": "high", "outcome": "accepted"}
    assert [x["id"] for x in client.get("/orders", headers=alice).json()] == [o["id"]]
    assert fake.calls == 1


def test_upload_sample_fax_result(client, alice, fake):  # A21
    fake.result = sample()
    o = upload(client, alice).json()
    assert (o["patient_first_name"], o["patient_last_name"], o["patient_dob"]) == ("Marie", "Curie", "1900-12-05")
    assert o["provider_name"] == "Arjun Raj D.P.M" and o["provider_npi"] is None
    assert codes(o) == {"invalid_npi", "implausible_age"} and o["status"] == "needs_review"


def test_upload_blank_document(client, alice, fake):  # A22
    fake.result = good(**{f: reading(None, None, page=0) for f in
                          ("patient_first_name", "patient_last_name", "patient_dob", "provider_name", "provider_npi")})
    o = upload(client, alice).json()
    assert codes(o) == {"not_found"} and len(o["issues"]) == 5


@pytest.mark.parametrize("data,ctype", [(b"hello, not a pdf at all", "application/pdf"),
                                        (b"\x89PNG\r\n\x1a\n0000", "image/png")])
def test_upload_not_pdf(client, alice, fake, session, data, ctype):  # A23
    r = upload(client, alice, data, ctype)
    assert r.status_code == 415 and r.json()["detail"]["code"] == "not_a_pdf"
    assert fake.calls == 0 and order_count(session) == 0


def test_upload_too_big(client, alice, fake, session, monkeypatch):  # A24
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    big = pdf_bytes() + b"0" * (1024 * 1024)
    r = upload(client, alice, big)
    assert r.status_code == 413
    assert fake.calls == 0 and order_count(session) == 0


def test_upload_too_many_pages(client, alice, fake, monkeypatch):  # A25
    monkeypatch.setattr(config, "MAX_PAGES", 3)
    r = upload(client, alice, pdf_bytes(pages=4))
    assert r.status_code == 413 and r.json()["detail"]["code"] == "too_many_pages"
    assert fake.calls == 0


def test_upload_encrypted(client, alice, fake):  # A26
    r = upload(client, alice, pdf_bytes(password="secret"))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "password_protected"
    assert fake.calls == 0


def test_upload_garbage_after_magic(client, alice, fake):  # A27
    r = upload(client, alice, b"%PDF-1.7\n" + b"\x00garbage" * 50)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unreadable_pdf"
    assert fake.calls == 0


@pytest.mark.parametrize("err,status,retryable", [
    (ExtractionFailed("extraction_failed", "timeout", retryable=True), 502, True),        # A28
    (ExtractionFailed("extraction_refused", "refused", retryable=False), 422, False),     # A29
    (ExtractionFailed("extraction_unavailable", "bad key", retryable=False), 503, False),  # A30
])
def test_extraction_failures_create_no_order(client, alice, fake, session, err, status, retryable):
    fake.result = err
    r = upload(client, alice)
    assert r.status_code == status
    assert r.json()["detail"] == {"code": err.code, "message": err.message, "retryable": retryable}
    assert order_count(session) == 0


def test_no_api_key_is_503(client, alice, session, monkeypatch):  # A30 (real dependency)
    app.dependency_overrides.pop(get_extractor)
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    r = upload(client, alice)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "extraction_unavailable"
    assert order_count(session) == 0


def test_user_quota(client, alice, fake, monkeypatch):  # A31
    monkeypatch.setattr(config, "USER_DAILY_UPLOADS", 2)
    assert upload(client, alice).status_code == 201
    assert upload(client, alice).status_code == 201
    r = upload(client, alice)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "user_quota"
    assert fake.calls == 2


def test_global_quota(client, alice, bob, fake, monkeypatch):  # A32
    monkeypatch.setattr(config, "GLOBAL_DAILY_UPLOADS", 1)
    assert upload(client, alice).status_code == 201
    r = upload(client, bob)
    assert r.status_code == 429 and r.json()["detail"]["code"] == "global_quota"
    assert fake.calls == 1


def test_no_phi_in_logs(client, alice, fake, caplog):  # A33
    fake.result = sample()
    with caplog.at_level(logging.DEBUG):
        upload(client, alice, name="marie-curie-order.pdf")
    text = "\n".join(r.getMessage() for r in caplog.records)
    for secret in ("Marie", "Curie", "1900", "Arjun", "9182734556", "marie-curie"):
        assert secret not in text
    assert "order uploaded" in text


def test_health_and_docs(client):  # A34
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 200


def test_upload_missing_file(client, alice):  # A35
    assert client.post("/orders/upload", headers=alice).status_code == 422


def test_content_length_checked_before_body(client, alice, fake, monkeypatch):  # A38
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 1)
    big = b"%PDF-" + b"0" * (3 * 1024 * 1024)
    r = upload(client, alice, big)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "file_too_large"
    assert fake.calls == 0


def test_new_user_has_no_orders(client, alice):
    other = make_user(client, "carol@example.com")
    client.post("/orders", headers=alice, json=VALID)
    assert client.get("/orders", headers=other).json() == []
