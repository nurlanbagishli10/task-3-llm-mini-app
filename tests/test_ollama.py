"""The real `ollama` client against a fake HTTP server, so its own errors are exercised too."""

import json

import httpx
import ollama
import pytest

from reply_drafter.errors import InvalidOutputError, ServiceError, SetupError
from reply_drafter.generator import draft_reply
from reply_drafter.models import ReplyDraft, ReplyRequest
from reply_drafter.providers.ollama_local import OllamaProvider

from .conftest import EMAIL, draft_json

REQUEST = ReplyRequest(EMAIL)


def provider(handler):
    return OllamaProvider(ollama.Client(host="http://fake", transport=httpx.MockTransport(handler)))


def answer(content, done_reason="stop", **message):
    message = {"role": "assistant", "content": content, **message}
    body = {"model": "m", "done": True, "done_reason": done_reason, "message": message}
    return lambda request: httpx.Response(200, json=body)


def raising(error):
    def handler(request):
        raise error

    return handler


def test_request_sets_schema_window_and_low_temperature(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "some-model:4b")
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return answer(draft_json())(request)

    assert draft_reply(REQUEST, provider(handler)).attempts == 1
    assert sent["model"] == "some-model:4b"
    assert sent["format"] == ReplyDraft.model_json_schema()
    assert sent["options"]["num_ctx"] == 4096 and sent["options"]["temperature"] <= 0.3
    assert sent["think"] is False and sent["stream"] is False


@pytest.mark.parametrize(
    "handler, error_type, next_step",
    [
        (raising(httpx.ConnectError("refused")), SetupError, "ollama serve"),
        (raising(httpx.ReadError("reset")), SetupError, "ollama serve"),
        (raising(httpx.ReadTimeout("slow")), ServiceError, "OLLAMA_TIMEOUT"),
        (lambda r: httpx.Response(404, json={"error": "model not found"}), SetupError, "ollama pull tiny:1b"),
        (lambda r: httpx.Response(500, json={"error": "out of memory"}), ServiceError, "smaller model"),
        (answer("{", done_reason="length"), InvalidOutputError, "again"),
        (answer(""), InvalidOutputError, "again"),
        (answer("", thinking="Let me think"), InvalidOutputError, "again"),
    ],
    ids=["not running", "connection lost", "timeout", "not pulled", "server error", "truncated", "empty", "only thoughts"],
)
def test_failures_have_a_message_and_a_next_step(monkeypatch, handler, error_type, next_step):
    monkeypatch.setenv("OLLAMA_MODEL", "tiny:1b")
    with pytest.raises(error_type) as caught:
        provider(handler).complete(REQUEST)
    assert caught.value.message and next_step in caught.value.next_step


@pytest.mark.parametrize(
    "configured, installed, ready",
    [("tiny:1b", ["tiny:1b"], True), ("tiny", ["tiny:latest"], True), ("tiny:1b", ["tiny:3b"], False)],
)
def test_status_checks_that_the_model_is_there(monkeypatch, configured, installed, ready):
    monkeypatch.setenv("OLLAMA_MODEL", configured)
    models = {"models": [{"model": name} for name in installed]}
    assert provider(lambda r: httpx.Response(200, json=models)).status().ready is ready


def test_status_when_the_server_is_down():
    status = provider(raising(httpx.ConnectError("refused"))).status()
    assert not status.ready and "ollama serve" in status.problem.next_step
