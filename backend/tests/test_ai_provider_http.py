"""The real provider class, tested against a mocked HTTP server. No network, no real key."""

import json

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, settings
from app.models.ai_explanation import ExplanationSource, ReviewStatus
from app.models.submission import Verdict
from app.services import submission_runner
from app.services.ai_provider import (
    MAX_RESPONSE_BYTES,
    OpenAiCompatibleProvider,
    ProviderError,
    get_provider,
)
from test_ai_explanations import ai_json, by_source, rows, use_provider
from test_explanations_api import prepare_submission
from test_submission_runner import fake_grader, load, process

BASE = "https://api.example.test/openai/v1"
BASE_SETTINGS = {"database_url": "postgresql://x", "jwt_secret_key": "x" * 32}


def reply(content) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


def provider_with(handler, **overrides) -> OpenAiCompatibleProvider:
    params = {"base_url": BASE, "model": "test-model", "api_key": "SECRET-KEY", **overrides}
    return OpenAiCompatibleProvider(transport=httpx.MockTransport(handler), **params)


def call(provider: OpenAiCompatibleProvider) -> str:
    return provider.complete("SYS", "USR", timeout_seconds=5)


# ---------- the request we send ----------

def test_sends_a_correct_chat_completions_request() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=reply('{"ok": 1}'))

    assert call(provider_with(handler, max_output_tokens=300)) == '{"ok": 1}'
    assert seen["url"] == f"{BASE}/chat/completions"
    assert seen["auth"] == "Bearer SECRET-KEY"
    body = seen["body"]
    assert body["model"] == "test-model"
    assert body["messages"] == [
        {"role": "system", "content": "SYS"},
        {"role": "user", "content": "USR"},
    ]
    assert body["response_format"] == {"type": "json_object"}
    assert body["temperature"] <= 0.3 and body["max_tokens"] == 300


def test_json_mode_can_be_switched_off() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json=reply("{}"))

    call(provider_with(handler, json_mode=False))
    assert "response_format" not in seen["body"]


def test_no_authorization_header_without_a_key() -> None:
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json=reply("{}"))

    call(provider_with(handler, api_key=""))
    assert seen["auth"] is None


# ---------- everything that can go wrong ----------

@pytest.mark.parametrize("status", [401, 403, 404, 429, 500, 503])
def test_http_errors_become_provider_errors_without_leaking(status: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, text="SECRET-BODY SECRET-KEY")

    with pytest.raises(ProviderError) as caught:
        call(provider_with(handler))
    assert str(caught.value) == f"HTTP {status}"
    assert "SECRET" not in str(caught.value)


BAD_BODIES = {
    "not-json": httpx.Response(200, text="<html>oops</html>"),
    "no-choices": httpx.Response(200, json={"choices": []}),
    "no-message": httpx.Response(200, json={"choices": [{}]}),
    "content-wrong-type": httpx.Response(200, json=reply(5)),
    "content-null": httpx.Response(200, json=reply(None)),
    "content-blank": httpx.Response(200, json=reply("   ")),
}


@pytest.mark.parametrize("response", BAD_BODIES.values(), ids=BAD_BODIES.keys())
def test_malformed_http_bodies_become_provider_errors(response: httpx.Response) -> None:
    with pytest.raises(ProviderError):
        call(provider_with(lambda request: response))


@pytest.mark.parametrize(
    "error", [httpx.ReadTimeout("slow"), httpx.ConnectError("refused")], ids=["timeout", "connect"]
)
def test_network_failures_become_provider_errors(error: Exception) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise error

    with pytest.raises(ProviderError):
        call(provider_with(handler))


def test_redirects_are_not_followed() -> None:
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(302, headers={"location": "https://evil.example/steal"})

    with pytest.raises(ProviderError) as caught:
        call(provider_with(handler))
    assert str(caught.value) == "HTTP 302"
    assert requests == [f"{BASE}/chat/completions"]  # the redirect target was never contacted


def test_oversized_answers_are_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1))

    with pytest.raises(ProviderError):
        call(provider_with(handler))


def test_the_key_is_not_in_repr_or_str() -> None:
    provider = provider_with(lambda request: httpx.Response(200, json=reply("{}")))
    assert "SECRET-KEY" not in repr(provider) and "SECRET-KEY" not in str(provider)


def test_name_and_version_are_taken_from_the_configuration() -> None:
    handler = lambda request: httpx.Response(200, json=reply("{}"))  # noqa: E731
    default = provider_with(handler)
    assert (default.name, default.version) == ("test-model", "latest")
    pinned = provider_with(handler, model_version="2026-12")
    assert pinned.version == "2026-12"


# ---------- configuration rules ----------

@pytest.mark.parametrize(
    "url",
    ["http://api.example.com/v1", "ftp://api.example.com/v1", "https://user:pw@api.example.com/v1", "not a url"],
)
def test_unsafe_base_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(**BASE_SETTINGS, ai_base_url=url) #type: ignore 


@pytest.mark.parametrize(
    "url", ["https://api.example.com/v1/", "http://localhost:11434/v1", "http://127.0.0.1:11434/v1"]
)
def test_safe_base_urls_are_accepted(url: str) -> None:
    assert Settings(**BASE_SETTINGS, ai_base_url=url).ai_base_url == url.rstrip("/") #type: ignore 


def test_get_provider_builds_the_real_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ai_provider", "openai_compatible")
    monkeypatch.setattr(settings, "ai_base_url", BASE)
    monkeypatch.setattr(settings, "ai_model", "my-model")
    monkeypatch.setattr(settings, "ai_api_key", SecretStr("k"))
    provider = get_provider()
    assert isinstance(provider, OpenAiCompatibleProvider)
    assert provider.name == "my-model" and provider.base_url == BASE


@pytest.mark.parametrize(
    "base_url,model,key",
    [
        (BASE, "m", ""),  # a remote host needs a key
        ("", "m", "k"),
        (BASE, "", "k"),
        ("http://localhost:11434/v1", "", ""),  # local still needs a model name
    ],
    ids=["remote-without-key", "no-url", "no-model", "local-without-model"],
)
def test_an_incomplete_configuration_means_no_provider(
    monkeypatch: pytest.MonkeyPatch, base_url: str, model: str, key: str
) -> None:
    monkeypatch.setattr(settings, "ai_provider", "openai_compatible")
    monkeypatch.setattr(settings, "ai_base_url", base_url)
    monkeypatch.setattr(settings, "ai_model", model)
    monkeypatch.setattr(settings, "ai_api_key", SecretStr(key))
    assert get_provider() is None


# ---------- through the real explanation path ----------

def test_a_valid_http_answer_becomes_a_pending_ai_row(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    handler = lambda request: httpx.Response(200, json=reply(ai_json()))  # noqa: E731
    use_provider(monkeypatch, provider_with(handler, model_version="2026-12"))
    _, _, sid = prepare_submission()
    process(sid)
    ai = by_source(sid)[ExplanationSource.AI]
    assert (ai.model_name, ai.model_version) == ("test-model", "2026-12")
    assert ai.review_status == ReviewStatus.PENDING


def test_an_http_failure_falls_back_and_keeps_the_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(submission_runner, "grade_case", fake_grader(Verdict.WRONG_ANSWER))
    handler = lambda request: httpx.Response(429, text="slow down")  # noqa: E731
    use_provider(monkeypatch, provider_with(handler))
    _, _, sid = prepare_submission()
    process(sid)
    stored = rows(sid)
    assert len(stored) == 1
    assert stored[0].source == ExplanationSource.FALLBACK and stored[0].fallback_reason == "provider_error"
    assert load(sid)[0].final_verdict == Verdict.WRONG_ANSWER