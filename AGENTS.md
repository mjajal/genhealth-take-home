# AGENTS.md

DME order-intake REST API (FastAPI + SQLModel). Upload a faxed order PDF, Claude extracts five fields,
deterministic checks decide what is saved, each user sees only their own orders. Deployed on Render.

Read first: `docs/02-requirements.md` (the contract), `docs/03-plan.md` (design), `docs/04-test-cases.md`.

## Commands (run in `backend/`)

| Task | macOS / Linux | Windows PowerShell |
|---|---|---|
| venv | `python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt` | `py -3.11 -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt` |
| tests | `.venv/bin/python -m pytest -q` | `.venv\Scripts\python -m pytest -q` |
| lint | `.venv/bin/python -m ruff check .` | `.venv\Scripts\python -m ruff check .` |
| run API | `.venv/bin/python -m uvicorn app.main:app --reload` | `.venv\Scripts\python -m uvicorn app.main:app --reload` |

Everything (API + Postgres + built frontend), from the repo root: `docker compose up --build`, then
http://localhost:8000 (app) and http://localhost:8000/docs (API).

Frontend (in `frontend/`): `npm ci`, `npm run dev` (proxies to `API_URL`, default `http://127.0.0.1:8000`),
`npm test`, `npm run build`. The Docker build context is the repo root (`backend/Dockerfile` builds both).

## Rules

- Tests never call Claude: override the `get_extractor` dependency with a fake.
- The two quota concurrency tests need Postgres: set `TEST_DATABASE_URL` to a disposable database (CI does).
  Without it they are skipped.
- Evidence rules live in `backend/app/validation.py` only; every rule there has a test in `tests/test_validation.py`.
- Never log document text or patient/provider values. Log IDs, status codes, durations.
- LLM output is validated before it is stored; a value without support goes to review, never guessed.
- Every order query filters by `owner_id`; another user's order is a 404.
- Secrets only in env (`backend/.env`, gitignored; Render env vars). Ship `.env.example`.
- Pin dependencies with `==`. Keep `requirements.txt` (runtime) and `requirements-dev.txt` (tests, lint) apart.
- Paths with `pathlib`, UTF-8, LF line endings (`.gitattributes`). Must run on Windows, macOS, Linux.
- Small commits, one per green step.
