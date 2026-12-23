from __future__ import annotations

from typing import Protocol

from ..models import ReplyRequest


class Provider(Protocol):
    """Returns the model's raw text, or raises a DraftError that a person can act on."""

    label: str
    model: str

    def complete(self, request: ReplyRequest, retry_note: str = "") -> str: ...
