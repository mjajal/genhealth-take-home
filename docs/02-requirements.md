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
| R5 | Extracted values are checked before saving: names non-empty; DOB a real calendar date, not in the future, stored as ISO `YYYY-MM-DD` (flag for review if age > 120); NPI 10 digits, starts with 1 or 2, valid check digit | p1 Task 3: "Checks the extracted values before saving them"; p1 Background: "a wrong value means a denied claim or a delayed patient" | Must |
| R6 | No guessing: a field the document doesn't contain is stored as missing (null), never invented. The same applies when the document is unreadable for that field, gives two different values for it, or the date is ambiguous. Any missing or invalid field puts the order in a `needs_review` status with the reasons listed | p1 Task 3: "doesn't guess when a field is missing" | Must |
| R7 | Every order and upload endpoint requires authentication (401 without valid credentials) | p1 Task 4: "Requires authentication" | Must |
| R8 | A user sees and changes only their own orders; another user's order answers 404 | p1 Task 4: "each user can only see their own orders" | Must |
| R9 | Deployed on a public Render URL, upload endpoint working there | p1 Task 5; p2 (highlighted): "If there is no public solution, your application will not be considered" | Must |
| R10 | API in Python; a frontend, if any, in JS/TS | p2 | Must |
| R11 | Production-ready MVP basics: health check, OpenAPI docs, upload limits (PDF only, size and page cap; corrupt or password-protected PDFs get a clear 4xx), clear errors and a timeout when the LLM fails (no unhandled 500s), hashed passwords, no PHI in logs, automated tests, CI, Docker, README | p1: "plus whatever else you think a production-ready MVP needs" | Should |
| R12 | Agent session(s) exported and included with the submission | p2: "If they are missing, your application will not be considered" | Must |
| R13 | Commit as you go; history is readable | p2 | Must |
| R14 | The repo is easy to change with an AI agent: `AGENTS.md` with commands and rules, tests that run in one command, small clear modules | p1: "Build this the way you would on a team like ours" and the 90-minute pair session "where we make a small change to your project together, using AI" | Should |
| R15 | The public upload endpoint can't be used to run up the LLM bill: registration is open, so cap uploads per user (simple rate or daily limit) | p1 "production-ready MVP" + p1 Task 5 (public) | Should |
| R16 | A reviewer can try the live API in about a minute: README gives the public URL and the exact steps (register, get a token, upload a PDF), and the upload answers within Render's request timeout | p1 Task 2: "we will test it with PDFs you have never seen"; p2 "working document upload endpoint" | Must |

## Deliverables

- Public Render URL (API, with `/docs` for trying it).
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
- A2 The order's five fields only ever hold values that passed the checks. A value that fails (e.g. the sample's NPI) leaves its field null; what the document said is kept in the order's review notes (field, value as read, reason, source snippet and page), and the order is `needs_review`. The system never "corrects" a value. The user fixes it with an update, which is re-checked.
- A3 Updates through CRUD run the same checks as extraction.
- A4 The raw PDF is not stored (less PHI at rest); the order keeps the file name, page count and a SHA-256 hash. For each field we also keep the source snippet and page it came from, so a reviewer can verify it.
- A5 The data is synthetic but handled as PHI: no document text or patient fields in logs.
- A6 Database: Render Postgres in production, SQLite locally and in tests, chosen by `DATABASE_URL`.
- A7 Swagger UI at `/docs` is the reviewer's interface. A frontend is optional (see Q2).
- A8 An Order is: the five fields (each nullable), a status (`needs_review` or `ready`), review notes, source
  document info (A4), owner, created/updated times. The PDF doesn't define it; nothing else is added.
- A9 An upload creates and saves an Order and returns it (the PDF says "before saving them"). Orders can also be
  created by hand through CRUD without a PDF.
- A10 Dates are read in US order (MM/DD/YYYY), as on the sample. A date that could be read two ways with no
  other clue (e.g. a two-digit year) is not saved; it goes to review notes.
- A11 A PDF that isn't an order, or is blank, still produces an Order with all fields missing and `needs_review`,
  not an error. Only files that aren't valid PDFs are rejected.

## Risks to check in the plan

- Exported agent sessions are verbatim. They include this project's private instructions and anything printed
  in the session. So: never print the API key or `.env` contents, read the export before sending, and don't put
  the sessions in a public repo without reading them first (ties Q3 and Q4 together).
- Extraction time on a long scanned PDF vs Render's request timeout: measure on the sample after the first deploy.
- The 3-hour window is "consecutive": the email goes out by 4:00 PM ET even if something is unfinished.

## Open questions (for Maulik)

- Q1 Render instance type (account is on the Hobby workspace plan; Maulik is OK paying if needed). A free web
  service sleeps after 15 min idle and takes ~1 min to wake; free Postgres expires 30 days after creation
  (sources in `01-research.md` §5). Recommended: deploy on free first to prove the pipeline, then switch the web
  service to Starter before submitting so reviewers never hit a cold start. Maulik to confirm.
- Q2 Frontend: default is API + Swagger only; a tiny React page only if time is left at ~3:15. Not yet confirmed.
- Q3 Reviewer access: make the repo public at submit, or send a zip with `.git`? Decide at stage 8.
- Q4 Session export: default is this Claude Code session plus any Codex review sessions, exported to
  `agent-sessions/` at stage 8. Not yet confirmed.

## Out of scope

Extracting other fields (diagnoses, HCPCS codes, items, insurance); orgs, roles or sharing between users;
password reset and email verification; storing PDFs; background queue for extraction (synchronous is enough
for an MVP; noted as a production next step); live NPPES registry lookup (stretch, only if all Musts pass).
