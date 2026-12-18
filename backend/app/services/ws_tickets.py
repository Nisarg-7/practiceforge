"""One-time WebSocket tickets.

Browsers cannot send an Authorization header on a WebSocket, so the client first asks the
API (with its normal token) for a ticket: 256 random bits, valid for 30 seconds, usable once.
Redis stores only the SHA-256 hash of the ticket, so reading Redis never reveals a usable one.
"""

import hashlib
import json
import secrets
import uuid

import redis
from redis.exceptions import RedisError

from app.core.config import settings

TICKET_TTL_SECONDS = 30
KEY_PREFIX = "practiceforge:wsticket"


class TicketStoreUnavailable(Exception):
    """Redis could not be reached."""


def ticket_key(token: str) -> str:
    return f"{KEY_PREFIX}:{hashlib.sha256(token.encode('utf-8')).hexdigest()}"


def _connect() -> redis.Redis:
    return redis.Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2)


def issue_ticket(
    submission_id: uuid.UUID, user_id: uuid.UUID, *, ttl_seconds: int = TICKET_TTL_SECONDS
) -> str:
    token = secrets.token_urlsafe(32)
    client = _connect()
    try:
        client.set(
            ticket_key(token),
            json.dumps({"s": str(submission_id), "u": str(user_id)}),
            ex=ttl_seconds,
        )
    except (RedisError, OSError) as exc:
        raise TicketStoreUnavailable(str(exc)) from exc
    finally:
        client.close()
    return token


def consume_ticket(token: str) -> tuple[uuid.UUID, uuid.UUID] | None:
    """Return (submission_id, user_id) and delete the ticket in ONE atomic step (GETDEL),
    so it can never be used twice. Unknown, expired or malformed tickets give None."""
    if not isinstance(token, str) or not 20 <= len(token) <= 100:
        return None
    client = _connect()
    try:
        raw = client.getdel(ticket_key(token))
    except (RedisError, OSError) as exc:
        raise TicketStoreUnavailable(str(exc)) from exc
    finally:
        client.close()
    if raw is None:
        return None
    try:
        data = json.loads(raw) #type: ignore 
        return uuid.UUID(data["s"]), uuid.UUID(data["u"])
    except (ValueError, KeyError, TypeError):
        return None