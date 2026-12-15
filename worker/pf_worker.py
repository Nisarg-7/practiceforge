"""The grading worker: a separate process that takes jobs from Redis and grades them.

Run it with worker/start.sh. It reuses backend code (the DB models, process_submission and
the sandbox runner). Only this process, never the API, starts Docker containers.
"""

import asyncio
import logging
import uuid

from app.core.config import settings
from app.db.session import SessionLocal
from app.sandbox.cleanup import remove_orphans
from app.services.queue import QUEUE_NAME, deserialize, serialize
from app.services.queue import redis_settings as make_redis_settings
from app.services.submission_runner import process_submission

logger = logging.getLogger("arq.pf_worker")  # under "arq" so the worker's log config shows it


def _grade(submission_id: str) -> str:
    try:
        parsed = uuid.UUID(submission_id)
    except ValueError:
        return "invalid"  # bad data: do not crash, do not retry
    with SessionLocal() as db:
        submission = process_submission(db, parsed)
        return "missing" if submission is None else submission.status.value


async def grade_submission(ctx: dict, submission_id: str) -> str:
    # process_submission blocks (it waits for Docker), so it runs in a thread
    # and the worker's event loop stays responsive.
    status = await asyncio.to_thread(_grade, submission_id)
    logger.info("submission %s -> %s", submission_id, status)
    return status


async def startup(ctx: dict) -> None:
    # Containers left behind by a crashed worker are removed (only ones older than 2 minutes).
    try:
        removed = await asyncio.to_thread(remove_orphans)
        logger.info("worker started; removed %s orphaned sandbox container(s)", removed)
    except Exception:
        logger.exception("orphan cleanup failed; continuing")


class WorkerSettings:
    functions = [grade_submission]
    queue_name = QUEUE_NAME
    redis_settings = make_redis_settings()
    job_serializer = serialize
    job_deserializer = deserialize
    on_startup = startup
    max_jobs = max(1, settings.sandbox_max_concurrent)  # same cap as the sandbox semaphore
    # A grade takes at most budget + one slow test; the extra is a generous margin.
    job_timeout = settings.submission_total_timeout_seconds + 90
    keep_result = 0  # results live in PostgreSQL, so nothing piles up in Redis
    max_tries = 3