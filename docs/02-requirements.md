# 02 Requirements

**PDF arrived:** Fri Dec 4, 2026, ~1:00 PM ET (saved to `instructions/` at 1:01 PM)
**Deadline:** **4:00 PM ET** (arrival + 3:00). Target submit by 3:50 PM.

> Stage 0 intake list below. Stage 2 turns it into numbered R1…Rn.

## Intake: what the PDF asks for

Task (p1, "Build a REST API in Python that does the following, plus whatever else you think a production-ready MVP needs"):
1. CRUD on an "Order", saved to a database.
2. Upload a PDF; extract patient first name, last name, DOB, and ordering provider name and NPI.
   Will be tested with unseen PDFs, "including scanned faxes and messy, multi-page documents".
3. Check extracted values before saving; "doesn't guess when a field is missing".
4. Authentication; "each user can only see their own orders".
5. Deployed somewhere publicly accessible.

Requirements (p2):
- **Hard gate:** deployed at a public endpoint with a working document upload endpoint (highlighted in the PDF).
- **Hard gate:** export the agent session(s) used and include them with the submission.
- API in Python; a frontend is optional and must be JS/TS.
- Any AI allowed. Commit as you go. Timebox 3 hours.

Deliverable (p2): email the public URL + repo link (or zip with `.git`) to mahum@genhealth.ai and mike@genhealth.ai.

## Open questions (for Maulik, not the company)
- Q1 Hosting: which platform do you have an account on (Render, Railway, Fly.io, Cloud Run, other)? Needed before the plan.
- Q2 OK to download the sample DME order PDF from the Google Drive link into `instructions/`?
- Q3 Repo access for reviewers: make `genhealth-take-home` public at submit, or add them as collaborators (GitHub usernames unknown), or send a zip with `.git`?
