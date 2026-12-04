# 04 Test cases

Types: **U** unit (pure functions), **A** API (FastAPI `TestClient`, in-memory SQLite, fake extractor),
**M** manual (written check, done before submitting). No automated test calls Claude: `get_extractor` is
overridden with a `FakeExtractor` that returns a canned `Extraction` or raises `ExtractionFailed`, and counts
its calls. Test PDFs are built inside the tests with `pypdf` (blank pages, encrypted copies), so no binary
fixtures are needed except the sample fax.

"Good extraction" below = `is_order=True`, all five fields with confidence `high`, a quote containing the
value, page 1, `provider_role` and `npi_role` both `ordering`, label "Prescriber", NPI `1234567893` (valid),
DOB `1980-03-15` quoted as `03/15/1980`.

Updated after the Codex plan review (`03-plan-feedback.md`): U14, U22, U23, A13, A30, M1, M2, M7 changed;
U27–U30, A36–A38 and M13 added.

## Validation and `accept()` (U)

| ID | Req | Input | Expected |
|---|---|---|---|
| U1 | R5 | `is_valid_npi("1234567893")` | True (CMS example) |
| U2 | R5 | `"9182734556"` (sample), `"1234567890"` | False (check digit) |
| U3 | R5 | `"123456789"`, `"12345678901"`, `"3234567893"`, `"12345-6789"` | False (length, first digit, non-digits) |
| U4 | R5 | DOB `2099-01-01`; `1990-02-30` | `invalid_date` (future; not a real date) |
| U5 | R5 | DOB `1900-12-05` quoted `12/05/1900` | value kept, warning `implausible_age` |
| U6 | R5 | first name `""`, `"123"`, `"   "` | `invalid_name`, field null |
| U7 | R6 | good extraction | five values set, notes empty |
| U8 | R6 | NPI `value=None` | `npi` null, note `not_found` |
| U9 | R6 | last name confidence `low` | null, `low_confidence`, value as read kept in note |
| U10 | R6 | first name quote `None`; another with page `0`; another with page `5` of 4 | null, `no_source` |
| U11 | R6 | last name `"Smith"`, quote `"Patient: Jones"` | null, `source_mismatch` |
| U12 | R6, A10 | DOB value `1980-03-15`, quote `15/03/1980` | null, `source_mismatch` (month-first reading of the quote ≠ value) |
| U13 | R6 | `conflicts=["patient_dob"]` | DOB null, `conflicting_values` |
| U14 | R4, R6 | `provider_role="referring"`; separately `"unknown"` | provider name null, `not_ordering_provider` |
| U27 | R4, R6 | `provider_role="ordering"`, `npi_role="referring"` (valid NPI, good quote); separately `npi_role="unknown"` | provider name saved; NPI null, `not_ordering_provider`, value as read kept in `extraction` |
| U28 | R6, A11 | `is_order=False` with a legible, well-supported name and DOB | all five null, `not_an_order`; `extraction` holds only `is_order=false`, no names or dates |
| U29 | R6, A11 | the same fields with `is_order=True` | name and DOB saved |
| U30 | A2 | `compute_issues`: manual DOB `1900-12-05`; manual value over a `medium_confidence` extraction | `implausible_age` present; `medium_confidence` gone |
| U15 | R5, A2 | NPI `9182734556`, good quote | null, `invalid_npi`, `value_as_read="9182734556"` |
| U16 | A10 | DOB quote `03/15/80` (two-digit year); separately `date_order="day_first"` | null, `ambiguous_date` |
| U31 | A10 | DOB `1980-04-05` quoted `04/05/1980`: with `date_order="unknown"`; with `"month_first"`; and DOB quoted `03/15/1980` with `"unknown"` | first: value kept, warning `assumed_month_first`; second and third: kept, no warning |
| U17 | R6 | provider confidence `medium` | value kept, warning `medium_confidence` |
| U18 | R6 | name quote `"ARJUN RAJ, D.P.M."`, value `"Arjun Raj D.P.M"` | accepted (comparison ignores case and punctuation) |
| U19 | R6 | DOB quote `"March 15, 1980"` and `"1980-03-15"` | accepted |
| U20 | A2 | status rule | `ready` only when five values set and no notes; else `needs_review` |
| U21 | R9 | `DATABASE_URL="postgres://u:p@h/db"` | rewritten to `postgresql+psycopg://u:p@h/db` |

## Extractor (U, Claude client mocked)

| ID | Req | Input | Expected |
|---|---|---|---|
| U22 | R3 | `ClaudeExtractor.extract(pdf)` with a mocked client | request has one `document` block, `source.type="base64"`, `media_type="application/pdf"`, data = the PDF; `output_format=Extraction`; model from `CLAUDE_MODEL`; client built with `max_retries=0` and the configured timeout |
| U23 | R17 | mocked client raises `APITimeoutError`, `APIConnectionError`, a 529/500 status error; separately `AuthenticationError`, `NotFoundError` (bad model), `BadRequestError` | first group: `ExtractionFailed(code="extraction_failed", retryable=True)`; second group: `code="extraction_unavailable"`, `retryable=False` |
| U24 | R17 | mocked response `parsed_output=None`, `stop_reason="max_tokens"` | `extraction_failed`, retryable |
| U25 | R17 | `stop_reason="refusal"` | `ExtractionFailed(code="extraction_refused", retryable=False)` |
| U26 | R11 | any failure above | exception message contains no document text |

## Auth (A)

| ID | Req | Input | Expected |
|---|---|---|---|
| A1 | R7 | register `{email, password}` | 201; response has no password or hash |
| A2 | R7 | register same email again, different case | 409 |
| A3 | R7 | register password of 7 chars; bad email | 422 |
| A4 | R7 | `/auth/token` right password | 200, `token_type="bearer"` |
| A5 | R7 | wrong password; unknown email | 401, same body for both |
| A6 | R7 | each of `POST/GET /orders`, `GET/PATCH/DELETE /orders/{id}`, `POST /orders/upload` with no token, a garbage token, an expired token | 401 |
| A7 | R11 | read the `user` row | `password_hash` ≠ password, starts with `$argon2` |

## Orders CRUD and isolation (A)

| ID | Req | Input | Expected |
|---|---|---|---|
| A8 | R1 | `POST /orders` with five valid values | 201, status `ready`, `id` set |
| A9 | R1 | `POST /orders` with only a last name | 201, status `needs_review` (missing fields) |
| A10 | R1, R5 | `POST /orders` with NPI `9182734556`; DOB in the future | 422, nothing saved |
| A11 | R1 | `GET /orders/{id}` after create; new session reads it | same values (persisted) |
| A12 | R1 | `GET /orders?status=needs_review`, `limit=1` | filtered, at most 1 |
| A13 | R1, A2 | upload with the sample fax's extraction (A21), then `PATCH` NPI to `1234567893`, then `GET` | NPI saved with origin `manual`, its issue gone; `extraction.provider_npi` still shows `9182734556`, its quote, page 1 and outcome `invalid_npi`; the DOB `implausible_age` warning is still there, so status stays `needs_review` |
| A36 | R1 | `PATCH {"provider_npi": null}` on a `ready` order; body omits the other fields | NPI emptied with a `missing` issue, status `needs_review`; other fields unchanged |
| A37 | A2 | `PATCH` the DOB to the same `1900-12-05` | 200; `implausible_age` still present; status `needs_review` |
| A39 | A10 | upload with DOB `04/05/1980` and `date_order="unknown"`; `PATCH` the last name; fresh `GET`; then `PATCH` the DOB to `1980-04-05`; `GET` | after the first PATCH `assumed_month_first` is still there (recomputed from stored `date_order`); after the DOB PATCH it is gone |
| A14 | R1, R5 | `PATCH` NPI to `9182734556` | 422; order unchanged |
| A15 | R1 | `PATCH` with `status` or `owner_id` in body | ignored or 422; status and owner unchanged |
| A16 | R1 | `DELETE /orders/{id}` then `GET` | 204, then 404 |
| A17 | R8 | user B: `GET`, `PATCH`, `DELETE` user A's order | 404 each; A's order unchanged |
| A18 | R8 | user B: `GET /orders` | does not contain A's orders |
| A19 | R1 | `GET /orders/not-a-uuid` | 404 or 422, not 500 |

## Upload (A)

| ID | Req | Input | Expected |
|---|---|---|---|
| A20 | R2 | 1-page PDF, fake returns good extraction | 201; five fields; status `ready`; `field_sources` has quote + page per field; `source_pages=1`, `source_sha256` set; order is in `GET /orders` |
| A21 | R2, A2 | fake returns the sample fax's extraction (NPI `9182734556`, DOB 1900) | 201; NPI null with `invalid_npi`; DOB `1900-12-05` with `implausible_age`; status `needs_review` |
| A22 | A11 | blank PDF, fake returns all fields null | 201; all null, five `not_found` notes |
| A23 | R18 | `.txt` content with `application/pdf` type; PNG bytes | 415; fake called 0 times; no order |
| A24 | R18 | 10 MB + 1 byte | 413; fake 0 calls; no order |
| A25 | R18 | 51-page PDF | 413; fake 0 calls |
| A26 | R18 | encrypted PDF | 422 `password_protected`; fake 0 calls |
| A27 | R18 | `%PDF-` followed by garbage | 422 `unreadable_pdf`; fake 0 calls |
| A28 | R17 | fake raises `extraction_failed` retryable | 502, `retryable: true`; no order row |
| A29 | R17 | fake raises `extraction_refused` | 422, `retryable: false`; no order row |
| A30 | R17 | no API key configured (real dependency); separately fake raises `extraction_unavailable` | 503, `retryable: false`; no order row |
| A38 | R18 | request with `Content-Length` over 11 MB; separately no `Content-Length` | 413 / 411 before the body is read; fake 0 calls; no order |
| A31 | R15 | user's 21st upload today (`USER_DAILY_UPLOADS=20`, set low in test) | 429; fake 0 calls for that request |
| A32 | R15 | two users, global cap reached | 429 for the next user; fake 0 calls |
| A33 | R11 | A20 with `caplog` at DEBUG | no record contains any patient or provider value, quote, or file name |
| A34 | R11 | `GET /health`; `GET /docs` | 200, 200 |
| A35 | R11 | missing `file` field | 422, not 500 |

## Manual checks (M)

| ID | Req | Check | Expected |
|---|---|---|---|
| M1 | R3, R4, R9, R16 | from `backend/`: `python scripts/acceptance.py <URL> "../instructions/DME Patient Demo Document CPAP.fax.pdf" samples/cpap-fax.expected.json` | matches the table in `02-requirements.md` "Acceptance check": Marie / Curie / `1900-12-05` + warning / Arjun Raj D.P.M / NPI null + `invalid_npi` / `needs_review`; `GET` as owner returns the same; a second user gets 404 |
| M2 | R3, R6 | same script: `samples/referral-fax-no-npi.pdf` with its expected file (ordering doctor on page 2, no NPI, referring NPI as decoy), on the final deployment | missing field null with `not_found`, nothing invented. (Last item on the cut list) |
| M13 | R9 | on the first deploy: `/health` on the public URL; once auth is deployed: register and log in there | 200 with the database check passing; then a real Postgres write and read, well before the final window |
| M3 | R6 | read each returned quote against the fax | every quote is really on that page |
| M4 | R9, R16 | time the whole sample upload on the live URL (client side, end to end) | well under Render's request timeout; recorded in the README |
| M5 | R9 | `GET <public URL>/health` and `/docs` from a browser not signed in to anything | 200 |
| M6 | R10 | repo check | API is Python; no frontend, or JS/TS only |
| M7 | R12, R13 | `agent-sessions/` and the thing actually delivered (repo link or zip) | this session and each Codex session exported; `git grep -n "sk-ant"` and a read-through find no secrets; the delivered repo or zip contains `agent-sessions/` and the full commit history |
| M8 | R13 | `git log --oneline` | many small commits, one per step |
| M9 | R14 | fresh clone: follow `AGENTS.md` | `pytest -q` runs all tests in one command; ruff clean |
| M10 | R11 | `docker compose up --build` from a fresh clone | API healthy, register + upload works (with a key) |
| M11 | R11 | CI on the last push | green |
| M12 | R16 | follow the README walkthrough on the live URL as a new user | done in about a minute |

## Coverage check

| Req | Tests |
|---|---|
| R1 | A8–A16, A19, A36 |
| R2 | A20, A21 |
| R3 | U22, M1, M2 |
| R4 | U14, U27, M1 |
| R5 | U1–U6, U15, A10, A14 |
| R6 | U7–U19, U27–U29, M2, M3 |
| R7 | A1–A6 |
| R8 | A17, A18, M1 |
| R9 | U21, M1, M4, M5, M13 |
| R10 | M6 |
| R11 | U26, A7, A33–A35, M10, M11 |
| R12 | M7 |
| R13 | M8 |
| R14 | M9 |
| R15 | A31, A32 |
| R16 | M1, M4, M12 |
| R17 | U23–U25, A28–A30 |
| R18 | A23–A27, A38 |
| A2, A10, A11 | U12, U15, U16, U20, U28–U31, A13, A21, A22, A37, A39 |

Every requirement has at least one test. R3, R4 and R9 depend on the real model and the live service, so
their proof is M1 (automated tests can only show the request shape and our own rules).

## Added after the Codex test review (Gate C)

- M14 (R2–R5): `samples/order-fax-complete.pdf` + expected file through the live upload: all five values, NPI
  from page 1, `ready`, no issues, same values on owner read-back.
- New automated tests are tagged with these IDs in `test_validation.py` and `test_api.py`; see
  `docs/reviews/decisions.md` "Gate C" for the list.

## Where the suite stands at submission

- Backend: **226 tests** (`pytest -q`; 224 run anywhere, 2 quota concurrency tests need Postgres and run in CI).
  They cover every ID above plus the regression tests added at each Codex review (evidence matching, label
  binding, guarantor dates, undecided roles, frontend mount, quota concurrency); `reviews/decisions.md` lists
  them per review.
- Frontend: 3 tests of the API client (`npm test`), a clean TypeScript build, and browser checks FM1–FM6 in
  `06-frontend.md` (results in `reviews/decisions.md`).
- Live: M1, M2 and M14 with the real model on the public URL, recorded in `acceptance-results.md`.
- M7: the Claude Code session is exported to `agent-sessions/` (personal details unrelated to the task redacted,
  listed in its README; scanned for keys and tokens: none). Codex sessions are not exported. Still to check by
  hand: that the package the reviewers receive contains the folder.
