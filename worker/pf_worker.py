"""The grading worker: a separate process that takes jobs from Redis and grades them.

Run it with worker/start.sh. It reuses backend code (the DB models, process_submission and
the sandbox runner). Only this process, never the API, starts Docker containers.

Besides grading, a background loop runs next to the job loop:
  - every 10 s it writes a heartbeat key to Redis (the Admin status page reads it),
  - every RECOVERY_INTERVAL_SECONDS it re-queues stuck submissions and removes orphaned
    sandbox containers.
It is a plain asyncio task, not a queued job, so a busy worker keeps its heartbeat.
"""

import asyncio
import contextlib
import logging
import uuid

import redis.asyncio as aioredis

from app.core.config import settings #type: ignore 
from app.db.session import SessionLocal #type: ignore
from app.sandbox.cleanup import remove_orphans #type: ignore
from app.services.queue import QUEUE_NAME, close_pool, deserialize, serialize #type: ignore
from app.services.queue import redis_settings as make_redis_settings #type: ignore
from app.services.recovery import recover_stuck_submissions #type: ignore
from app.services.submission_runner import process_submission #type: ignore
from app.services.worker_status import HEARTBEAT_INTERVAL_SECONDS, HEARTBEAT_KEY, write_heartbeat #type: ignore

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


def _maintenance_pass() -> int:
    """Re-queue stuck submissions and remove sandbox containers older than 2 minutes."""
    with SessionLocal() as db:
        report = recover_stuck_submissions(db)
    removed = remove_orphans()
    if removed:
        logger.info("removed %s orphaned sandbox container(s)", removed)
    return report.total


async def _maintenance_loop() -> None:
    client = aioredis.Redis.from_url(settings.redis_url)
    last_pass = float("-inf")
    loop = asyncio.get_running_loop()
    try:
        while True:
            try:
                await write_heartbeat(client)
            except Exception:
                logger.warning("heartbeat failed (is Redis up?)")
            if loop.time() - last_pass >= settings.recovery_interval_seconds:
                last_pass = loop.time()
                try:
                    await asyncio.to_thread(_maintenance_pass)
                except Exception:
                    logger.exception("maintenance pass failed; will try again")
            await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
    finally:
        # Best effort: a graceful stop removes the heartbeat at once, so the status shows
        # "down" immediately. A crash simply lets the key expire after 30 s.
        with contextlib.suppress(Exception):
            await client.delete(HEARTBEAT_KEY)
        with contextlib.suppress(Exception):
            await close_pool(client)


async def startup(ctx: dict) -> None:
    ctx["maintenance"] = asyncio.create_task(_maintenance_loop())
    logger.info("worker started; heartbeat and recovery loop running")


async def shutdown(ctx: dict) -> None:
    task = ctx.get("maintenance")
    if task is not None:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


class WorkerSettings:
    functions = [grade_submission]
    queue_name = QUEUE_NAME
    redis_settings = make_redis_settings()
    job_serializer = serialize
    job_deserializer = deserialize
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = max(1, settings.sandbox_max_concurrent)  # same cap as the sandbox semaphore
    # A grade takes at most budget + one slow test; the extra is a generous margin.
    job_timeout = settings.submission_total_timeout_seconds + 90
    keep_result = 0  # results live in PostgreSQL, so nothing piles up in Redis
    max_tries = 3