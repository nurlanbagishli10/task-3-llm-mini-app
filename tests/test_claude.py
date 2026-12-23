"""The real `anthropic` client against a fake HTTP server."""

import json

import anthropic
import httpx2
import pytest

from reply_drafter.errors import InputError, InvalidOutputError, RefusalError, ServiceError, SetupError
from reply_drafter.generator import draft_reply
from reply_drafter.models import ReplyRequest
from reply_drafter.providers import available_providers
from reply_drafter.providers.claude import ClaudeProvider

from .conftest import EMAIL, draft_json

REQUEST = ReplyRequest(EMAIL)
FAKE_KEY = "not-a-real-key"


def provider(handler, max_retries=0):
    http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return ClaudeProvider(anthropic.Anthropic(api_key=FAKE_KEY, http_client=http_client, max_retries=max_retries))


def message(*texts, stop_reason="end_turn"):
    body = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": [{"type": "text", "text": text} for text in texts],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    return lambda request: httpx2.Response(200, json=body)


def failure(status, kind="api_error", **details):
    # The key in the message proves that provider texts are not passed on to the page.
    error = {"type": kind, "message": f"secret {FAKE_KEY}"}
    if details:
        error["details"] = details
    return lambda request: httpx2.Response(status, json={"type": "error", "error": error})


def raising(error_class):
    def handler(request):
        raise error_class("network", request=request)

    return handler


def test_request_shape():
    sent, headers = {}, {}

    def handler(request):
        sent.update(json.loads(request.content))
        headers.update(request.headers)
        return message(draft_json())(request)

    assert draft_reply(REQUEST, provider(handler)).attempts == 1
    assert sent["model"] == "claude-opus-5-6" and sent["fallbacks"] == "default"
    assert sent["output_config"]["effort"] == "low" and sent["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    # The API rejects sampling parameters and forced tool use for this model.
    assert not {"temperature", "top_p", "tool_choice", "thinking"} & sent.keys()
    assert [m["role"] for m in sent["messages"]] == ["user"]


@pytest.mark.parametrize(
    "handler, error_type, words",
    [
        (failure(401, "authentication_error"), SetupError, "not accepted"),
        (failure(403, "permission_error"), SetupError, "may not be used"),
        (failure(404, "not_found_error"), SetupError, "was not found"),
        (failure(402, "billing_error"), SetupError, "billing"),
        (failure(429, "rate_limit_error"), ServiceError, "Too many requests"),
        (failure(429, "rate_limit_error", error_code="enforced_spend_limit_reached"), SetupError, "spending limit"),
        (failure(413, "request_too_large"), InputError, "too long"),
        (failure(400, "invalid_request_error"), ServiceError, "HTTP 400"),
        (failure(500), ServiceError, "temporarily down"),
        (failure(529, "overloaded_error"), ServiceError, "overloaded"),
        (failure(504, "timeout_error"), ServiceError, "too long to answer"),
        (raising(httpx2.ReadTimeout), ServiceError, "too long to answer"),
        (raising(httpx2.ConnectError), ServiceError, "could not be reached"),
        (message(stop_reason="refusal"), RefusalError, "declined"),
        (message("{", stop_reason="max_tokens"), InvalidOutputError, "cut off"),
        (message("{", stop_reason="schema_enforcement_failed"), InvalidOutputError, "expected shape"),
        (message(), InvalidOutputError, "empty"),
    ],
)
def test_failures_have_a_message_and_a_next_step(handler, error_type, words):
    with pytest.raises(error_type) as caught:
        provider(handler).complete(REQUEST)
    assert words in caught.value.message and caught.value.next_step
    assert FAKE_KEY not in caught.value.message + caught.value.next_step


def test_last_text_block_is_used():
    assert provider(message("partial", draft_json())).complete(REQUEST) == draft_json()


def test_rate_limit_is_retried_by_the_sdk_and_not_again_by_the_app():
    calls = []

    def handler(request):
        calls.append(1)
        error = {"type": "error", "error": {"type": "rate_limit_error", "message": ""}}
        return httpx2.Response(429, headers={"retry-after-ms": "1"}, json=error)

    with pytest.raises(ServiceError):
        draft_reply(REQUEST, provider(handler, max_retries=2))
    assert len(calls) == 3


def test_claude_is_offered_only_with_a_key(monkeypatch):
    assert available_providers() == ["ollama", "demo"]
    with pytest.raises(SetupError):
        ClaudeProvider()
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    assert available_providers() == ["ollama", "claude", "demo"]
