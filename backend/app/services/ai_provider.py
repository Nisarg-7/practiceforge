"""The AI provider interface. The grading code depends on this, never on one hosted service.

Providers only turn (system, user) text into reply text. Validation, timeouts, limits and
fallbacks live in explanations.py.

- FakeProvider: scripted answers for tests and a local demo (development only).
- OpenAiCompatibleProvider: any host that offers POST {base_url}/chat/completions
  (Groq, Gemini's compatibility endpoint, OpenRouter, Ollama...). Changing host = changing .env.
"""

import json
import logging
import time
from typing import Protocol
from urllib.parse import urlparse

import httpx

from app.core.config import LOCAL_HOSTS, settings

logger = logging.getLogger(__name__)

MAX_RESPONSE_BYTES = 200_000


class ProviderError(Exception):
    """The provider could not answer. The message never contains the response body or the key."""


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


class OpenAiCompatibleProvider:
    """Calls POST {base_url}/chat/completions. Never logs prompts, answers or the key."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        model_version: str = "latest",
        json_mode: bool = True,
        max_output_tokens: int = 800,
        transport: httpx.BaseTransport | None = None,  # tests pass httpx.MockTransport
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.name = model[:100]
        self.version = model_version[:50]
        self.json_mode = json_mode
        self.max_output_tokens = max_output_tokens
        self._api_key = api_key
        self._transport = transport

    def __repr__(self) -> str:  # the key must never appear in logs or tracebacks
        return f"OpenAiCompatibleProvider(model={self.model!r}, base_url={self.base_url!r})"

    def complete(self, system: str, user: str, *, timeout_seconds: float) -> str:
        headers = {"Content-Type": "application/json"}
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"
        body: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,  # low: we want steady, factual help
            "max_tokens": self.max_output_tokens,
        }
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}

        try:
            # Security: redirects are not followed, so a redirect cannot carry the key elsewhere.
            with httpx.Client(
                timeout=timeout_seconds, follow_redirects=False, transport=self._transport
            ) as client:
                response = client.post(f"{self.base_url}/chat/completions", headers=headers, json=body)
        except httpx.TimeoutException:
            raise ProviderError("timeout") from None
        except httpx.HTTPError:
            raise ProviderError("network error") from None

        if response.status_code != 200:
            # Only the status code is kept: the body may echo the prompt, and the key is never in it.
            raise ProviderError(f"HTTP {response.status_code}")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise ProviderError("response too large")
        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError):
            raise ProviderError("unexpected response shape") from None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("empty answer")
        return content


def get_provider() -> AiProvider | None:
    """The configured provider, or None (template explanations only)."""
    if settings.ai_provider == "fake":
        if settings.app_env != "development":
            # Security: a canned provider must never run outside local development.
            logger.warning("AI_PROVIDER=fake ignored because APP_ENV is not 'development'")
            return None
        return FakeProvider()

    if settings.ai_provider == "openai_compatible":
        key = settings.ai_api_key.get_secret_value()
        local = urlparse(settings.ai_base_url).hostname in LOCAL_HOSTS
        if not settings.ai_base_url or not settings.ai_model or (not key and not local):
            logger.warning(
                "AI_PROVIDER=openai_compatible needs AI_BASE_URL, AI_MODEL and (unless local) AI_API_KEY"
            )
            return None
        return OpenAiCompatibleProvider(
            base_url=settings.ai_base_url,
            model=settings.ai_model,
            api_key=key,
            model_version=settings.ai_model_version,
            json_mode=settings.ai_json_mode,
            max_output_tokens=settings.ai_max_output_tokens,
        )
    return None