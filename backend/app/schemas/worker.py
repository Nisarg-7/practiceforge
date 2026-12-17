from pydantic import BaseModel


class SubmissionCounts(BaseModel):
    queued: int
    running: int
    failed_internal: int
    stale_running: int  # RUNNING with no sign of life: recovery will pick these up


class WorkerStatusOut(BaseModel):
    redis_ok: bool
    worker_alive: bool
    seconds_since_heartbeat: int | None
    queue_depth: int | None
    stale_after_seconds: int
    submissions: SubmissionCounts