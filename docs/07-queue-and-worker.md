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