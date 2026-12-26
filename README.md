# PracticeForge

A personal coding-practice and code-review platform (a mini LeetCode) with a
**deterministic sandboxed judge** and an **AI layer that only explains, never grades**.

Built as a full-stack portfolio project: React, FastAPI, PostgreSQL, Redis,
Docker-based sandboxing, WebSockets.

> Status: in development (started 23 Nov 2026).

## Progress

| Phase | Scope | Status |
|---|---|---|
| 1 (v0.1) | Schema, migrations, JWT auth with refresh rotation, RBAC, audit log | Done |
| 2 (v0.2) | Problem bank, Monaco editor, submission API, dashboards, seed data | Done |
| 3 (v0.3) | Docker sandbox, real grading, attack tests, sandbox health endpoint | Done |
| 4 (v0.4) | Redis queue, separate worker, crash recovery, rate limiting, live WebSocket results | Done |
| 5 (v0.5) | AI explanations (template fallback + provider), Instructor review, inline code comments | Done |
| 6 | Weakness analytics, notifications | Next |
| 7 | Deployment, docs, demo video | Planned |

## Docs

- [Requirements and user stories](docs/01-requirements.md)
- [Workflow diagrams](docs/02-workflow.md)
- [ER diagram](docs/03-er-diagram.md)
- [API contract](docs/04-api-contract.md)
- [Sandbox threat model](docs/05-sandbox-threat-model.md)
- [Grading lifecycle](docs/06-grading-lifecycle.md)
- [Queue, worker, recovery, rate limits and live updates](docs/07-queue-and-worker.md)
- [AI layer, provider choice and review](docs/08-ai-layer.md)

## Repo layout

| Folder | Purpose |
|---|---|
| `frontend/` | React app (Vite, Tailwind, Monaco editor) |
| `backend/` | FastAPI API, models, auth, migrations, tests |
| `worker/` | Separate grading worker (ARQ): the only process that starts sandbox containers |
| `sandbox/` | Dockerfile and harness for the locked-down Python runner image |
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

Run the backend tests: `cd backend && pytest -v` (needs Docker, Postgres, Redis and the sandbox image).

### Optional: a real AI provider

By default (`AI_PROVIDER=none`) failed tests get a deterministic template explanation. To also get
model-written explanations, set `AI_PROVIDER=openai_compatible` plus `AI_BASE_URL`, `AI_MODEL` and
`AI_API_KEY` in your local `.env` (any host with a `/chat/completions` endpoint, for example Groq's free tier).
Model text stays hidden from students until an Instructor approves it. Measure the quality with
`python -m app.scripts.ai_eval`.

## Demo accounts (local only, created by the seed script)

| Role | Email | Password |
|---|---|---|
| Admin | `admin@demo.example.com` | `Demo-Admin-2026!` |
| Instructor | `instructor@demo.example.com` | `Demo-Instructor-2026!` |
| Student | `student@demo.example.com` | `Demo-Student-2026!` |

These are synthetic credentials. The seed script refuses to run unless `APP_ENV=development`.

## How the judge works

1. A submission is stored as `QUEUED` and a job is put on a Redis queue. The API answers immediately.
2. The separate **worker** takes the job and grades it test by test. Each test runs in a **fresh Docker container**: no network, read-only filesystem, non-root user, all capabilities dropped, memory/CPU/process limits and a hard timeout. Code arrives through stdin and nothing from the host is mounted.
3. The sandbox only reports what happened. Plain code turns the report into one of six verdicts (Accepted, Wrong Answer, Time Limit, Memory Limit, Runtime Error, Compile Error). **AI never decides a verdict.**
4. Time is measured around the user's code (container start-up excluded), and peak memory is recorded.
5. After every test the worker broadcasts a small status event over Redis pub/sub. The browser receives it live through a WebSocket (one-time ticket, origin check), and falls back to polling if the connection fails.
6. Infrastructure failures become `FAILED_INTERNAL`, never a verdict. Retries are bounded (3 attempts) and safe to repeat. A worker heartbeat and a recovery loop re-queue submissions lost to a crash.
7. Submissions are rate limited per user (Redis); the limiter fails closed.

Measured on my laptop (Ryzen 5, 8 GB): a 5-test submission takes about **N seconds** (`python -m app.sandbox.benchmark --tests 5`).

## How the AI layer works

1. After grading, the first failing test gets a **template explanation** (computed from the expected and actual output). It is approved automatically, so students get help at once.
2. If a provider is configured, the model is asked for a structured explanation. The prompt contains only the student's code, the visible failed test and the error. **Hidden test data never leaves the machine.**
3. The answer is untrusted: it must be one JSON object that passes strict validation (length limits, no extra fields, no code blocks, confidence above a threshold), within a hard timeout and a rate limit. Any failure falls back to the template, with the reason stored.
4. Valid AI text is stored as `PENDING`. An Instructor reviews it (approve or reject, changeable later); students see AI text only after approval. The model name and version are stored with every explanation.
5. Instructors can also leave inline comments on a submission's code lines.

Details: [sandbox threat model](docs/05-sandbox-threat-model.md), [grading lifecycle](docs/06-grading-lifecycle.md), [queue and worker](docs/07-queue-and-worker.md), [AI layer](docs/08-ai-layer.md).

## Security notes so far

- Argon2 password hashes; short-lived JWT access tokens; rotating refresh tokens stored as hashes,
  with reuse detection.
- Role-based and object-level authorization on every endpoint; denied access is audited.
- Hidden test cases are filtered on the server and never sent to Students, over REST or WebSocket, or to an AI model.
- Registration always creates Students; roles change only through an Admin or a local CLI script.
- Queue jobs use JSON, never pickle; Redis and PostgreSQL listen on 127.0.0.1 only.
- WebSocket: one-time 30-second tickets stored hashed, origin check, connection and time caps.
- AI output is validated, reviewed before students see it, and can never change a verdict. API keys live only in the local `.env`.
- Known limitation: containers share the host kernel (see the threat model).