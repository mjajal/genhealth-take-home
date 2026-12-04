"""End-to-end check against a running API (local or deployed). Uses the real model.

Run from backend/ (quote paths that contain spaces):

    python scripts/acceptance.py <base_url> "<pdf>" "<expected.json>"

Registers a new user, uploads the PDF, reads the order back as the owner, checks that a second user gets 404 and
no token gets 401, then compares with the expected JSON. Exits non-zero on any mismatch.

Expected JSON keys (all optional except that the file is required):
  five field names     exact value (provider_name: same words, ignoring case and punctuation)
  status               "ready" or "needs_review"
  issues               {field: code} - must equal the order's issues exactly
  extraction_fields    {field: {key: value}} - each listed key of the stored observation must match
"""

import json
import re
import sys
import time
import uuid
from pathlib import Path

import httpx

if len(sys.argv) != 4:
    sys.exit(__doc__)
base, pdf, expected = sys.argv[1].rstrip("/"), Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text("utf-8"))
c = httpx.Client(base_url=base, timeout=120)
failures = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}{'  ' + detail if detail and not ok else ''}")
    if not ok:
        failures.append(name)


def words(s):
    return re.findall(r"[^\W\d_]+", (s or "").casefold())


def login() -> dict:
    email, pw = f"acceptance-{uuid.uuid4().hex[:8]}@example.com", uuid.uuid4().hex
    c.post("/auth/register", json={"email": email, "password": pw}).raise_for_status()
    tok = c.post("/auth/token", data={"username": email, "password": pw}).raise_for_status().json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


health = c.get("/health").json()
check("health", health.get("ok") is True)
print(f"      deployed version: {health.get('version')}")
owner = login()
t = time.monotonic()
r = c.post("/orders/upload", headers=owner, files={"file": (pdf.name, pdf.read_bytes(), "application/pdf")})
seconds = time.monotonic() - t
check("upload 201", r.status_code == 201, f"{r.status_code} {r.text[:300]}")
if r.status_code != 201:
    sys.exit(1)
order = r.json()
print(f"      upload took {seconds:.1f}s end to end")
fields = ("patient_first_name", "patient_last_name", "patient_dob", "provider_name", "provider_npi")
print(json.dumps({k: order[k] for k in (*fields, "status")}, indent=2))
for f, read in (order["extraction"] or {}).get("fields", {}).items():
    print(f"      read {f}: {read['value_as_read']!r} p.{read['page']} quote {read['quote']!r} -> {read['outcome']}")
for i in order["issues"]:
    print(f"      issue {i['field']}: {i['code']}")

back = c.get(f"/orders/{order['id']}", headers=owner)
check("owner read-back matches upload", back.status_code == 200 and back.json() == order)
check("second user gets 404", c.get(f"/orders/{order['id']}", headers=login()).status_code == 404)
check("unauthenticated gets 401", c.get(f"/orders/{order['id']}").status_code == 401)

for k, want in expected.items():
    if k == "issues":
        got = {i["field"]: i["code"] for i in order["issues"]}
        check(f"issues == {want}", got == want and len(order["issues"]) == len(want), f"got {order['issues']}")
    elif k == "extraction_fields":
        for f, keys in want.items():
            read = (order["extraction"] or {}).get("fields", {}).get(f, {})
            for kk, vv in keys.items():
                check(f"extraction.{f}.{kk} == {vv!r}", read.get(kk) == vv, f"got {read.get(kk)!r}")
    elif k == "provider_name":
        check(f"provider_name ~ {want!r}", "".join(words(order[k])) == "".join(words(want)), f"got {order[k]!r}")
    else:
        check(f"{k} == {want!r}", order.get(k) == want, f"got {order.get(k)!r}")

print(f"\n{len(failures)} failure(s)")
sys.exit(1 if failures else 0)
