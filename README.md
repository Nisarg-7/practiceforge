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
| 3 (v0.3) | Docker sandbox, real grading, attack tests, sandbox health endpoint | Done |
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
docker compose up -d                 # PostgreSQL on localhost:5433 and Redis on localhost:6380

cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker build -t practiceforge-sandbox:2 ../sandbox   # the locked-down runner image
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

In a third terminal, start the grading worker (submissions wait in the queue without it):

```bash
./worker/start.sh
```

Run the backend tests: `cd backend && pytest -v`

## Demo accounts (local only, created by the seed script)

| Role | Email | Password |
|---|---|---|
| Admin | `admin@demo.example.com` | `Demo-Admin-2026!` |
| Instructor | `instructor@demo.example.com` | `Demo-Instructor-2026!` |
| Student | `student@demo.example.com` | `Demo-Student-2026!` |

These are synthetic credentials. The seed script refuses to run unless `APP_ENV=development`.

## How the judge works

1. A submission is stored as `QUEUED`, and `process_submission` grades it test by test.
2. Each test runs in a **fresh Docker container**: no network, read-only filesystem, non-root user, all capabilities dropped, memory/CPU/process limits and a hard timeout. Code arrives through stdin and nothing from the host is mounted.
3. The sandbox only reports what happened. Plain code turns the report into one of six verdicts (Accepted, Wrong Answer, Time Limit, Memory Limit, Runtime Error, Compile Error). **AI never decides a verdict.**
4. Time is measured around the user's code (container start-up excluded), and peak memory is recorded.
5. Infrastructure failures become `FAILED_INTERNAL`, never a verdict. Retries are bounded (3 attempts) and safe to repeat.

Measured on my laptop (Ryzen 5, 8 GB): a 5-test submission takes about **N seconds** (`python -m app.sandbox.benchmark --tests 5`).

Details: [sandbox threat model](docs/05-sandbox-threat-model.md), [grading lifecycle](docs/06-grading-lifecycle.md).

## Security notes so far

- Argon2 password hashes; short-lived JWT access tokens; rotating refresh tokens stored as hashes,
  with reuse detection.
- Role-based and object-level authorization on every endpoint; denied access is audited.
- Hidden test cases are filtered on the server and never sent to Students.
- Registration always creates Students; roles change only through an Admin or a local CLI script.
- Known limitation: containers share the host kernel (see the threat model), and until Phase 4 the API calls Docker directly.