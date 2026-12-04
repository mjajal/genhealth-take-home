"""End-to-end check against a running API (local or deployed). Uses the real model.

    python scripts/acceptance.py <base_url> <pdf> [expected.json]

Registers a new user, uploads the PDF, reads the order back as the owner, checks a second user gets 404,
and compares the result with the expected JSON (if given). Exits non-zero on any mismatch.
"""

import json
import sys
import time
import uuid
from pathlib import Path

import httpx

base, pdf = sys.argv[1].rstrip("/"), Path(sys.argv[2])
expected = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")) if len(sys.argv) > 3 else None
c = httpx.Client(base_url=base, timeout=120)
failures = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'  ' + detail if detail and not ok else ''}")
    if not ok:
        failures.append(name)


def login() -> dict:
    email, pw = f"acceptance-{uuid.uuid4().hex[:8]}@example.com", uuid.uuid4().hex
    c.post("/auth/register", json={"email": email, "password": pw}).raise_for_status()
    tok = c.post("/auth/token", data={"username": email, "password": pw}).raise_for_status().json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


check("health", c.get("/health").json().get("ok") is True)
owner = login()
t = time.monotonic()
r = c.post("/orders/upload", headers=owner, files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
seconds = time.monotonic() - t
check("upload 201", r.status_code == 201, f"{r.status_code} {r.text[:300]}")
if r.status_code != 201:
    sys.exit(1)
order = r.json()
print(f"      upload took {seconds:.1f}s end to end")
print(json.dumps({k: order[k] for k in ("patient_first_name", "patient_last_name", "patient_dob", "provider_name",
                                        "provider_npi", "status")}, indent=2))
for i in order["issues"]:
    print(f"      issue {i['field']}: {i['code']} - {i['message']}")

back = c.get(f"/orders/{order['id']}", headers=owner)
check("owner read-back matches upload", back.status_code == 200 and back.json() == order)
check("second user gets 404", c.get(f"/orders/{order['id']}", headers=login()).status_code == 404)
check("unauthenticated gets 401", c.get(f"/orders/{order['id']}").status_code == 401)

if expected:
    for k, v in expected.items():
        got = sorted({i["code"] for i in order["issues"]}) if k == "issue_codes" else order.get(k)
        want = sorted(v) if k == "issue_codes" else v
        check(f"{k} == {want!r}", got == want, f"got {got!r}")

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
