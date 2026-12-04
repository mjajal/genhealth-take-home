# 06 Frontend: requirements and plan

Written Fri Dec 4, 2:15 PM ET. Deadline is still **4:00 PM ET** (`02-requirements.md`). Nothing here is built yet.

This answers Q2 in `02-requirements.md`: yes, a small frontend. The PDF makes it optional ("A frontend, if
you build one, must use JavaScript or TypeScript", p2), so it is a **Should**, and it must never put the
passing API or the live deploy (R9) at risk.

## Summary

A single-page React + TypeScript app, served by the same FastAPI service at the same public URL. A reviewer
opens the URL, registers, drops in a faxed order PDF and sees the five extracted fields, what was flagged and
why, and the quote and page each value came from. They can correct a field, and the order turns `ready` when
the server's checks pass. It uses only the API that already exists; no backend endpoint changes.

**Why build it:** the API's best feature (it doesn't guess, and shows its evidence) is hard to see in Swagger
JSON. A review screen shows it in ten seconds.

## Requirements

| ID | Requirement | Backend it uses | Priority |
|---|---|---|---|
| F1 | Register and sign in with email and password; sign out | `POST /auth/register`, `POST /auth/token` (R7) | Must |
| F2 | Any 401 (expired or missing token) returns the user to sign-in with a short message | all (R7) | Must |
| F3 | Upload a PDF: file picker, PDF only, 10 MB checked in the browser before sending (the server stays the authority). A busy state says the fax is being read and can take up to a minute; the button is disabled meanwhile. On success the new order opens | `POST /orders/upload` (R2, R18) | Must |
| F4 | Upload errors show the server's message. "Try again" appears only when `retryable` is true (502, 429); not for 413, 415, 422, 503 | R15, R17, R18 | Must |
| F5 | Orders list, newest first: patient name, DOB, provider, NPI, status, created time. An empty state for a new user | `GET /orders` (R1, R8) | Must |
| F6 | Order review screen: each of the five fields with its value, where it came from (extracted, entered by hand, empty), its issue message if any, and the evidence: quote, page, value as read, confidence | `GET /orders/{id}`: `issues`, `field_origins`, `extraction.fields` (R5, R6) | Must |
| F7 | Edit fields and save. Only changed fields are sent; an emptied input sends `null`. A 422 shows the server's message beside the field named in `detail.field`. The screen redraws from the response, so status and issues are always the server's | `PATCH /orders/{id}` (R1, A3) | Must |
| F8 | Delete an order, after a confirm | `DELETE /orders/{id}` (R1) | Must |
| F9 | Create an order by hand (same form as edit, empty) | `POST /orders` (R1, A9) | Should |
| F10 | Filter the list by status: all, needs review, ready | `GET /orders?status=` | Should |
| F11 | No patient or provider values in `console.log`, in the URL or in `localStorage`. The token lives in `sessionStorage` only | A5 | Must |
| F12 | Usable by keyboard, every input has a label, visible focus, status shown by text as well as colour, AA contrast | "production-ready MVP" | Must |
| F13 | TypeScript only; `npm run build` is clean (`tsc` + Vite); dependencies pinned with a committed `package-lock.json` | R10 | Must |
| F14 | Same public URL: `/` is the app, and `/docs`, `/health`, `/auth/*`, `/orders/*` behave exactly as before | R9, R16 | Must |

Out of scope: a router and deep links, paging beyond the first 50 orders, drag-and-drop, showing the PDF
(the server doesn't keep it, A4), dark mode, password reset, token refresh, a component library, mobile
polish beyond "doesn't break".

## Design: the GenHealth look

Values read from the computed styles on https://genhealth.ai/ on Dec 4.

| Token | Value | Used for |
|---|---|---|
| `--primary` | `#0d3f8a` | buttons, links, eyebrow labels, the sign-in band |
| `--ink` | `#0b0d10` | text |
| `--muted` | `#6b6f75` | secondary text, table headers |
| `--page` | `#eceaed` | page background |
| `--panel` | `#e8ecf3` | table header, evidence boxes |
| `--card` | `#ffffff` | cards |
| `--border` | `#c4c4db` | card and input borders, 1px |
| `--ok` / `--ok-bg` | `#2e7d32` / `rgba(174,252,153,.18)` | "Ready" chip |
| `--warn-bg` | `#ffd166` (tinted) | "Needs review" chip, warnings |
| `--danger` | `#c9192e` | errors, delete |
| Heading font | `Marcellus, Georgia, serif` | page titles only |
| Body font | `Lexend, system-ui, sans-serif`, 16px / 1.5 | everything else |
| Mono font | `"JetBrains Mono", ui-monospace, monospace` | small uppercase eyebrow labels, NPI, quotes |
| Radius | 6px buttons and inputs, 8px cards | |

- Their patterns we reuse: a light grey page with white cards; a navy gradient band (`#0d3f8a` to a darker
  navy) with a white serif headline; small uppercase mono eyebrow labels in blue above section titles; solid
  navy buttons with an arrow.
- Fonts come from Google Fonts with one `<link>` in `index.html` (all three are open-licence). If the request
  fails, the fallbacks in the table apply.
- **Not copied:** their logo, photos, screenshots and marketing copy. The header is a text wordmark,
  "Order Intake", with "Take-home for GenHealth" in the footer. It looks like their product family without
  passing as their site.

## Screens

One page, three views held in React state (no router).

```
1 Sign in                      2 Orders                           3 Order review
┌──────────────────────────┐   ┌─────────────────────────────┐    ┌─────────────────────────────┐
│ navy band, serif title   │   │ Order Intake    me@x  Sign out│   │ ← Orders      [Needs review]│
│ "Faxed orders, read and  │   │ ORDERS                       │    │ source: file.pdf, 4 pages   │
│  checked."               │   │ [Upload order PDF →] [New]   │    │ PATIENT                     │
│ ┌──────────────────────┐ │   │ All | Needs review | Ready   │    │ First name [Marie    ] extr.│
│ │ Email    [        ]  │ │   │ ┌─────────────────────────┐  │    │   "Patient: Marie Curie" p1 │
│ │ Password [        ]  │ │   │ │Patient DOB Provider NPI │  │    │ ORDERING PROVIDER           │
│ │ [Sign in →]          │ │   │ │Curie, Marie … [review]  │  │    │ NPI        [         ] empty│
│ │ New here? Register   │ │   │ └─────────────────────────┘  │    │   ! Not a valid NPI. Read as│
│ └──────────────────────┘ │   │ empty: "No orders yet…"      │    │     '9182734556' (page 1).  │
└──────────────────────────┘   └─────────────────────────────┘    │ [Save changes →]   [Delete] │
                                                                  └─────────────────────────────┘
```

Screen 3 is the one that matters: each field is a row with its input, an origin tag, the issue message from
`issues` (matched by `field`), and an evidence box built from `extraction.fields[<field>]`. For a hand-made
order `extraction` is null and the evidence boxes are simply absent.

## Technical plan

- **Stack:** Vite + React + TypeScript. No router, no state library, no UI kit, no CSS framework: `fetch`,
  `useState`, and one `theme.css` with the variables above. Zero runtime dependencies beyond React.
- **Served by FastAPI, same origin.** The Docker image gets a first stage (`node:26.14.0-alpine`: `npm ci`,
  `npm run build`) and copies `dist/` into the Python image as `/app/static`. At the bottom of `main.py`,
  after the routers: mount `StaticFiles(directory=..., html=True)` at `/`, **only if the folder exists**, so
  tests and a native backend run need no Node. Result: one service, one URL, no CORS, no second deploy.
  - This moves the Docker build context from `./backend` to the repo root, so `render.yaml`
    (`dockerContext: .`), `docker-compose.yml` (`build: {context: ., dockerfile: backend/Dockerfile}`), the
    `COPY` paths in the Dockerfile, and a root `.dockerignore` (`.git`, `**/node_modules`, `**/.venv`,
    `**/.env`, `docs`, `agent-sessions`) all change together.
  - Rejected: a separate Render static site. It needs CORS, a second service and a second URL in the email.
- **Local dev:** `npm run dev`; `vite.config.ts` proxies `/auth` and `/orders` to `API_URL`
  (default `http://127.0.0.1:8000`). Add a `take-home-frontend` entry to `.claude/launch.json`.
- **`api.ts`:** one `request()` that adds the bearer token, throws a typed error and signals 401. Three
  things the backend does that the client must handle:
  1. `detail` has three shapes: a string (`"Order not found"`, 401, 409), an object
     (`{code, message, field?, retryable?}`) from our handlers, and a list (`[{loc, msg}]`) from FastAPI's own
     validation. One `errorMessage(detail)` function normalises them.
  2. `POST /auth/token` takes a form body (`username`, `password`), not JSON. Register takes JSON.
  3. `created_at` is UTC without a `Z`: append `Z` before `new Date()`. `patient_dob` is a plain
     `YYYY-MM-DD` string: show and edit it as text in `<input type="date">`, never through `Date` (timezone
     shift moves it a day).
- **Upload:** `FormData` with the file; no `Content-Type` header set by hand (the browser adds the boundary
  and the `Content-Length` the size middleware requires).

### Files

```
frontend/
  index.html  package.json  package-lock.json  vite.config.ts  tsconfig.json
  src/  main.tsx  App.tsx (auth state, which view)  api.ts  api.test.ts  theme.css
        Login.tsx  Orders.tsx (list + upload)  OrderDetail.tsx (review, edit, create, delete)
```

Also touched: `backend/Dockerfile`, `backend/app/main.py` (4 lines), `render.yaml`, `docker-compose.yml`,
root `.dockerignore`, `.github/workflows/ci.yml` (a `frontend` job: `npm ci`, `npm run build`, `npm test`),
`AGENTS.md` (frontend commands), `README.md`, and `02-requirements.md` (Q2 and A7).

## Checks

| ID | Covers | Type | Check |
|---|---|---|---|
| FT1 | F4, F7 | unit (Vitest) | `errorMessage` returns the right text for a string, an object and a list `detail` |
| FT2 | F13 | CI | `npm run build` exits 0 |
| FT3 | F14 | API (pytest) | with a static folder present, `/health` still returns JSON and `/` returns HTML; without it, the app starts and `/` is 404 |
| FT4 | F14 | live | after deploy, `scripts/acceptance.py` passes again against the public URL |
| FM1 | F1, F2 | browser | register, sign out, sign in; a wrong password shows "Wrong email or password" |
| FM2 | F3, F6 | browser, live | upload the CPAP sample fax: Marie Curie, DOB with the age warning, Arjun Raj, NPI empty with "Read as '9182734556'", status Needs review |
| FM3 | F7 | browser | type `1234567893` into NPI and save: the NPI issue goes; type `123`: the server's message shows beside the field |
| FM4 | F4 | browser | upload a `.txt` renamed to `.pdf`: "Upload a PDF file", no Try again button |
| FM5 | F5, F8 | browser | a second account sees an empty list; delete removes the row |
| FM6 | F11, F12 | browser | tab through the whole flow; the console and `localStorage` hold no patient values |

## Build order (about 45 minutes, hard stop 3:15 PM ET)

The original plan reserves 3:20 for the final review, 3:35 for the README and session export, 3:50 to send.
The frontend has to be live before those start.

| Minutes | Step | Done when |
|---|---|---|
| 10 | Scaffold Vite; static mount; Dockerfile stage; context changes; push | the public URL shows a placeholder page, `/docs` and `/health` still work, FT3 and FT4 pass |
| 10 | `theme.css`, `api.ts` + FT1, sign in and register | FM1 |
| 12 | Orders list and upload | FM2 up to the list row |
| 10 | Order review: evidence, edit, delete | FM2, FM3, FM5 |
| 5 | Live browser check with the sample fax; CI job; README section | FM1–FM6 on the public URL |

The deploy change goes **first**: it is the only step that can break what already works, so it is tried while
there is the most time to revert it.

**Cut order if behind:** F9 create by hand, F10 status filter, FT1, the CI job.
**If it isn't working by 3:15:** `git revert` the frontend commits (the API image goes back to what passed
acceptance), and the README says the frontend was cut.

## Risks

- The Dockerfile and build-context change touches a deployed, passing service. Mitigated by doing it first,
  FT4, and a clean revert path.
- Render's free builder now also runs `npm ci` and a Vite build: expect deploys about a minute slower.
- The token in `sessionStorage` is readable by any script on the page. Acceptable here (no third-party
  scripts, 60-minute token); production would use an httpOnly cookie.

## Open questions (for Maulik)

- Q1 Same-origin serving through FastAPI (recommended above), or keep the backend image untouched and accept
  CORS plus a second Render service?
- Q2 Is a text wordmark enough, or do you want the GenHealth logo in the header? Recommended: no logo.
- Q3 Does this doc get its own Codex gate, or is it reviewed with the code at Gate D? Recommended: Gate D,
  given the clock.
