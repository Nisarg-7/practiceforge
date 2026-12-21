"""Live verdicts over a WebSocket: /api/v1/ws/submissions/{id}?ticket=...

Flow: check Origin -> trade the one-time ticket -> subscribe to the submission's Redis
channel -> read a snapshot from PostgreSQL -> accept -> forward events until "done".
Subscribing BEFORE the snapshot means no event can fall in the gap (duplicates are harmless).
Messages carry status only; the browser fetches full details over the normal REST API,
where hidden tests are masked.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from typing import Any

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.exceptions import RedisError
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.case_result import CaseResult
from app.models.submission import Submission
from app.models.test_case import ProblemTestCase
from app.models.user import User
from app.services.events import channel, sanitize
from app.services.queue import close_pool
from app.services.ws_tickets import TicketStoreUnavailable, consume_ticket

router = APIRouter(tags=["realtime"])
logger = logging.getLogger(__name__)

MAX_CONNECTIONS = 20  # simultaneous live connections in this process
MAX_SECONDS = 180  # a connection lives at most this long (the browser then falls back to polling)
PING_SECONDS = 10.0
RECHECK_SECONDS = 5.0  # how often the database is re-read, in case an event was lost
FINISHED = {"DONE", "FAILED_INTERNAL"}

_active = 0


def _snapshot(submission_id: uuid.UUID, user_id: uuid.UUID) -> dict[str, Any] | None:
    """Current state from PostgreSQL. None if the submission is gone, not the user's, or the user is inactive."""
    with SessionLocal() as db:
        submission = db.get(Submission, submission_id)
        user = db.get(User, user_id)
        if submission is None or user is None or not user.is_active or submission.user_id != user_id:
            return None
        rows = db.execute(
            select(CaseResult, ProblemTestCase)
            .join(ProblemTestCase, ProblemTestCase.id == CaseResult.test_case_id)
            .where(CaseResult.submission_id == submission_id)
            .order_by(ProblemTestCase.position)
        ).all()
        return {
            "status": submission.status.value,
            "final_verdict": submission.final_verdict.value if submission.final_verdict else None,
            "attempts": submission.attempts,
            "cases": [
                {
                    "position": case.position,
                    "is_hidden": case.is_hidden,
                    "verdict": result.verdict.value,
                    "time_ms": result.time_ms,
                }
                for result, case in rows
            ],
        }


def _done_event(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {"type": "done", "status": snapshot["status"], "final_verdict": snapshot["final_verdict"]}


async def _wait_for_disconnect(websocket: WebSocket) -> None:
    """Returns when the browser goes away. Anything the client sends is ignored."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return


async def _forward(
    websocket: WebSocket, pubsub: Any, submission_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + MAX_SECONDS
    last_ping = last_check = loop.time()

    while loop.time() < deadline:
        message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
        now = loop.time()

        if message is not None:
            try:
                event = sanitize(json.loads(message["data"]))
            except (ValueError, TypeError):
                continue
            if event is None:
                continue
            await websocket.send_json(event)
            if event["type"] == "done":
                await websocket.close(code=1000)
                return
            continue

        if now - last_check >= RECHECK_SECONDS:
            # The database is the source of truth: this catches events that were never delivered.
            last_check = now
            snapshot = await asyncio.to_thread(_snapshot, submission_id, user_id)
            if snapshot is None:
                await websocket.close(code=1008)
                return
            if snapshot["status"] in FINISHED:
                await websocket.send_json(_done_event(snapshot))
                await websocket.close(code=1000)
                return

        if now - last_ping >= PING_SECONDS:
            last_ping = now
            await websocket.send_json({"type": "ping"})

    await websocket.close(code=1000)


@router.websocket("/ws/submissions/{submission_id}")
async def submission_updates(websocket: WebSocket, submission_id: uuid.UUID, ticket: str = "") -> None:
    global _active

    # Browsers do not apply CORS to WebSockets, so the Origin header is checked here.
    # (Non-browser clients send none; they still need a valid one-time ticket.)
    origin = websocket.headers.get("origin")
    if origin is not None and origin not in settings.cors_origin_list:
        await websocket.close(code=1008)
        return
    if _active >= MAX_CONNECTIONS:
        await websocket.close(code=1013)
        return

    try:
        claim = await asyncio.to_thread(consume_ticket, ticket)
    except TicketStoreUnavailable:
        await websocket.close(code=1011)
        return
    # A ticket is valid for ONE submission and ONE user, and only once.
    if claim is None or claim[0] != submission_id:
        await websocket.close(code=1008)
        return
    user_id = claim[1]

    _active += 1
    client: Any = None
    pubsub: Any = None
    try:
        client = aioredis.Redis.from_url(settings.redis_url, socket_connect_timeout=2)
        pubsub = client.pubsub()
        await pubsub.subscribe(channel(submission_id))  # subscribe BEFORE the snapshot
        snapshot = await asyncio.to_thread(_snapshot, submission_id, user_id)
        if snapshot is None:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        await websocket.send_json({"type": "snapshot", **snapshot})
        if snapshot["status"] in FINISHED:
            await websocket.send_json(_done_event(snapshot))
            await websocket.close(code=1000)
            return

        forward = asyncio.create_task(_forward(websocket, pubsub, submission_id, user_id))
        gone = asyncio.create_task(_wait_for_disconnect(websocket))
        finished, pending = await asyncio.wait({forward, gone}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        if forward in finished:
            forward.result()  # re-raises a failure, if there was one
    except (WebSocketDisconnect, RuntimeError):
        pass  # the browser left; nothing to do
    except (RedisError, OSError) as exc:
        logger.warning("live connection failed: %s", exc)
        with contextlib.suppress(Exception):
            await websocket.close(code=1011)
    finally:
        _active -= 1
        for resource in (pubsub, client):
            if resource is not None:
                with contextlib.suppress(Exception):
                    await close_pool(resource)