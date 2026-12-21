"""The worker's heartbeat in Redis, and a reader for the Admin status endpoint.

The worker refreshes one key every 10 s and the key expires after 30 s, so a dead worker
disappears from the status within 30 s. The value carries no secrets.
"""

import json
import os
import time
from dataclasses import dataclass

import redis
from redis.exceptions import RedisError

from app.core.config import settings
from app.services.queue import QUEUE_NAME

HEARTBEAT_KEY = "practiceforge:worker:heartbeat"
HEARTBEAT_INTERVAL_SECONDS = 10
HEARTBEAT_TTL_SECONDS = 30


async def write_heartbeat(client) -> None:
    """Called by the worker. `client` is a redis.asyncio client."""
    payload = json.dumps({"at": time.time(), "pid": os.getpid()})
    await client.set(HEARTBEAT_KEY, payload, ex=HEARTBEAT_TTL_SECONDS)


@dataclass(frozen=True)
class WorkerStatus:
    redis_ok: bool
    worker_alive: bool
    seconds_since_heartbeat: int | None
    queue_depth: int | None


def read_worker_status() -> WorkerStatus:
    client = redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)
    try:
        raw = client.get(HEARTBEAT_KEY)
        depth = client.zcard(QUEUE_NAME)
    except (RedisError, OSError):
        return WorkerStatus(False, False, None, None)
    finally:
        try:
            client.close()
        except Exception:
            pass

    seconds: int | None = None
    alive = False
    if raw:
        try:
            at = float(json.loads(raw)["at"]) #type: ignore
            seconds = max(0, int(time.time() - at))
            alive = seconds <= HEARTBEAT_TTL_SECONDS
        except (ValueError, KeyError, TypeError):
            pass
    return WorkerStatus(True, alive, seconds, int(depth)) #type: ignore 