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
