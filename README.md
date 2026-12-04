# PracticeForge

A personal coding-practice and code-review platform (a mini LeetCode) with a
**deterministic sandboxed judge** and an **AI layer that only explains, never grades**.

Built as a full-stack portfolio project: React, FastAPI, PostgreSQL, Redis,
Docker-based sandboxing, WebSockets.

> Status: in development (started 23 Nov 2026, target completion 31 Dec 2026).

## Progress

| Phase | Scope | Status |
|---|---|---|
| 1 (v0.1) | Schema, migrations, JWT auth with refresh rotation, RBAC, audit log | Done |
| 2 (v0.2) | Problem bank, Monaco editor, submission API with a **stub** grader, dashboards, seed data | Done |
| 3 | Docker sandbox runner and real grading | Next |
| 4 | Redis queue, worker service, live WebSocket results | Planned |
| 5 | AI explanations with review and fallback | Planned |
| 6 | Weakness analytics, notifications, rate limiting | Planned |
| 7 | Deployment, docs, demo video | Planned |

## Docs

- [Requirements and user stories](docs/01-requirements.md)
- [Workflow diagrams](docs/02-workflow.md)
- [ER diagram](docs/03-er-diagram.md)
- [API contract](docs/04-api-contract.md)

## Repo layout

| Folder | Purpose |
|---|---|
| `frontend/` | React app (Vite, Tailwind, Monaco editor) |
| `backend/` | FastAPI API, models, auth, migrations, tests |
| `worker/` | Separate queue-consumer service that runs submissions (Phase 4) |
| `sandbox/` | Dockerfile for the locked-down Python runner image (Phase 3) |
| `docs/` | Design documents |

## Quick start (local)

Requires Docker Desktop, Python 3.12, Node 20+ and Git (developed on WSL2 Ubuntu).

```bash
cp .env.example .env                 # then set POSTGRES_PASSWORD, DATABASE_URL and JWT_SECRET_KEY
docker compose up -d                 # PostgreSQL on localhost:5433

cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head                 # create the tables
python -m app.scripts.seed           # demo users + 10 sample problems (development only)
uvicorn app.main:app --reload        # API docs at http://localhost:8000/docs
```

In a second terminal:

```bash
cd frontend
npm install
npm run dev                          # http://localhost:5173
```

Run the backend tests: `cd backend && pytest -v`

## Demo accounts (local only, created by the seed script)

| Role | Email | Password |
|---|---|---|
| Admin | `admin@demo.example.com` | `Demo-Admin-2026!` |
| Instructor | `instructor@demo.example.com` | `Demo-Instructor-2026!` |
| Student | `student@demo.example.com` | `Demo-Student-2026!` |

These are synthetic credentials. The seed script refuses to run unless `APP_ENV=development`.

## Security notes so far

- Argon2 password hashes; short-lived JWT access tokens; rotating refresh tokens stored as hashes,
  with reuse detection.
- Role-based and object-level authorization on every endpoint; denied access is audited.
- Hidden test cases are filtered on the server and never sent to Students.
- Registration always creates Students; roles change only through an Admin or a local CLI script.
- Known limitation: grading is a stub until Phase 3 (the UI says so).