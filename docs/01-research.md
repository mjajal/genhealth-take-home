# 01 · Research

Scope: DME order API (FastAPI) with Order CRUD, PDF upload → Claude extraction (patient first/last name, DOB,
ordering provider name, NPI), per-user auth, deployed on Render (Docker). Synthetic data, handled as PHI.
Sources were read on 2026-12-04. Format per item: Question → Finding → Source → What we'll do.

## 1. Sending PDFs to Claude

- **Finding:** Send the PDF as a `document` content block (`source.type: "base64"`, `media_type: "application/pdf"`),
  placed *before* the text prompt. Limits: 128 MB per request on the first-party API, 600 pages per request
  (100 when the context window is under 1M; Sonnet 5.5 has 1M). Every page is converted to an image **and** its
  extractable text is sent alongside, so scanned/image-only faxes work through vision (no OCR step needed).
  Each page image costs at most 1,568 visual tokens. Dense PDFs can fill context before the page limit; the
  doc advises splitting large PDFs. HIPAA eligibility applies to PDFs sent **inline** (base64) via the Messages
  API, **not** via the Files API.
- **Source:** https://platform.claude.com/docs/en/build-with-claude/pdf-support
- **What we'll do:** One `messages.parse` call per upload with the whole PDF inline as base64 (whole document
  keeps cross-page context: on the sample all five values are on page 1, and page 2 names a different,
  referring physician; the model needs both to tell them apart). No Files API. Enforce our own caps,
  well under Claude's: **10 MB** and **50 pages** (count with `pypdf`; reject with 413/422 beyond that).
  Per-page splitting is a documented "production next" item, not MVP.

## 2. NPI validation

- **Finding:** NPI = 9 digits + 1 check digit (10 total), first digit 1 or 2. Check digit is Luhn mod-10
  ("double-add-double"), always computed as if prefixed by `80840`; without the prefix, add the constant
  **24** in step 2. CMS worked example: `123456789` → check digit 3 → `1234567893`.
  NPPES Registry API: `GET https://npiregistry.cms.hhs.gov/api/?version=2.1&number=<npi>` returned JSON
  (`{"result_count":0,"results":[]}`) with **no API key** when called today. A valid checksum only proves the
  number is well-formed, not that it is assigned.
- **Source:** CMS check-digit spec https://www.cms.gov/Regulations-and-Guidance/Administrative-Simplification/NationalProvIdentStand/Downloads/NPIcheckdigit.pdf ·
  API probe https://npiregistry.cms.hhs.gov/api/?version=2.1&number=1234567893 ·
  secondary explanation https://www.johndcook.com/blog/2024/06/26/npi-number/
- **What we'll do:** Pure-Python `is_valid_npi()` (regex `^[12]\d{9}$` + Luhn with prefix 80840), unit-tested
  with `1234567893` (valid) and `1234567890` (invalid). Invalid NPI from the LLM → field set to null, the value as read kept
  in the order's review notes, order flagged `needs_review`, never "corrected" (requirements A2). NPPES lookup is **skipped in MVP** (external call, latency, and
  synthetic NPIs will not exist in the registry anyway); described as production next.

## 3. "Don't guess" extraction

- **Finding:** Structured outputs (`client.messages.parse(..., output_format=PydanticModel)` →
  `resp.parsed_output`) constrain the reply to the schema; `anyOf`/nullable is supported, `minLength`/`maxLength`
  are stripped and checked client-side by the SDK. Limits that matter here: **max 16 union-typed (nullable)
  params** and 24 optional params per request. **Citations are incompatible** with structured outputs (400), so
  evidence must be a model-written quote. Refusal → `stop_reason: "refusal"` (HTTP 200); truncation →
  `"max_tokens"`; in both cases output may not match the schema. **No PHI in the JSON schema** (no names in
  enums/descriptions): schemas are cached outside HIPAA protections.
  DME context: the CMS Standard Written Order (SWO) elements are beneficiary name/MBI, item description,
  quantity, **treating practitioner name or NPI**, order date, practitioner signature. The claim uses the name
  and NPI of the practitioner on the order; a "referring" or PCP name elsewhere in a fax packet is not
  automatically the ordering one.
- **Source:** https://platform.claude.com/docs/en/build-with-claude/structured-outputs ·
  https://cms.gov/data-research/monitoring-programs/medicare-fee-service-compliance-programs/medical-review-and-education/dmepos-order-requirements ·
  https://cgsmedicare.com/jc/help/faqs/current/swo.html
- **What we'll do:** Schema per field: `value: str | None`, `evidence: str | None` (short verbatim quote),
  `page: int` (0 = unknown), `confidence: "high"|"medium"|"low"` → 5 fields × 2 nullables = 10 unions (under 16).
  Prompt: "return null if not explicitly present; never infer; the ordering provider is the one who signs/orders
  the item (SWO), not a referring or PCP name; ask for a short quote, not step-by-step reasoning" (reasoning
  requests can trigger a `reasoning_extraction` refusal). After parsing, our own Pydantic validation: DOB is a
  real past date, NPI passes Luhn, names non-empty. A value is accepted only with support (Codex #2): a non-empty
  quote that contains the value, and a page between 1 and the page count; the provider also needs the label
  printed next to the name, and a "referring" label alone is not accepted. Any null, low confidence, missing
  support or failed check → field null, order `needs_review`, never filled in. A refusal, `max_tokens`,
  timeout or API error is a different outcome (Codex #3): no order is created and the API returns a distinct
  error that says whether to retry.

## 4. Auth: each user sees only their own orders

- **Finding:** FastAPI's current tutorial uses **PyJWT** (`pip install pyjwt`) and **pwdlib with Argon2**
  (`pip install "pwdlib[argon2]"`, `PasswordHash.recommended()`), with `OAuth2PasswordBearer` + a `/token`
  endpoint taking `OAuth2PasswordRequestForm` and a `get_current_user` dependency that decodes `sub`. It does not
  use python-jose; passlib is only mentioned for legacy hashes. Also shows a dummy hash to keep timing constant
  when the user does not exist.
- **Source:** https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/
- **What we'll do:** `POST /auth/register`, `POST /auth/token` (OAuth2 password flow, HS256, 60 min expiry,
  `JWT_SECRET` from env). `Order.owner_id` FK; every query filters `owner_id == current_user.id`; another user's
  order returns **404** (not 403) so IDs don't leak existence. Swagger "Authorize" works out of the box, which
  helps reviewers. API keys rejected: no per-user signup story, and the PDF asks for users.

## 5. Render deployment (Docker)

- **Finding:** Free web service spins down after **15 min** idle; spin-up takes **about 1 minute**; 750 free
  instance hours/month per workspace. Filesystem is **ephemeral**: changes are lost on redeploy, restart **or
  spin-down**; free services cannot attach a persistent disk → **SQLite on free tier loses data**.
  Free Postgres: 1 GB, **expires 30 days after creation** (14-day grace, then deleted), one per workspace, no
  backups. Web services must bind `0.0.0.0`; default `PORT` is **10000** (Render injects `PORT`).
  Blueprint `render.yaml`: `runtime: docker`, `plan: free`, `dockerfilePath`, `healthCheckPath`,
  `envVars` with `fromDatabase: {name, property: connectionString}`, `sync: false` for secrets entered in the
  dashboard (never hardcoded), `generateValue: true` for random secrets. Env vars are passed as build args and
  as runtime env; don't reference secrets in the Dockerfile.
- **Source:** https://render.com/docs/free · https://render.com/docs/web-services · https://render.com/docs/blueprint-spec ·
  https://render.com/docs/docker
- **What we'll do:** One `render.yaml`: Docker web service (free) + free Postgres; `DATABASE_URL` from
  `fromDatabase`, `ANTHROPIC_API_KEY` with `sync: false`, `JWT_SECRET` with `generateValue: true`,
  `healthCheckPath: /health`. Dockerfile CMD: `uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}` (shell
  form so `$PORT` expands). App reads `DATABASE_URL` (SQLite default locally) and normalizes `postgres://` →
  `postgresql+psycopg://` if needed (verify at deploy). README notes the cold start and the 30-day DB expiry.

## 6. PHI / security basics

- **Finding:** OWASP upload: don't trust `Content-Type` (spoofable), check file signature, enforce size limits,
  generate server-side filenames, store outside webroot, require authz. OWASP logging: sensitive personal data,
  tokens and passwords should usually not be logged (remove/mask/hash). Light rate limiting: `slowapi`
  (`Limiter(key_func=get_remote_address)`, `@limiter.limit("10/minute")`); self-described alpha; behind
  Render's proxy the client IP needs forwarded headers.
- **Source:** https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html ·
  https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html · https://slowapi.readthedocs.io/en/latest/api/
- **What we'll do:** Upload checks: `.pdf` + content type `application/pdf` + first bytes `%PDF-` + 10 MB cap
  (read in chunks, stop past the cap) + pypdf opens it and page count ≤ 50. **Don't store raw PDFs** (ephemeral
  disk anyway, and less PHI at rest); store extracted fields, evidence snippets, filename hash/size, status.
  Logs carry order/user IDs and status only, never names, DOB, NPI or document text. Spend limit (Codex #4): no IP limiter. A per-user
  daily upload quota and a global daily cap across all users, both counted in the database and checked before
  the model call; over quota → 429 and no model call.

## 7. Testing

- **Finding:** `app.dependency_overrides[original_dep] = fake_dep`, reset with `app.dependency_overrides.clear()`.
  SQLModel test setup: `create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)`,
  `SQLModel.metadata.create_all(engine)`, a `session` fixture and a `client` fixture overriding `get_session`.
- **Source:** https://fastapi.tiangolo.com/advanced/testing-dependencies/ · https://sqlmodel.tiangolo.com/tutorial/fastapi/tests/
- **What we'll do:** Extractor behind a `get_extractor` dependency; tests inject a `FakeExtractor` returning
  canned results (complete, missing NPI, bad checksum, refusal) so no test calls Claude. In-memory SQLite per test.
  Auth tests: user B gets 404 on user A's order. Pure unit tests for `is_valid_npi` and DOB validation.
  A fake extractor can't show the real model reads the scan (Codex #1), so there is also a manual acceptance
  check through the deployed upload endpoint: the sample fax against the expected result in
  `02-requirements.md`, and a second synthetic fax with a different layout and a missing field.

## Decisions summary

1. Whole PDF inline as base64 in one `messages.parse` call (vision handles scans); no Files API (not HIPAA-eligible).
2. Upload caps: 10 MB, 50 pages, `%PDF-` magic bytes, content type; raw PDFs are not stored.
3. Per-field schema `{value|null, evidence|null, page, confidence}` (10 unions < 16 limit); no PHI in the schema.
4. Never guess: null + `needs_review` for a missing, low-confidence, unsupported or invalid value. A refused,
   truncated or failed extraction creates no order and returns a distinct error.
5. NPI: `^[12]\d{9}$` + Luhn with 80840 prefix (CMS); NPPES lookup is production-next, not MVP.
6. Ordering provider = treating practitioner who orders/signs the SWO, not referring/PCP names; stated in the prompt.
7. Auth: OAuth2 password flow + PyJWT (HS256) + pwdlib[argon2]; all queries filtered by `owner_id`; others' rows → 404.
8. Render: `render.yaml` with Docker free web service + free Postgres via `DATABASE_URL`; bind `0.0.0.0:$PORT`;
   SQLite only for local/tests (Render's disk is ephemeral). README flags cold start and 30-day DB expiry.
9. Logs hold IDs and statuses only. Spend limit: per-user daily quota + global daily cap, checked before the model call.
10. Tests: `dependency_overrides` with a fake extractor + in-memory SQLite (StaticPool); no LLM calls in tests.
