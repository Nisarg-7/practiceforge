"""Live progress events, published to Redis pub/sub by the grading code.

Events carry STATUS ONLY (position, verdict, time). Never code, input or program output.
Publishing is best effort: if Redis is down the grading continues, because the database
is the source of truth and the browser falls back to polling.
"""

import json
import logging
import uuid
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.config import settings

logger = logging.getLogger(__name__)

CHANNEL_PREFIX = "practiceforge:sub:"
EVENT_TYPES = {"status", "case", "done"}
# Security: only these keys can ever reach a browser, whatever is found in Redis.
ALLOWED_KEYS = {
    "type", "status", "attempts", "position", "is_hidden", "verdict", "time_ms", "final_verdict",
}

_clients: dict[str, redis.Redis] = {}


def channel(submission_id: uuid.UUID | str) -> str:
    return f"{CHANNEL_PREFIX}{submission_id}"


def sanitize(event: Any) -> dict | None:
    """Keep only known event types and known keys. Anything else is dropped."""
    if not isinstance(event, dict) or event.get("type") not in EVENT_TYPES:
        return None
    return {key: value for key, value in event.items() if key in ALLOWED_KEYS}


def _client() -> redis.Redis:
    url = settings.redis_url
    client = _clients.get(url)
    if client is None:
        client = redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1)
        _clients[url] = client
    return client


def publish_event(submission_id: uuid.UUID | str, event: dict) -> bool:
    """Broadcast one event. Returns False (never raises) when it could not be sent."""
    clean = sanitize(event)
    if clean is None:
        return False
    try:
        _client().publish(channel(submission_id), json.dumps(clean, separators=(",", ":")))
        return True
    except (RedisError, OSError) as exc:
        logger.warning("could not publish live event: %s", exc)
        return False