import json

import pytest

EMAIL = "Hello, I ordered a desk (order 48213) on 3 March and paid 120 AZN. When will it arrive? Regards, Lena"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    """Empty values also win over a developer's own .env file."""
    for name in ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", "OLLAMA_MODEL", "OLLAMA_TIMEOUT", "OLLAMA_API_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    # Port 9 refuses connections, so a test can never reach a real Ollama server.
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:9")


def question(text, answer) -> dict:
    return {"question": text, "answer": answer, "sentence": f"Answer: {answer}."}


def draft_dict(**changes) -> dict:
    draft = {
        "intent": "Asks for a delivery date",
        "urgency": "normal",
        "sentiment": "neutral",
        "suspicious": False,
        "questions": [question("When will the desk arrive?", "[delivery date]")],
        "subject": "Your order 48213",
        "body": "Hello Lena,\n\nYour desk will arrive on [delivery date].\n\nRegards,\n[your name]",
    }
    return draft | changes


def draft_json(**changes) -> str:
    return json.dumps(draft_dict(**changes), ensure_ascii=False)


class FakeProvider:
    """Answers with the given texts in order; an exception in the list is raised."""

    label = "Fake"
    model = "fake-model"

    def __init__(self, *answers):
        self.answers = list(answers)
        self.notes = []

    def complete(self, request, retry_note=""):
        self.notes.append(retry_note)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
