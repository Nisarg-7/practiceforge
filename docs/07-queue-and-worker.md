# Queue and worker

    Browser -> API: store submission (QUEUED), enqueue job, return 202
    Worker  <- Redis: take job -> process_submission -> results saved after every test
    Browser -> API: poll GET /submissions/{id} (WebSockets replace polling on Day 24)

| Rule | Why |
|---|---|
| The database is the source of truth; Redis holds only tickets | Losing Redis loses no submissions (recovery re-queues from the DB, Day 22) |
| Job id `submission-<id>` | Enqueueing twice is ignored; `process_submission` is idempotent too |
| JSON serializer, never pickle | Pickle from Redis would give code execution on the worker's host |
| Redis bound to 127.0.0.1, 64 MB, no eviction, no persistence | Local only, bounded, never silently drops jobs |
| Only the worker starts Docker containers (in queue mode) | A hostile submission cannot freeze or touch the API |
| `max_jobs` equals the sandbox concurrency cap | Memory stays safe on an 8 GB laptop |
| Queue down: submission becomes FAILED_INTERNAL, API returns 503 | The student is never blamed; nothing hangs in QUEUED forever |
| `GRADING_MODE=inline` is a dev/test fallback | Default is `queue` |

Known limitations: Redis has no password (localhost only); the admin sandbox health endpoint still calls Docker from the API (moves to a worker heartbeat on Day 23).
## Crash recovery (Day 22)

| Situation | Detected by | Action |
|---|---|---|
| Job vanished from Redis, submission still QUEUED | QUEUED older than `QUEUED_GRACE_SECONDS` | Plain enqueue (a no-op if the job still exists) |
| Worker died mid-grade, submission stuck RUNNING | No `last_activity_at` for `SUBMISSION_STALE_SECONDS` | Atomic claim, back to QUEUED, forced requeue (clears the dead job's ARQ keys) |
| Worker keeps dying on the same submission | `attempts >= 3` | FAILED_INTERNAL, no verdict, partial results deleted |
| Duplicate job while another worker is alive | Fresh `last_activity_at` | Skipped |

- The worker writes a heartbeat key to Redis every 10 s (30 s expiry). `GET /admin/worker/status` shows it, plus queue depth and stuck-submission counts.
- Recovery and the heartbeat run as a background task inside the worker, so a busy worker keeps its heartbeat.
- The stale threshold must stay above the slowest single test (about 12 s), so the minimum is 20 s.
- Limitation: recovery runs inside the worker. If every worker is down, nothing recovers until one starts again (the first pass runs at startup).

## Rate limiting (Day 23)

| Rule | Why |
|---|---|
| Fixed window per user per minute in Redis (`practiceforge:rl:<scope>:<user>:<window>`) | Simple and explainable; a burst across a minute boundary can reach 2x the limit, an accepted trade-off |
| Run and Submit share one budget (`RATE_LIMIT_SUBMISSIONS_PER_MINUTE`, default 10) | Each one starts containers |
| Checked after validation and visibility, before anything is stored | Invalid or hidden requests cost the user nothing |
| 429 with `Retry-After`; the first denial of each window is audited (`rate_limit.exceeded`) | The audit log cannot be flooded by a spammer |
| Redis down gives 503 (fail closed) | Expensive work must not become unlimited when the limiter breaks |
| AI calls get their own scope (`RATE_LIMIT_AI_PER_MINUTE`) in Phase 5 | Protects a free AI quota |

## WebSocket tickets (Day 23)

Browsers cannot send an Authorization header on a WebSocket. `POST /submissions/{id}/ws-ticket` (owner only, rate limited) returns a random ticket valid for 30 s. Redis stores only its SHA-256 hash, and `GETDEL` makes it single-use. The WebSocket endpoint (Day 24) consumes it.

## Live results over WebSocket (Day 24)

    Worker -> publish status event -> Redis channel practiceforge:sub:<submission id>
    API    <- subscribes -> forwards to the browser (WebSocket /api/v1/ws/submissions/{id}?ticket=...)
    Browser on "done" -> GET /submissions/{id} (full details, hidden tests masked)

| Rule | Why |
|---|---|
| Events carry status only (position, verdict, time); the server strips every other key | No code, input or output can reach a browser through Redis |
| Subscribe to the channel BEFORE reading the snapshot | No event can fall in the gap; duplicates are harmless |
| Snapshot from PostgreSQL on connect, plus a database re-check every 5 s | Pub/sub is fire and forget; a lost event cannot leave the browser stuck |
| Origin check plus one-time ticket (bound to one submission and one user) | Browsers apply no CORS to WebSockets (cross-site hijacking) |
| 20 connections, 3 minutes each, ping every 10 s, disconnect detection | Bounded resources |
| The browser falls back to polling when live updates fail | Live updates are an enhancement, not a dependency |
| Publishing is best effort | Redis trouble never stops grading |
