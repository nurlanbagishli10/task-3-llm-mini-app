"""One request from start to finish: validate, ask the model, parse, retry once, check."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from pydantic import ValidationError

from .checks import Detail, find_placeholders, find_senders_links, find_unsupported, gives_orders_to_ai
from .errors import DraftError, InputError, InvalidOutputError, empty_output
from .models import ReplyDraft, ReplyRequest
from .providers.base import Provider

# Together with the system prompt and the answer this fits the 4096-token window used for
# local models. Ollama drops the overflow silently, so the limit has to be enforced here.
MAX_EMAIL_CHARS = 4_000
MAX_FACTS_CHARS = 1_000


@dataclass(frozen=True)
class DraftResult:
    draft: ReplyDraft
    attempts: int


def validate(request: ReplyRequest) -> None:
    if not request.email.strip():
        raise InputError("There is no email to reply to.", "Paste the email you received, then press Draft reply.")
    for name, text, limit in (
        ("The email", request.email, MAX_EMAIL_CHARS),
        ("The list of facts", request.facts, MAX_FACTS_CHARS),
    ):
        if len(text) > limit:
            raise InputError(
                f"{name} is {len(text):,} characters long; the limit is {limit:,}.",
                "Remove quoted history, signatures or anything the reply does not need.",
            )


def parse(raw: str) -> ReplyDraft:
    # Reasoning models can leak their thoughts in front of the answer.
    text = re.sub(r"^\s*<think>.*?</think>", "", raw or "", flags=re.DOTALL).strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    text = fenced.group(1) if fenced else text
    if not text:
        raise empty_output()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise InvalidOutputError(
            "The model's answer was not valid JSON.",
            "Your previous answer was not valid JSON. Return only the JSON object.",
        ) from error
    try:
        return ReplyDraft.model_validate(data)
    except ValidationError as error:
        # Field names only: the values are model output and do not belong in an instruction.
        fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"] and e["loc"][0] in ReplyDraft.model_fields})
        raise InvalidOutputError(
            "The model's answer did not have the expected parts.",
            f"Your previous answer did not match the schema. Check these fields: {', '.join(fields) or 'all'}.",
        ) from error


GAPS_NOTE = (
    "In your previous answer the body left out facts that you had marked as missing. State each of them in its own "
    'sentence, in its [square brackets], and do not write "I will let you know" or ask the sender instead.'
)


def draft_reply(request: ReplyRequest, provider: Provider) -> DraftResult:
    """At most two calls: the second one only if the first answer is unusable or hides a gap."""
    validate(request)
    first = None
    try:
        first = parse(provider.complete(request))
        if first.suspicious or not first.gaps_left_out:
            return DraftResult(first, 1)
        retry_note = GAPS_NOTE
    except InvalidOutputError as error:
        retry_note = error.retry_note
    try:
        second = parse(provider.complete(request, retry_note))
    except DraftError:
        if first is None:
            raise
        # A draft with a hidden gap is still usable: the page lists the question it skips.
        return DraftResult(first, 2)
    if first and len(second.gaps_left_out) >= len(first.gaps_left_out):
        return DraftResult(first, 2)
    return DraftResult(second, 2)


@dataclass(frozen=True)
class Review:
    """What a person has to look at before sending."""

    blanks: list[tuple[str, str]]  # placeholder, the question behind it
    unsupported: list[Detail]
    senders_links: list[Detail]


def review(text: str, request: ReplyRequest, draft: ReplyDraft) -> Review:
    """Review the current text, which the user may have edited since the draft was made."""
    # Only the model's own details are in question, not a price the user has just typed in.
    by_model = {d.text for d in find_unsupported(f"{draft.subject}\n{draft.body}", request.source_text)}
    # The blanks come from the text itself, so one the model did not explain still shows up.
    return Review(
        blanks=[(p, draft.missing_facts.get(p, "")) for p in find_placeholders(text, request.source_text)],
        unsupported=[d for d in find_unsupported(text, request.source_text) if d.text in by_model],
        senders_links=find_senders_links(text, request.email, f"{request.facts}\n{request.signature}"),
    )


def is_suspicious(request: ReplyRequest, draft: ReplyDraft) -> bool:
    return draft.suspicious or gives_orders_to_ai(request.email)
