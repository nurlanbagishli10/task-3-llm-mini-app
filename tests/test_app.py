"""The page itself, run headless with Streamlit's AppTest."""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from reply_drafter import providers
from reply_drafter.errors import ServiceError
from reply_drafter.providers.ollama_local import OllamaStatus

from .conftest import EMAIL, FakeProvider, draft_json

APP = str(Path(__file__).parent.parent / "app.py")


def page_html(app):
    return "\n".join(element.proto.body for element in app.get("html"))


def button(app, label):
    return next(b for b in app.button if b.label == label)


@pytest.fixture(autouse=True)
def fresh_status_cache():
    st.cache_resource.clear()


@pytest.fixture
def open_with_model(monkeypatch):
    """Opens the page with a fake local model that gives these answers, one per click."""

    def open_page(*answers):
        remaining = list(answers)

        class Fake(FakeProvider):
            label = "Local model (Ollama)"

            def __init__(self):
                super().__init__()
                self.answers = remaining

            def status(self):
                return OllamaStatus(True)

        monkeypatch.setitem(providers.PROVIDERS, "ollama", Fake)
        return AppTest.from_file(APP, default_timeout=20).run()

    return open_page


def test_without_ollama_the_page_opens_in_demo_and_says_why():
    app = AppTest.from_file(APP, default_timeout=20).run()
    assert not app.exception
    assert app.radio[0].value == "demo"
    assert "ollama serve" in app.warning[0].value
    assert "Your draft will appear here" in page_html(app)

    button(app, "Use a sample email").click().run()
    button(app, "Draft reply").click().run()
    assert not app.exception
    assert "Demo template. No model wrote or analysed this." in [w.value for w in app.warning]
    assert "DEMO TEMPLATE" in app.text_area(key="body").value
    assert '<mark class="check">15 January 2031</mark>' in page_html(app)
    assert not app.expander  # no analysis is shown, because none was made


def test_draft_edit_and_review(open_with_model):
    app = open_with_model(draft_json(body="It costs 45 AZN. It arrives on [delivery date]."))
    assert app.radio[0].value == "ollama"
    app.text_area(key="email").input(EMAIL)
    button(app, "Draft reply").click().run()
    html = page_html(app)
    assert '<mark class="blank">[delivery date]</mark>' in html and '<mark class="check">45 AZN</mark>' in html

    app.text_area(key="body").input("It arrives soon.").run()
    assert "<mark" not in page_html(app)
    assert app.success


def test_a_question_the_reply_dodges_is_listed(open_with_model):
    dodge = draft_json(body="We will let you know.")
    app = open_with_model(dodge, dodge)
    app.text_area(key="email").input(EMAIL)
    button(app, "Draft reply").click().run()
    assert any("not answered in the reply" in m.value for m in app.markdown)
    assert not app.success


def test_error_keeps_the_previous_draft_and_the_button_works_again(open_with_model):
    app = open_with_model(draft_json(), ServiceError("It broke.", "Try later."))
    app.text_area(key="email").input(EMAIL)
    button(app, "Draft reply").click().run()
    button(app, "Draft reply").click().run()
    assert "It broke." in app.error[0].value and "Try later." in app.error[0].value
    assert "delivery date" in app.text_area(key="body").value
    assert not button(app, "Draft reply").disabled


def test_empty_email_and_suspicious_email(open_with_model):
    app = open_with_model(draft_json(suspicious=True))
    button(app, "Draft reply").click().run()
    assert "no email to reply to" in app.error[0].value
    app.text_area(key="email").input("You won! Click here").run()
    button(app, "Draft reply").click().run()
    assert "looks like spam" in app.error[0].value
