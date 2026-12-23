"""Every failure the app can show: what happened, and what to do next.

The texts are written here and never copied from a provider's response, so an
API key or a piece of the email cannot reach the page through an error.
"""

from __future__ import annotations


class DraftError(Exception):
    def __init__(self, message: str, next_step: str):
        super().__init__(message)
        self.message = message
        self.next_step = next_step


class InputError(DraftError):
    """The user's input cannot be sent as it is."""


class SetupError(DraftError):
    """Something must be installed, started or configured first."""


class ServiceError(DraftError):
    """The provider was reached, or should have been, but gave no answer."""


class RefusalError(DraftError):
    """The model declined to answer."""


class InvalidOutputError(DraftError):
    """The model answered with something unusable. The only error worth one more try.

    `retry_note` tells the model what was wrong with its first answer.
    """

    def __init__(self, message: str, retry_note: str):
        super().__init__(
            message,
            "Press Draft reply to try again. If it keeps happening, shorten the email or use a larger model.",
        )
        self.retry_note = retry_note


def empty_output() -> InvalidOutputError:
    return InvalidOutputError(
        "The model returned an empty answer.",
        "Your previous answer was empty. Return the complete JSON object.",
    )


def truncated_output() -> InvalidOutputError:
    return InvalidOutputError(
        "The model's answer was cut off before it was finished.",
        "Your previous answer was too long and was cut off. Write a shorter reply and do not repeat yourself.",
    )
