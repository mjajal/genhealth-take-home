# DME order intake

A REST API, with a small web app on top, for a durable medical equipment supplier. Upload a faxed order PDF and
it extracts the patient's first name, last name and date of birth, and the ordering provider's name and NPI. A
value is saved only if the document supports it and it passes checks; anything else is left empty and flagged
for a person to review. Each user sees only their own orders.

**Live:** https://genhealth-orders-api.onrender.com (a small web app) · API docs at
[/docs](https://genhealth-orders-api.onrender.com/docs) · [/health](https://genhealth-orders-api.onrender.com/health)

Built for the GenHealth Full Stack AI Engineer take-home (`instructions/`), in one 3-hour sitting.

## Try it in a minute

**Web app:** open https://genhealth-orders-api.onrender.com → **New here? Register** → **Upload order PDF**
(try `instructions/DME Patient Demo Document CPAP.fax.pdf`). The review screen shows each field with the quote
and page it came from, what was flagged and why. You can correct a field, or confirm a flagged value as read;
the server re-checks it and sets the status.

**Swagger:** open [/docs](https://genhealth-orders-api.onrender.com/docs) → `POST /auth/register` with an
email and a password (8+ characters) → click **Authorize** and enter the same email (as username) and password →
`POST /orders/upload` with a PDF → `GET /orders`.

**With curl** (macOS, Linux, Git Bash). Use your own email; each can register once.

```bash
BASE=https://genhealth-orders-api.onrender.com
EMAIL=you@example.com PASSWORD=a-long-password
curl -s -X POST $BASE/auth/register -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}"
TOKEN=$(curl -s -X POST $BASE/auth/token -d "username=$EMAIL&password=$PASSWORD" \
  | sed 's/.*"access_token":"\([^"]*\)".*/\1/')
curl -s -X POST $BASE/orders/upload -H "Authorization: Bearer $TOKEN" \
  -F "file=@instructions/DME Patient Demo Document CPAP.fax.pdf;type=application/pdf"
curl -s $BASE/orders -H "Authorization: Bearer $TOKEN"
```

**With PowerShell** (Windows):

```powershell
$base = "https://genhealth-orders-api.onrender.com"
$email = "you@example.com"; $password = "a-long-password"
Invoke-RestMethod -Method Post "$base/auth/register" -ContentType "application/json" -Body (@{email=$email; password=$password} | ConvertTo-Json)
$token = (Invoke-RestMethod -Method Post "$base/auth/token" -Body @{username=$email; password=$password}).access_token
curl.exe -s -X POST "$base/orders/upload" -H "Authorization: Bearer $token" -F "file=@instructions/DME Patient Demo Document CPAP.fax.pdf;type=application/pdf"
Invoke-RestMethod "$base/orders" -Headers @{Authorization="Bearer $token"}
```

An upload takes about 3 to 15 seconds. The service runs on Render and `render.yaml` asks for a Starter
instance, which doesn't sleep. If it is running on a free instance, the first request after 15 idle minutes
can take about a minute while it wakes.

### What you get back for the supplied sample fax

```json
{
  "patient_first_name": "Marie", "patient_last_name": "Curie", "patient_dob": "1900-12-05",
  "provider_name": "Arjun Raj D.P.M", "provider_npi": null,
  "status": "needs_review",
  "issues": [
    {"field": "patient_dob", "code": "implausible_age", "message": "Date of birth gives an age over 120; confirm it."},
    {"field": "provider_npi", "code": "invalid_npi", "message": "Not a valid NPI (10 digits, starts with 1 or 2, check digit). Read as '9182734556' (page 1)."}
  ],
  "extraction": {"fields": {"provider_npi": {"value_as_read": "9182734556", "quote": "Prescriber NPI: 9182734556", "page": 1, "confidence": "high", "outcome": "invalid_npi"}, "...": "..."}}
}
```

The sample's NPI fails the CMS check digit, so it is not saved as the provider's NPI; what the fax says is kept
next to the reason. The provider is the prescriber on page 1, not the referring physician on page 2.

### Reliability example: a missing NPI is left missing

`backend/samples/referral-fax-no-npi.pdf` is a synthetic two-page scanned fax built to tempt a guess. Page 1
has a **referring** doctor with a valid NPI (`Referring NPI: 1245319599`). Page 2 is the order, signed by the
**ordering** physician, Helen Okafor, MD, whose NPI line is blank (`NPI: ____`). Result on the live service:

```json
{"provider_name": "Helen Okafor, MD", "provider_npi": null, "status": "needs_review",
 "issues": [{"field": "provider_npi", "code": "not_found", "message": "Not found in the document."}]}
```

The ordering provider comes from page 2, and the NPI stays empty instead of borrowing the referring doctor's
valid number from page 1. Even if the model had returned that number, the code would reject it: an NPI is only
accepted when its quote ties it to the ordering role (`Referring NPI: ...` is rejected as
`not_ordering_provider`). The third sample, `order-fax-complete.pdf`, is the control: every field printed,
valid NPI, status `ready`. Live results: [docs/acceptance-results.md](docs/acceptance-results.md).

## How it decides what to save

1. **Upload checks, before any model call:** PDF signature and content type, 10 MB and 50 pages at most, not
   password-protected, readable. Then a daily extraction quota (below).
2. **One Claude call** (`claude-sonnet-5-5`) with the whole PDF inline, so scanned, image-only pages are read
   by vision. The reply is constrained to a schema: for each field a value, a verbatim quote, a page and a
   confidence, plus whether the document is an order, the role of the named provider, the role the NPI belongs
   to, conflicting fields, and what the document's dates say about day/month order.
3. **Deterministic rules in plain code** ([validation.py](backend/app/validation.py)) decide field by field. A
   value is rejected when:
   - it is missing, confidence is low, there is no quote, or the page is outside the document;
   - it is not in its own quote as a whole name (an unbroken run of words) or a whole number;
   - the document gives two different values, or the document is not an order at all;
   - **provider and NPI:** the value is not tied to the ordering role in its own part of the quote. Each quote
     is split into entries, and a value takes its label from its own entry or from a note in parentheses right
     after it. "Referring Physician: ..." loses even if the model says "ordering"; "Ordering or referring" and
     "Ordering/Referring" leave the role undecided, so they go to review; "Ordering and referring" is one
     doctor with both roles and is accepted;
   - **date of birth:** the date is labeled as something else (visit, signature, received), belongs to someone
     else ("Guarantor DOB", "(insured)"), the DOB field itself says "unknown" or is blank, the year has two
     digits, the document's dates are day-first, or it is not a real date or is in the future;
   - **NPI:** it is not 10 digits starting with 1 or 2 with a valid CMS check digit.
4. **A rejected value is never saved in its field.** The order keeps what was read, its quote, page and the
   reason, and gets status `needs_review`. Three warnings keep the value but still ask for review: age over
   120, medium confidence, and a date such as `04/05/1980` when nothing in the document settles month-first.
5. **A failed extraction is not a missing field.** Timeout, upstream error or cut-off reply → `502` (retry);
   the model declines → `422`; our own key or model setting is wrong → `503`. No order is created.
6. **Corrections:** `PATCH` validates the same way (an invalid value is a `422`), marks the field `manual`,
   keeps the original observation, and recomputes the open issues. `ready` means all five fields are set and
   nothing is open.

## API

| Method and path | Auth | What it does |
|---|---|---|
| `GET /health` | no | Liveness, database check, deployed commit |
| `POST /auth/register` | no | `{email, password}` |
| `POST /auth/token` | no | OAuth2 password form → bearer token (60 min) |
| `POST /orders` | yes | Create an order by hand |
| `GET /orders` | yes | Your orders; `status`, `limit`, `offset` |
| `GET /orders/{id}` | yes | One order; someone else's is a `404` |
| `PATCH /orders/{id}` | yes | Omitted field = unchanged, `null` = emptied |
| `DELETE /orders/{id}` | yes | |
| `POST /orders/upload` | yes | Multipart `file` (PDF) → saved order |

## Run it

**Docker (any OS), API + web app + Postgres:**

```bash
cp backend/.env.example backend/.env      # put your ANTHROPIC_API_KEY in it (Windows: copy)
docker compose up --build
```

Then open http://localhost:8000 (web app) or http://localhost:8000/docs (API). Without a key everything works
except upload, which answers `503`.

**Without Docker** (Python 3.11, SQLite file). This runs the API only, with Swagger at
http://localhost:8000/docs; for the web app see "Frontend" below.

macOS / Linux:

```bash
cd backend
python3.11 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
cp .env.example .env                      # add ANTHROPIC_API_KEY
.venv/bin/python -m uvicorn app.main:app --reload
```

Windows PowerShell:

```powershell
cd backend
py -3.11 -m venv .venv
.venv\Scripts\pip install -r requirements-dev.txt
copy .env.example .env                    # add ANTHROPIC_API_KEY
.venv\Scripts\python -m uvicorn app.main:app --reload
```

**Tests and lint** (no API key needed; the model is always faked):

```bash
cd backend
.venv/bin/python -m pytest -q             # Windows: .venv\Scripts\python -m pytest -q
.venv/bin/python -m ruff check .
```

That is 224 tests. Two more (the quota concurrency tests) need a real Postgres and are skipped unless
`TEST_DATABASE_URL` points at a disposable one; CI runs all 226 with a Postgres service. The frontend has
3 tests of its API client (`npm test`).

**End-to-end check with the real model**, against any running instance (local or the live URL):

```bash
cd backend
.venv/bin/python scripts/acceptance.py https://genhealth-orders-api.onrender.com \
  "../instructions/DME Patient Demo Document CPAP.fax.pdf" samples/cpap-fax.expected.json
```

It registers a user, uploads, reads the order back, checks that a second user gets `404`, and compares with the
expected file. `backend/samples/` has two more synthetic scanned faxes: one with no NPI for the ordering doctor
and a referring doctor's NPI as a decoy, and one complete order that should come back `ready`.
Results on the live URL: [docs/acceptance-results.md](docs/acceptance-results.md).

Settings are environment variables; see [backend/.env.example](backend/.env.example).

## Frontend

A small React + TypeScript app (`frontend/`, Vite, no UI or state libraries). It uses only the API above:
register and sign in, upload a PDF, list orders with a status filter, review an order (each field with its
quote, page, what was read and why it was flagged), edit fields, confirm a flagged value as read, enter an
order by hand, delete. FastAPI serves the built files at `/` from the same image and URL, so there is no CORS and no second deploy; the
mount is added after every API route and only when the built files exist, so tests and a backend-only run are
unchanged. The token is kept in `sessionStorage`; nothing about patients is stored in the browser or logged.

```bash
cd frontend
npm ci
npm run dev        # http://localhost:5173, proxies /auth and /orders to API_URL (default http://127.0.0.1:8000)
npm test           # Node's built-in test runner
npm run build
```

## Quota rules

Every upload that reaches the model costs money, and registration is open, so model calls are capped per UTC day.

| Rule | Value |
|---|---|
| Per user | 20 extractions per UTC day (`USER_DAILY_UPLOADS`) |
| Whole service | 100 extractions per UTC day across all users (`GLOBAL_DAILY_UPLOADS`) |
| Over either cap | `429` with `code` `user_quota` or `global_quota` and `retryable: true`; no order, no model call |
| What counts | Every model call: a reservation is written and **committed before** Claude is called, so a call that then times out, errors or is refused still counts |
| What doesn't count | Uploads rejected before the model: not a PDF, too large, too many pages, password-protected, unreadable, missing or bad token, and uploads refused by the quota itself |
| Day boundary | Midnight UTC; yesterday's reservations don't count |

**Concurrency:** the check and the reservation run inside one Postgres transaction that first takes a
transaction-level advisory lock (`pg_advisory_xact_lock`), and the commit releases it. Every reservation, from
any worker or instance, is serialized, so simultaneous uploads can't exceed either cap.
`tests/test_quota_concurrency.py` fires 12 uploads at once against a real Postgres: exactly 3 pass a user cap of
3, and exactly 4 pass a global cap of 4. With the lock removed, all 12 pass both times. CI runs these tests
against a Postgres service; locally they need `TEST_DATABASE_URL`. SQLite, used only for local runs and the
other tests, uses an in-process lock instead.

## Privacy and logging

The data here is synthetic but handled as PHI.

- **Application logs carry identifiers, not content:** order ID, user ID, status, page count, timings and error
  codes (for example `order uploaded order_id=... user_id=... status=needs_review pages=4 seconds=6.7`,
  `extraction stop_reason=end_turn seconds=3.2`, `extraction failed code=extraction_failed`). They never contain
  patient or provider values, quotes, document text or the uploaded file name. A test uploads a fax and checks
  that none of its values appear in the logs; another checks that an upstream error's text reaches neither the
  logs nor the response.
- **The web server's access log** (uvicorn, and Render's request log) records method, path, status and client
  IP. Paths contain order IDs (random UUIDs) but no patient data; patient data never goes in a URL.
- **PDFs are never stored.** The order keeps the file name, page count and SHA-256. The upload may be spooled to
  a temp file during the request, which the framework deletes afterwards.
- **The model call** is the only place document content leaves the service: the PDF goes inline to the
  Anthropic API (the Files API is not used). Production needs a BAA with the vendor.
- **The browser** keeps only the login token, in `sessionStorage`; nothing about patients is put in
  `localStorage`, the URL or the console.
- **Secrets** live only in environment variables (`backend/.env` locally, gitignored; Render's dashboard in
  production).

## Design

- **FastAPI + SQLModel**, one Docker image (slim Python, non-root user, health check). Postgres on Render,
  SQLite locally and in tests, chosen by `DATABASE_URL`.
- **Auth:** JWT (HS256) with argon2 password hashes. Every order query filters by owner.
- **PHI:** see "Privacy and logging" above.
- **Deployment:** [render.yaml](render.yaml) describes the web service and database; a push to `main` deploys.
  Secrets are Render environment variables. CI runs backend lint and tests (with a Postgres service), the
  frontend tests and build, and the Docker build.
- Layout: `frontend/src/` (web app), `backend/app/` (`main`, `auth`, `orders`, `extractor`, `validation`, `models`, `db`, `config`),
  `backend/tests/`, `backend/scripts/`, `backend/samples/`, `docs/`.

## Trade-offs and known limits

- **Checks trust the model's quote.** The code verifies that a value is in the quote the model gave, on a real
  page, with the right role. It cannot verify that the quote is really on that page, because scanned pages have
  no text layer. Production: run OCR and match quotes against it.
- **First and last name can't be told apart by code.** If the model swaps them, both words are still in the
  quote. The live checks are what cover this.
- **Labels are matched by text rules.** A quote is split into entries on `;`, `|`, new lines and wide gaps.
  Two people's fields run together with no separator go to review, not to a guess. The words that mark another
  person's birth date (guarantor, insured, subscriber, parent, guardian...) are a fixed list.
- **Synchronous extraction.** The request waits for the model (3 to 15 s here; the call times out at 60 s).
  Production: a queue and a status to poll.
- **Quotas count calls, not dollars.** The caps are exact under concurrency, but a long fax costs more than a
  short one. Production: a spend budget based on token usage.
- **Concurrent edits** to one order are serialized with a row lock on Postgres. SQLite ignores the lock, and the
  test suite runs on SQLite, so this is not covered by an automated test.
- **Dates are read month-first** (US documents). Day-first documents are sent to review, not converted.
- **Names are stored as printed** (`DELGADO`, not `Delgado`). No normalization.
- **No refusal fallback model.** If the model declines a document the upload answers `422`.
- **Frontend scope:** no deep links or paging past 50 orders; the token sits in `sessionStorage` (production:
  an httpOnly cookie). Its automated tests cover the API client only; the screens were checked in the browser.
  An edit typed while a save or confirm request is still in flight is lost when the response arrives (inputs
  stay editable during the request); accepted for this submission.
- **Not built:** token refresh or revocation, password reset, rate limits on register and login,
  database migrations (tables are created at startup), NPPES registry lookup of the NPI.

## What production would need

A BAA with the model vendor (or a self-hosted model); OCR-backed quote verification; an evaluation set of real
fax layouts with per-field accuracy tracked on every prompt or model change; async processing; Alembic
migrations; audit log of who viewed and changed each order; SSO and roles; rate limiting on register and login; a token-based spend
budget; encryption at rest with managed keys; infrastructure as code.

## How AI was used

All of it was built with AI agents, the way I normally work, in gated stages:

- **Claude Code** did intake, research, requirements and the plan (Claude Fable 5.2), then test cases, the
  build, the review fixes and the frontend (Claude Opus 5.5), and the final reviews (Fable 5.2).
- **Codex** reviewed each stage independently, thirteen reviews in all, and added edge-case tests of its own.
  Its reviews are in `docs/*-feedback.md`, and [docs/reviews/decisions.md](docs/reviews/decisions.md) records
  how every finding was handled, including the ones I changed or deferred and why.
- Stage documents: [requirements](docs/02-requirements.md), [research](docs/01-research.md),
  [plan](docs/03-plan.md), [test cases](docs/04-test-cases.md), [frontend](docs/06-frontend.md),
  [live acceptance results](docs/acceptance-results.md).
- The exported Claude Code session is in [agent-sessions/](agent-sessions/README.md), with a note on the few
  personal details removed from it. Codex's sessions are not exported; its output is the review files above.
- [AGENTS.md](AGENTS.md) has the commands and rules an agent needs to change this repo.

**Reuse:** I started from my own FastAPI + Docker starter (Dockerfile, CI workflow, `.gitattributes`, the
extractor interface and the fake-extractor test pattern). Everything specific to this task was written in the
3-hour window.
