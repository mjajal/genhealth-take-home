# 02 Requirements

**PDF arrived:** Fri Dec 4, 2026, ~1:00 PM ET (saved to `instructions/` at 1:01 PM)
**Deadline:** **4:00 PM ET** (arrival + 3:00). Target submit by 3:50 PM.
**Host:** Render (decided by Maulik, ~1:05 PM). Workspace plan stays Hobby; see Q1 for the instance type.

## Summary

A Python REST API for a DME supplier: authenticated users upload a faxed order PDF, the API extracts five
fields with Claude, checks them, and saves an Order the user can then read, edit and delete. Only the owner
sees an order. It must be live on a public Render URL, and the agent sessions must ship with the submission.

## What the sample PDF shows (`instructions/DME Patient Demo Document CPAP.fax.pdf`)

- 4 pages: a Standard Written Order, a 2-page clinical summary, and **a blank 4th page**.
- **No text layer on any page** (pypdf extracts 0 characters). Text extraction alone gets nothing; the model must read the images.
- Two doctors: **Prescriber Arjun Raj D.P.M, NPI 9182734556** (signs the order) and **Referring Physician Gregory House MD** (clinical summary). The ordering provider is the prescriber.
- **The NPI 9182734556 fails the NPI check digit** (Luhn with the `80840` prefix; the CMS example 1234567893 passes the same code), and real NPIs start with 1 or 2. A correct system flags it instead of accepting it.
- DOB 12/05/1900 (age 124): a real date, but implausible. Signature date "2/30/24" does not exist. Visit date differs between pages (02/24/24 vs 02/12/24). The data is deliberately messy.

## Requirements

| ID | Requirement | PDF source | Priority |
|---|---|---|---|
| R1 | CRUD on an Order (create, list, get, update, delete), saved to a database | p1 Task 1: "Performs CRUD operations on an 'Order' and saves it to a database" | Must |
| R2 | Upload endpoint: accepts a PDF and creates an Order holding patient first name, last name, DOB, ordering provider name and NPI | p1 Task 2; p2 "with a working document upload endpoint" | Must |
| R3 | Extraction works on scanned faxes (image-only pages), multi-page and messy documents, including PDFs we have never seen | p1 Task 2: "including scanned faxes and messy, multi-page documents" | Must |
| R4 | The ordering provider is the one who prescribes/signs the order, not a referring physician named elsewhere | p1 Task 2 "ordering provider" + the sample's two doctors | Must |
| R5 | Extracted values are checked before saving: names non-empty; DOB a real calendar date, not in the future, stored as ISO `YYYY-MM-DD`; NPI 10 digits, starts with 1 or 2, valid check digit. A value that fails a check is not saved in its field (A2). A DOB that is valid but implausible (age > 120) is kept, with a warning, and the order goes to review | p1 Task 3: "Checks the extracted values before saving them"; p1 Background: "a wrong value means a denied claim or a delayed patient" | Must |
| R6 | No guessing: a field the document doesn't contain is stored as missing (null), never invented. The same applies when the document is unreadable for that field, gives two different values for it, or the date can't be read with certainty (A10). A value is accepted only with support: a quote from the document that contains the value, and a page number inside the document. A provider name is accepted only when the document gives that person the ordering role (a "referring physician" label is not enough), and an NPI only when the document ties it to the ordering provider. The date of birth must be the patient's own (not a guarantor's or insured's) and not another kind of date (visit, signature). Each value is tied to the label in its own part of the quote; when that can't be settled it goes to review. Nothing is saved from a document that contains no order: the Order has five empty fields and a `not_an_order` reason, and the patient details the model read are discarded. Any missing, unsupported or invalid field puts the order in a `needs_review` status with the reasons listed | p1 Task 3: "doesn't guess when a field is missing" | Must |
| R7 | Every order and upload endpoint requires authentication (401 without valid credentials) | p1 Task 4: "Requires authentication" | Must |
| R8 | A user sees and changes only their own orders; another user's order answers 404 | p1 Task 4: "each user can only see their own orders" | Must |
| R9 | Deployed on a public Render URL, upload endpoint working there | p1 Task 5; p2 (highlighted): "If there is no public solution, your application will not be considered" | Must |
| R10 | API in Python; a frontend, if any, in JS/TS | p2 | Must |
| R11 | Production-ready MVP basics: health check, OpenAPI docs, upload limits (PDF only, size and page cap; corrupt or password-protected PDFs get a clear 4xx), clear errors and a timeout when the LLM fails (no unhandled 500s), hashed passwords, no PHI in logs, automated tests, CI, Docker, README | p1: "plus whatever else you think a production-ready MVP needs" | Should |
| R12 | Agent session(s) exported and included with the submission | p2: "If they are missing, your application will not be considered" | Must |
| R13 | Commit as you go; history is readable | p2 | Must |
| R14 | The repo is easy to change with an AI agent: `AGENTS.md` with commands and rules, tests that run in one command, small clear modules | p1: "Build this the way you would on a team like ours" and the 90-minute pair session "where we make a small change to your project together, using AI" | Should |
| R15 | The public upload endpoint can't be used to run up the LLM bill: a daily cap of 20 extractions per user and 100 across all users per UTC day (open registration means one person can make many accounts), reserved atomically before the model is called, so concurrent uploads can't exceed a cap. A call that then fails still counts; uploads rejected before the model don't. Over the limit: 429 and no model call | p1 "production-ready MVP" + p1 Task 5 (public) | Should |
| R16 | A reviewer can try the live API in about a minute: README gives the public URL and the exact steps (register, get a token, upload a PDF), and the upload answers within Render's request timeout | p1 Task 2: "we will test it with PDFs you have never seen"; p2 "working document upload endpoint" | Must |
| R17 | A failed extraction is not the same as a missing field. When the model refuses, its reply is cut off, it times out or the API errors, no order is created and the API returns a distinct error that says whether to retry (502 retryable for a timeout, upstream error or cut-off reply; 422 not retryable for a refusal; 503 not retryable when our own API key or model setting is wrong) | p1 Task 3 "doesn't guess" + "production-ready MVP" | Must |
| R18 | Upload checks run before the model call and before any order is created: not a PDF (type and `%PDF-` signature), over the size or page cap, password-protected or unparseable files are rejected with a 4xx | p1 "production-ready MVP"; p2 "working document upload endpoint" | Must |

## Deliverables

- Public Render URL: the web app at `/`, and the API with `/docs` for trying it.
- Repo link or zip with `.git` (README, code, tests, `docs/`, exported agent sessions).
- Email both to mahum@genhealth.ai and mike@genhealth.ai (Maulik sends it).

Submission is rejected outright if either is missing: the public URL with a working upload (R9, R16), or the
exported agent sessions (R12).

## Constraints

- Time: 3 hours, ends 4:00 PM ET.
- Stack: Python API (FastAPI + SQLModel planned); frontend optional, JS/TS only.
- AI: any AI allowed, sessions must be exported.
- Host: Render. Secrets (`ANTHROPIC_API_KEY`, JWT secret) as Render env vars, never in the repo.

## Assumptions

- A1 Users self-register (`POST /auth/register`) and log in for a bearer token, so reviewers can create their own accounts.
- A2 The order's five fields only ever hold values that passed the checks. A value that fails (e.g. the sample's NPI) leaves its field null; what the document said is kept in the order's review notes (field, value as read, reason, source snippet and page), and the order is `needs_review`. The system never "corrects" a value. The user fixes it with an update, which is re-checked. Checks have two outcomes: **invalid** (field cleared, as above) and **warning** (value kept, order still `needs_review`); the warnings are a DOB with age > 120 (stays until the DOB changes, whoever entered it) a medium-confidence extracted value, and a DOB whose month-first reading the document doesn't confirm (A10); the last two are cleared when a person sets the field. What the model read is kept unchanged after corrections, so the original observation stays inspectable.
- A3 Updates through CRUD run the same checks as extraction.
- A4 The raw PDF is not stored (less PHI at rest; the framework's temp file for an upload in progress is deleted when the request ends); the order keeps the file name, page count and a SHA-256 hash. For each field we also keep the source snippet and page it came from, so a reviewer can verify it.
- A5 The data is synthetic but handled as PHI: no document text or patient fields in logs.
- A6 Database: Render Postgres in production, SQLite locally and in tests, chosen by `DATABASE_URL`.
- A7 The reviewer's interface is the web app at `/` (added later, see Q2 and `06-frontend.md`) and Swagger UI at `/docs`.
- A8 An Order is: the five fields (each nullable), a status (`needs_review` or `ready`), review notes, source
  document info (A4), owner, created/updated times. The PDF doesn't define it; nothing else is added.
- A9 An upload creates and saves an Order and returns it (the PDF says "before saving them"). Orders can also be
  created by hand through CRUD without a PDF.
- A10 Numeric dates are read month-first (MM/DD/YYYY), and the document has to back that up. A DOB is saved
  with no flag when it can only be read one way (a number over 12, a month name, ISO) or when another date in
  the same document settles month-first order (the sample's `02/24/24` does). When nothing settles it (e.g. a
  lone `04/05/1980`), the month-first reading is saved **with a warning** and the order goes to review, so the
  date is never silently reversed. A DOB is not saved (null, with a note) when the year has two digits, when
  the document's own dates show day-first order, or when the model's date doesn't match the date as printed.
- A11 A PDF that passes the upload checks (R18) but is blank or isn't an order still produces an Order with all
  fields missing and `needs_review`, not an error.

## Whose decision

GenHealth requires: the five tasks, public authenticated upload, owner-only access, Python, session export,
commits, the 3-hour limit. These are ours and can change: Render; self-registration (A1); 404 for another
user's order (R8); the age-120 warning (R5); month-first dates (A10); the size and page caps (R18); the quota
numbers (R15); the error codes in R17; the one-minute walkthrough (R16); not storing PDFs (A4).

## Acceptance check on the sample fax (manual, against the deployed URL)

Automated tests use a fake extractor, so they can't show the real model reads a scan. Before submitting, upload
`instructions/DME Patient Demo Document CPAP.fax.pdf` to the live endpoint and compare:

| Field | Expected |
|---|---|
| Patient first / last name | `Marie` / `Curie` (page 1) |
| DOB | `1900-12-05`, kept, with an age warning (page 1 reads `12/05/1900`) |
| Ordering provider | `Arjun Raj D.P.M` from the prescriber block on page 1 (punctuation may differ). Not Gregory House, the referring physician on page 2 |
| NPI | null; review notes hold `9182734556` as read, with "fails NPI check digit" |
| Order | `needs_review`; `GET` as the owner returns the same fields and notes as the upload response; another user gets 404 |

Then repeat with a second synthetic fax in a different layout with one field missing: that field is null with
a "not found" note, and nothing is invented. Read each quote against the fax: the quotes are written by the model.

## Risks to check in the plan

- Exported agent sessions are verbatim. They include this project's private instructions and anything printed
  in the session. So: never print the API key or `.env` contents, read the export before sending, and don't put
  the sessions in a public repo without reading them first (ties Q3 and Q4 together).
- Extraction time on a long scanned PDF vs Render's request timeout: measure on the sample after the first deploy.
- The 3-hour window is "consecutive": the email goes out by 4:00 PM ET even if something is unfinished.

## Open questions (for Maulik)

- Q1 Render instance type: **decided** (Maulik, ~2:50 PM): `render.yaml` sets the web service to `starter`
  (no idle sleep); the database stays `free` (expires 30 days after creation, `01-research.md` §5). Whether
  Render has applied the plan change is checked in its dashboard, not from the repo.
- Q2 Frontend: **decided** (Maulik, ~2:20 PM): a small React + TypeScript app at the same URL; plan and checks in `06-frontend.md`.
- Q3 Reviewer access: make the repo public at submit, or send a zip with `.git`? Decide at stage 8.
- Q4 Session export: default is this Claude Code session plus any Codex review sessions, exported to
  `agent-sessions/` at stage 8. Not yet confirmed.

## Out of scope

Extracting other fields (diagnoses, HCPCS codes, items, insurance); orgs, roles or sharing between users;
password reset and email verification; storing PDFs; background queue for extraction (synchronous is enough
for an MVP; noted as a production next step); live NPPES registry lookup (stretch, only if all Musts pass).
