"""Put grading jobs on the Redis queue (API side). The worker side is worker/pf_worker.py.

Security: jobs are serialized as JSON, never pickle. ARQ's default is pickle, and unpickling
data from Redis would let anyone who can write to Redis run code inside the worker.
"""

import asyncio
import json
import uuid
from typing import Any

from arq import create_pool
from arq.connections import RedisSettings
from redis.exceptions import RedisError

from app.core.config import settings

QUEUE_NAME = "practiceforge:grading"
JOB_NAME = "grade_submission"


class QueueUnavailable(Exception):
    """Redis could not be reached, so the job was not queued."""


def serialize(data: dict[str, Any]) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode("utf-8")


def deserialize(raw: bytes) -> dict[str, Any]:
    return json.loads(raw)


def redis_settings(fast: bool = False) -> RedisSettings:
    """fast=True is for the API: fail within a few seconds instead of retrying for a long time.
    The worker uses fast=False, so it waits patiently for Redis to come up."""
    conf = RedisSettings.from_dsn(settings.redis_url)
    if fast:
        conf.conn_retries = 1
        conf.conn_timeout = 2
    return conf


async def close_pool(pool: Any) -> None:
    closer = getattr(pool, "aclose", None) or pool.close
    await closer()


async def _enqueue(submission_id: uuid.UUID, queue_name: str) -> None:
    pool = await create_pool(
        redis_settings(fast=True),
        default_queue_name=queue_name,
        job_serializer=serialize,
        job_deserializer=deserialize,
    )
    try:
        # A fixed job id means a second enqueue of the same submission is silently ignored.
        await pool.enqueue_job(JOB_NAME, str(submission_id), _job_id=f"submission-{submission_id}")
    finally:
        await close_pool(pool)


def enqueue_submission(submission_id: uuid.UUID, *, queue_name: str = QUEUE_NAME) -> None:
    """Called from the API's normal (synchronous) endpoints, which run in a worker thread.
    A short-lived connection per call is simple and cheap at this scale."""
    try:
        asyncio.run(_enqueue(submission_id, queue_name))
    except (RedisError, OSError, asyncio.TimeoutError) as exc:
        raise QueueUnavailable(str(exc)) from exc