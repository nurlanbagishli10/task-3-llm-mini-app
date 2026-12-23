"""Local model through Ollama. The default: free, no key, and the email stays on the machine."""

from __future__ import annotations

import os
from dataclasses import dataclass

import httpx
import ollama

from ..errors import ServiceError, SetupError, empty_output, truncated_output
from ..models import ReplyDraft, ReplyRequest
from ..prompts import SYSTEM_PROMPT, build_user_prompt

DEFAULT_HOST = "http://localhost:11434"
DEFAULT_MODEL = "gemma4:e2b"
# Set explicitly, because Ollama's default varies and longer input is cut without an error.
# 4096 keeps memory use low; the input limits in generator.py are chosen to fit it.
CONTEXT_TOKENS = 4096
MAX_OUTPUT_TOKENS = 1000
# The first call also loads the model from disk, which is slow on a laptop without a GPU.
DEFAULT_TIMEOUT_SECONDS = 300


@dataclass(frozen=True)
class OllamaStatus:
    ready: bool
    problem: SetupError | None = None


def _not_running(host: str) -> SetupError:
    return SetupError(
        f"Ollama is not answering at {host}.",
        "Start the Ollama app, or run `ollama serve` in a terminal. If it is not installed, get it from ollama.com/download.",
    )


def _not_pulled(model: str) -> SetupError:
    return SetupError(
        f"The model {model} is not downloaded yet.",
        f"Run `ollama pull {model}` in a terminal, then try again.",
    )


class OllamaProvider:
    label = "Local model (Ollama)"

    def __init__(self, client: ollama.Client | None = None):
        self.host = os.getenv("OLLAMA_HOST") or DEFAULT_HOST
        self.model = os.getenv("OLLAMA_MODEL") or DEFAULT_MODEL
        self.timeout = float(os.getenv("OLLAMA_TIMEOUT") or DEFAULT_TIMEOUT_SECONDS)
        self._client = client or ollama.Client(host=self.host, timeout=httpx.Timeout(self.timeout, connect=5))

    def status(self) -> OllamaStatus:
        """Is the server up and the model there? Asked on page load, so it must answer fast."""
        try:
            with_tag = self.model if ":" in self.model else f"{self.model}:latest"
            installed = {m.model for m in self._client.list().models}
        except (ConnectionError, httpx.HTTPError, ollama.ResponseError):
            return OllamaStatus(False, _not_running(self.host))
        if with_tag not in installed:
            return OllamaStatus(False, _not_pulled(self.model))
        return OllamaStatus(True)

    def complete(self, request: ReplyRequest, retry_note: str = "") -> str:
        try:
            response = self._client.chat(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": build_user_prompt(request, retry_note)},
                ],
                format=ReplyDraft.model_json_schema(),
                think=False,
                options={"temperature": 0.2, "seed": 7, "num_ctx": CONTEXT_TOKENS, "num_predict": MAX_OUTPUT_TOKENS},
            )
        except ollama.ResponseError as error:
            if error.status_code == 404:
                raise _not_pulled(self.model) from error
            raise ServiceError(
                f"Ollama could not run {self.model} (HTTP {error.status_code}).",
                "The computer may be out of memory. Close other programs, or set OLLAMA_MODEL to a smaller model.",
            ) from error
        except httpx.TimeoutException as error:
            raise ServiceError(
                f"The local model did not finish within {self.timeout:.0f} seconds.",
                "Try again: the first request also loads the model. If it stays slow, use a smaller model or raise OLLAMA_TIMEOUT.",
            ) from error
        except (ConnectionError, httpx.HTTPError) as error:
            raise _not_running(self.host) from error

        if response.done_reason == "length":
            raise truncated_output()
        if not (response.message.content or "").strip():
            raise empty_output()
        return response.message.content
