"""The AI provider interface. The grading code depends on this, never on one hosted service.

Day 27 adds a real provider next to FakeProvider. A provider only turns (system, user) text
into reply text. Validation, timeouts, limits and fallbacks live in explanations.py.
"""

import json
import logging
import time
from typing import Protocol

from app.core.config import settings

logger = logging.getLogger(__name__)


class ProviderError(Exception):
    """The provider could not answer (network, quota, bad status...)."""


class AiProvider(Protocol):
    name: str  # stored with every explanation
    version: str

    def complete(self, system: str, user: str, *, timeout_seconds: float) -> str:
        """Return the model's raw reply text. Raise ProviderError on failure."""
        ...


DEFAULT_FAKE_RESPONSE = json.dumps(
    {
        "explanation": (
            "This is a demo explanation from the fake provider. Compare your program's output "
            "with the expected output on the failed test, line by line."
        ),
        "hint": "Trace your code by hand on the failing input and check each step.",
        "confidence": 0.9,
    }
)


class FakeProvider:
    """A scripted provider for tests and for trying the flow locally (development only)."""

    name = "fake"
    version = "1"

    def __init__(
        self,
        response: str | None = None,
        *,
        delay: float = 0.0,
        error: Exception | None = None,
    ) -> None:
        self.response = DEFAULT_FAKE_RESPONSE if response is None else response
        self.delay = delay
        self.error = error
        self.calls: list[tuple[str, str]] = []  # (system, user) of every call

    def complete(self, system: str, user: str, *, timeout_seconds: float) -> str:
        self.calls.append((system, user))
        if self.delay:
            time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return self.response


def get_provider() -> AiProvider | None:
    """The configured provider, or None (template explanations only)."""
    if settings.ai_provider == "fake":
        if settings.app_env != "development":
            # Security: a canned provider must never run outside local development.
            logger.warning("AI_PROVIDER=fake ignored because APP_ENV is not 'development'")
            return None
        return FakeProvider()
    return None