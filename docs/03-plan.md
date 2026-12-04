# 03 Plan

> **Changed after this plan was written** (details in `reviews/decisions.md`): a small React frontend was added
> and is served by FastAPI at `/` (`06-frontend.md`), so the Docker build context is the repo root and the image
> has a Node build stage; the daily caps are 20 per user and 100 global and are enforced atomically with a
> Postgres advisory lock; the evidence rules grew (whole-name and whole-number matches, each value tied to the
> label in its own part of the quote, guarantor dates, undecided "or" roles); upload is a plain `def` handler;
> `/health` reports the deployed commit. The sections below are the plan as reviewed at Gate B.

Deadline 4:00 PM ET. Requirements: `02-requirements.md` (R1–R18). Sources for choices: `01-research.md`.
Started from my own FastAPI + Docker starter (`take-home-demo`): Dockerfile, CI, `.gitattributes`, the
extractor interface and the fake-extractor test pattern are reused; everything else is new.

## Architecture

```
client (curl / Swagger at /docs)
   │  HTTPS, Bearer JWT
   ▼
FastAPI app (one Docker image, Render web service)
   ├─ auth      register, token, current user
   ├─ orders    CRUD, always filtered by owner
   ├─ upload    file checks → quota → extractor → field checks → save
   ├─ extractor interface; ClaudeExtractor sends the whole PDF inline to Claude (vision reads scans)
   └─ validation  pure functions: NPI, DOB, names, source support
   ▼
Postgres (Render) in production · SQLite locally and in tests (`DATABASE_URL`)
```

No frontend (R10 makes it optional). No queue: extraction is synchronous inside the request.

## Data model (SQLModel)

| Table | Columns |
|---|---|
| `user` | `id` UUID, `email` unique (lower-cased), `password_hash`, `created_at` |
| `order` | `id` UUID, `owner_id` FK, `patient_first_name`, `patient_last_name`, `patient_dob` (date), `provider_name`, `provider_npi` (all five nullable), `status` (`needs_review` \| `ready`), `issues` JSON, `extraction` JSON, `field_origins` JSON, `source_filename`, `source_sha256`, `source_pages` (null for hand-made orders), `created_at`, `updated_at` |
| `upload_attempt` | `id`, `user_id`, `created_at` (one row per model call; used only for quotas, R15) |

- `extraction`: what the model read, per field `{value_as_read, quote, page, confidence, outcome}`, where
  `outcome` is `accepted` or the rejection code, plus the document-level answers `is_order`, `date_order`,
  `provider_role`, `npi_role` (so warnings such as `assumed_month_first` can be recomputed later from stored
  data). Written once at upload and never changed, so the original observation (including a rejected value's
  quote and page) stays inspectable after corrections. Null for hand-made orders. For a non-order
  (`is_order` false) the per-field observations are discarded: only `is_order` is kept.
- `field_origins`: per field `extracted`, `manual` or null (empty).
- `issues`: the active problems, a list of `{field, code, message}`, **recomputed on every write** by one
  function from the current values, the origins and `extraction`. An empty field carries its rejection code
  (or `missing`); a manual value resolves that field's extraction issue. Warnings come from the values:
  `implausible_age` stays for as long as the DOB is more than 120 years ago, whoever entered it;
  `medium_confidence` and `assumed_month_first` apply only while the value's origin is `extracted`.
- Codes: `missing`, `not_found`, `not_an_order`, `low_confidence`, `no_source`, `source_mismatch`,
  `conflicting_values`, `not_ordering_provider`, `invalid_npi`, `invalid_date`, `ambiguous_date`,
  `invalid_name`; warnings `implausible_age`, `medium_confidence`, `assumed_month_first`.
- `status` is never set by the client. It is `ready` only when all five fields are set and `issues` is empty.
- Tables are created at startup (`create_all`). No migrations in the MVP (production next: Alembic).

## API

| Method and path | Auth | Does | Errors |
|---|---|---|---|
| `GET /health` | no | liveness plus `SELECT 1` on the database; used by Render and Docker | 503 if the database is down |
| `POST /auth/register` | no | `{email, password}` (password ≥ 8) → 201 | 409 duplicate, 422 |
| `POST /auth/token` | no | OAuth2 password form → `{access_token, token_type}` (so Swagger "Authorize" works) | 401 |
| `POST /orders` | yes | create by hand (any of the five fields) → 201 | 422 invalid value |
| `GET /orders` | yes | own orders; `status`, `limit` (≤ 100), `offset` | |
| `GET /orders/{id}` | yes | one own order | 404 |
| `PATCH /orders/{id}` | yes | change any of the five fields | 404, 422 |
| `DELETE /orders/{id}` | yes | → 204 | 404 |
| `POST /orders/upload` | yes | multipart `file` (PDF) → 201 with the saved order | 413, 415, 422, 429, 502, 503 |

- Every order query has `owner_id == current_user.id`; someone else's order is a 404 (R8).
- Hand-entered values (POST, PATCH) go through the same check functions. An invalid value is a 422 (the caller
  can fix it now); it is not silently nulled. PATCH: a field left out is unchanged, an explicit `null` empties
  it, and a field that is set becomes `manual`. Then `issues` and status are recomputed (above).
- Errors are JSON `{"detail": {"code", "message", "retryable"}}` for upload failures.

## Upload flow (R2, R3, R17, R18, R15)

1. A small middleware checks `Content-Length` on `POST /orders/upload` before the body is read: over 11 MB
   (10 MB + multipart overhead) → 413, missing → 411. The handler then reads at most 10 MB + 1 byte; more → 413.
2. Content type must be `application/pdf` or `application/octet-stream` → else 415. First bytes `%PDF-` → else 415.
3. `pypdf` opens it: unparseable → 422 `unreadable_pdf`; encrypted → 422 `password_protected`; pages > 50 → 413.
4. Quota: the caps count model calls (one per upload, because SDK retries are off). Today's `upload_attempt`
   rows for this user ≥ 20, or for everyone ≥ 200 → 429, no model call. Else insert a row and commit it before
   the model call.
5. `extractor.extract(pdf_bytes)` → `Extraction`. On failure no order is created:
   timeout, connection error, upstream 429/5xx or cut-off reply → 502 `extraction_failed`, retryable;
   refusal → 422 `extraction_refused`, not retryable; missing or rejected API key, unknown model or a request
   the API rejects (our configuration) → 503 `extraction_unavailable`, not retryable.
6. `accept(extraction, page_count)` → five clean values + notes (rules below).
7. Save the order, log `order_id`, `user_id`, status, duration (no PHI), return 201.

Steps 1–4 all run before the model is called (R18).

## LLM design

- **Call:** `client.messages.parse(model=CLAUDE_MODEL, max_tokens=16000, system=PROMPT, messages=[document block
  (base64 PDF) + short text], output_format=Extraction)`. Whole PDF in one call, inline (not the Files API).
  Model-call timeout `LLM_TIMEOUT_S` (60 s; confirmed after timing the sample in the spike) and
  `max_retries=0`, so one upload is one model call. This bounds the model call only, not the whole request
  (upload parsing, PDF checks and the database write come on top). There is no hard end-to-end deadline; the
  upload logs its total elapsed time, and the acceptance check records it on the live URL. Model `claude-sonnet-5-5` from env. Load the `claude-api` skill first.
- **Schema** (no PHI in it; 11 nullable unions, limit 16):
  `F = {value: str|None, quote: str|None, page: int, confidence: high|medium|low}`;
  `Extraction = {is_order: bool, patient_first_name: F, patient_last_name: F, patient_dob: F (value as
  YYYY-MM-DD, quote as printed), provider_name: F, provider_npi: F,
  provider_role: ordering|referring|other|unknown, npi_role: ordering|referring|other|unknown,
  provider_label: str|None, conflicts: list[field name], date_order: month_first|day_first|unknown}`.
- **Prompt (system):** extract only what is printed; null when absent or unreadable, never infer; the ordering
  provider is the practitioner who prescribes and signs the order, not a referring physician or reviewer;
  `is_order` is true only when the document contains an order or prescription for equipment or supplies (a
  visit summary alone is not one); `provider_role` is the role the document gives the named provider;
  `npi_role` is the role of the person the NPI is printed for, `ordering` only when the NPI sits in the
  ordering provider's own labeled block and `unknown` when unclear;
  `provider_label` is the label printed next to that name; quote is the exact text with the value; page is
  1-based; list a field in `conflicts` if the document shows two different values for it; set
  `date_order` from the document's own dates: `month_first` or `day_first` only when some date in it has a
  number over 12 that settles it, otherwise `unknown`; no reasoning text.
- **`accept()` rules, per field, in order** (first hit wins; the field becomes null and a note is added, with
  the value as read):
  0. `is_order` false → all five `not_an_order`, and what was read is discarded (not stored anywhere) ·
  1. value null → `not_found` · 2. confidence low → `low_confidence` · 3. quote empty or page outside
  1..page_count → `no_source` · 4. value not found in its quote (compared lower-cased, letters and digits
  only; for DOB the date in the quote, read month-first, must equal the value) → `source_mismatch` ·
  5. field listed in `conflicts` → `conflicting_values` · 6. provider name when `provider_role` is not
  `ordering`, NPI when `npi_role` is not `ordering` (each judged on its own) → `not_ordering_provider` · 7. format check: `invalid_name`, `invalid_date` (not a real date, in the
  future), `ambiguous_date` (two-digit year, or `date_order` is `day_first`), `invalid_npi` (not `^[12]\d{9}$` or
  bad check digit).
  Warnings keep the value: `implausible_age` (> 120), `medium_confidence`, and `assumed_month_first` (a
  numeric DOB whose first two numbers are both 12 or less and differ, e.g. `04/05/1980`, when `date_order` is
  `unknown`: it is read month-first, saved, and flagged so a person confirms it).
- **Retries:** none, ours or the SDK's; the caller retries a 502. A wrong answer is not retried into shape; it
  goes to review.
- **Interface:** `Extractor.extract(pdf: bytes) -> Extraction`, raising `ExtractionFailed(code, retryable)`.
  `get_extractor` is a FastAPI dependency; tests override it with a fake. No test calls Claude.

## Auth and security

- PyJWT (HS256, 60 min) + `pwdlib[argon2]`, the current FastAPI-docs pattern. `JWT_SECRET` from env; if unset,
  a random one is generated at startup (dev only: tokens die on restart). Same 401 for unknown user and bad password.
- PHI: logs carry IDs, status codes and durations only. Raw PDFs are never stored: not in the database and not in any file
  we write. During a request the framework may spool an upload over 1 MB to a temp file, which it deletes when
  the request ends; we accept that.
  The Claude call is the only place document content leaves the service (production: under a BAA).
- Secrets only in env: `.env` (gitignored) locally, Render env vars in production. `.env.example` committed.
- Never print the API key or `.env` in the agent session (the session is exported with the submission).

## Config (env)

`DATABASE_URL` (default `sqlite:///./orders.db`; `postgres://` is rewritten to `postgresql+psycopg://`),
`JWT_SECRET`, `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `MAX_UPLOAD_MB=10`, `MAX_PAGES=50`,
`USER_DAILY_UPLOADS=20`, `GLOBAL_DAILY_UPLOADS=100`, `LLM_TIMEOUT_S=60`, `PORT` (Render sets it).

## File layout

```
take-home/
  README.md  AGENTS.md  CLAUDE.md (@AGENTS.md)  render.yaml  docker-compose.yml  .gitattributes  .gitignore
  .github/workflows/ci.yml          ruff + pytest
  backend/
    Dockerfile  .dockerignore  .env.example  requirements.txt (pinned ==)
    app/  main.py  config.py  db.py  models.py  auth.py  orders.py  extractor.py  validation.py
    tests/  conftest.py  test_validation.py  test_auth.py  test_orders.py  test_upload.py
    scripts/acceptance.py           registers a user on a base URL, uploads a PDF, compares to expected JSON
    samples/                         synthetic second fax + expected results
  docs/  instructions/  agent-sessions/
```

`docker-compose.yml`: `backend` + `postgres:17-alpine` (healthcheck), same as production. Native run uses SQLite.

## Deployment (Render)

`render.yaml` blueprint: Docker web service (`dockerfilePath: ./backend/Dockerfile`, `dockerContext: ./backend`,
`healthCheckPath: /health`, auto-deploy on push to `main`), free Postgres wired in as `DATABASE_URL`,
`JWT_SECRET` with `generateValue: true`, `ANTHROPIC_API_KEY` with `sync: false`.
Dockerfile runs `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}` as user 10001.

Maulik's steps (once, ~5 min): Render dashboard → New → Blueprint → connect the GitHub repo → paste
`ANTHROPIC_API_KEY`. Whether to switch the web service to Starter before submitting is Maulik's call (Q1);
the final acceptance check runs on whichever instance reviewers will hit.

The early deploy is a liveness check; `/health` runs `SELECT 1`, so it also proves the Postgres connection
string and driver. Once auth exists, registering a user on the live URL proves a real write and read.

**The first deploy happens right after the skeleton, not at the end** (R9 is a hard gate).

## Build order

| When | Step | Done when |
|---|---|---|
| 1:35–1:45 | Stage 4: `04-test-cases.md` (Opus 5.5) → Gate B: Codex reviews plan + tests together | file committed |
| 1:45–2:00 | Skeleton: Dockerfile, compose, CI, `render.yaml`, `/health`, one test, `AGENTS.md`; push; **first Render deploy** | `/health` answers on the public URL |
| 2:00–2:10 | Spike: `ClaudeExtractor` on the sample fax with the real key; time it | five fields come back as expected, in under ~60 s |
| 2:10–2:25 | `validation.py` + `accept()` with unit tests | tests green |
| 2:25–2:40 | models, db, auth + tests | tests green |
| 2:40–2:55 | orders CRUD, owner scoping + tests. Gate C: Codex code review runs alongside | tests green |
| 2:55–3:10 | upload endpoint, quotas, failure mapping + tests | tests green, compose up works |
| 3:10–3:20 | Deploy; run `acceptance.py` against the live URL: sample fax and second fax, read-back as the owner, a second user's 404 | expected results match |
| 3:20–3:35 | Stage 6 (Fable 5.2): final review, fixes; second synthetic fax check | Gate D |
| 3:35–3:48 | README, session export (read it for secrets), fresh-clone check; confirm the repo or zip holds `agent-sessions/` and the full history | |
| 3:50 | Maulik sends the email | |

## Cut list (in this order, said out loud in the README)

1. List filters and paging.
2. CI workflow.
3. Quotas R15 (Should).
4. Postgres in Compose (Compose falls back to SQLite; Render still uses Postgres).
5. Second synthetic fax, last resort only (the sample-fax acceptance check always stays).

Never cut: R1–R9, R12, R16–R18, the live deploy and its acceptance check.

## Known limits (go in the README)

- PATCH serializes edits with a row lock (`SELECT ... FOR UPDATE`) on Postgres; SQLite (local only) ignores it,
  and the automated tests can't show it.
- Synchronous extraction: a slow model call holds the request (in a worker thread, so other requests are served). Production: queue + status polling.
- The source quote is written by the model; the check that the value appears in its own quote catches
  inconsistency, not a quote the model invented. Production: OCR text layer to verify quotes against.
- DOB quotes are parsed in numeric, ISO and "Month D, YYYY" forms only; anything else goes to review.
- Daily quotas (20 per user, 100 global, per UTC day) are enforced atomically with a Postgres advisory lock
  (updated after the plan; see README "Quota rules"). They count calls, not dollars.
- The order check, the provider role and the NPI's link to the provider are the model's own statements; the
  code only enforces them. The live acceptance check is what tests them. No NPPES registry lookup. No migrations. No token refresh or revocation.
