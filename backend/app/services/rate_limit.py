"""Fixed-window rate limiting backed by Redis.

One Redis key per (scope, user, minute). Every request increases it; above the limit the
caller gets 429 with a Retry-After header. If Redis is unreachable the limiter FAILS CLOSED
(503): expensive actions must not become unlimited because a safety system broke.
"""

import logging
import math
import time
import uuid
from dataclasses import dataclass

import redis
from fastapi import HTTPException, Request
from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.audit_log import AuditOutcome
from app.models.user import User
from app.services.audit import log_event

logger = logging.getLogger(__name__)

KEY_PREFIX = "practiceforge:rl"
_clients: dict[str, redis.Redis] = {}


class RateLimiterUnavailable(Exception):
    """Redis could not be reached, so the limit could not be checked."""


@dataclass(frozen=True)
class RateLimitResult:
    allowed: bool
    limit: int
    count: int  # how many requests this window has seen, including this one
    retry_after: int  # seconds until the next window starts


def _now() -> float:
    return time.time()


def _client() -> redis.Redis:
    url = settings.redis_url
    client = _clients.get(url)
    if client is None:
        client = redis.Redis.from_url(url, socket_connect_timeout=2, socket_timeout=2)
        _clients[url] = client
    return client


def _redis_incr(key: str, ttl_seconds: int) -> int:
    try:
        pipe = _client().pipeline(transaction=True)  # INCR and EXPIRE happen together
        pipe.incr(key)
        pipe.expire(key, ttl_seconds)
        count, _ = pipe.execute()
    except (RedisError, OSError) as exc:
        raise RateLimiterUnavailable(str(exc)) from exc
    return int(count)


def _incr(key: str, ttl_seconds: int) -> int:
    """Indirection so tests can swap in an in-memory counter."""
    return _redis_incr(key, ttl_seconds)


def check(scope: str, subject: uuid.UUID, limit: int, window_seconds: int = 60) -> RateLimitResult:
    now = _now()
    window = int(now // window_seconds)
    count = _incr(f"{KEY_PREFIX}:{scope}:{subject}:{window}", window_seconds + 1)
    retry_after = max(1, math.ceil(window_seconds - (now % window_seconds)))
    return RateLimitResult(count <= limit, limit, count, retry_after)


def enforce(
    db: Session, request: Request, user: User, scope: str, limit: int, *, message: str
) -> None:
    """Raise 429 (or 503) when the user is over the limit. Returns normally otherwise."""
    try:
        result = check(scope, user.id, limit)
    except RateLimiterUnavailable as exc:
        logger.error("Rate limiter unavailable: %s", exc)  # details stay in the server log
        raise HTTPException(status_code=503, detail="Rate limiter unavailable. Please try again.")
    if result.allowed:
        return
    if result.count == limit + 1:
        # Security: record the FIRST denial of each window only, so a spammer cannot flood the audit log.
        log_event(
            db,
            action="rate_limit.exceeded",
            outcome=AuditOutcome.DENIED,
            request=request,
            user_id=user.id,
            target_type="rate_limit",
            target_id=scope,
        )
    raise HTTPException(
        status_code=429,
        detail=f"{message} Try again in {result.retry_after} seconds.",
        headers={"Retry-After": str(result.retry_after)},
    )