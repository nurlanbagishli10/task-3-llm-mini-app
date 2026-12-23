"""Claude through the official SDK. Optional: offered only when ANTHROPIC_API_KEY is set."""

from __future__ import annotations

import os

import anthropic

from ..errors import InputError, InvalidOutputError, RefusalError, ServiceError, SetupError, empty_output, truncated_output
from ..models import ReplyDraft, ReplyRequest
from ..prompts import SYSTEM_PROMPT, build_user_prompt

DEFAULT_MODEL = "claude-opus-5-6"
# Thinking tokens count towards this limit, so it is well above the size of a reply.
MAX_OUTPUT_TOKENS = 8000


class ClaudeProvider:
    label = "Claude API"

    def __init__(self, client: anthropic.Anthropic | None = None):
        self.model = os.getenv("CLAUDE_MODEL") or DEFAULT_MODEL
        key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
        if client is None and not key:
            raise SetupError("No Claude API key is set.", "Put ANTHROPIC_API_KEY in the .env file, or use the local model.")
        # The SDK already retries rate limits, overload and connection errors twice.
        self._client = client or anthropic.Anthropic(api_key=key, timeout=60.0)

    def complete(self, request: ReplyRequest, retry_note: str = "") -> str:
        response = self._send(build_user_prompt(request, retry_note))
        # Check why the model stopped before reading what it wrote.
        if response.stop_reason == "refusal":
            raise RefusalError(
                "The model declined to draft a reply to this email.",
                "Remove the sensitive part of the email, or write this reply yourself.",
            )
        if response.stop_reason == "max_tokens":
            raise truncated_output()
        if response.stop_reason != "end_turn":  # e.g. schema_enforcement_failed
            raise InvalidOutputError(
                "The model could not produce an answer in the expected shape.",
                "Your previous answer did not match the schema. Fill in every field.",
            )
        texts = [block.text for block in response.content if block.type == "text"]
        if not texts or not texts[-1].strip():
            raise empty_output()
        return texts[-1]

    def _send(self, user_prompt: str):
        try:
            return self._client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_OUTPUT_TOKENS,
                system=SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": ReplyDraft.model_json_schema()},
                },
                # If a safety classifier declines, the API itself tries the recommended other model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        # Most specific first: several of these are subclasses of later ones.
        except anthropic.AuthenticationError as error:
            raise SetupError("The Claude API key was not accepted.", "Check ANTHROPIC_API_KEY, then restart the app.") from error
        except anthropic.PermissionDeniedError as error:
            raise SetupError("This Claude API key may not be used for this request.", "Check the key's permissions in the Claude Console.") from error
        except anthropic.NotFoundError as error:
            raise SetupError(f"The model {self.model} was not found.", "Correct or remove CLAUDE_MODEL, then restart the app.") from error
        except (anthropic.EnforcedSpendLimitReachedError, anthropic.PaymentRequiredError) as error:
            raise SetupError("The Claude account has reached its spending limit or has a billing problem.", "Check billing in the Claude Console, or use the local model.") from error
        except anthropic.RateLimitError as error:
            raise ServiceError("Too many requests to Claude right now.", "Wait a minute and try again, or use the local model.") from error
        except anthropic.ContentTooLargeError as error:
            raise InputError("The email is too long for Claude.", "Remove quoted history and try again.") from error
        except (anthropic.APITimeoutError, anthropic.GatewayTimeoutError, anthropic.RequestTimeoutError) as error:
            raise ServiceError("Claude took too long to answer.", "Try again. A shorter email also helps.") from error
        except anthropic.APIConnectionError as error:
            raise ServiceError("Claude could not be reached.", "Check the internet connection, or use the local model.") from error
        except anthropic.InternalServerError as error:  # all 5xx, including 529 overloaded
            raise ServiceError("Claude is overloaded or temporarily down.", "Try again in a few minutes, or use the local model.") from error
        except anthropic.APIStatusError as error:
            raise ServiceError(f"Claude rejected the request (HTTP {error.status_code}).", "If CLAUDE_MODEL is set, remove it and restart the app.") from error
