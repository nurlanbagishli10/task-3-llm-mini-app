"""Streamlit page. Run with: streamlit run app.py"""

from __future__ import annotations

from pathlib import Path
from typing import get_args

import streamlit as st
from dotenv import load_dotenv

from reply_drafter import render
from reply_drafter.copy_button import copy_button
from reply_drafter.errors import DraftError
from reply_drafter.generator import DraftResult, draft_reply, is_suspicious, review
from reply_drafter.models import Length, ReplyLanguage, ReplyRequest, Tone
from reply_drafter.providers import PROVIDERS, available_providers

load_dotenv(Path(__file__).parent / ".env")

SAMPLE_EMAIL = """\
Hi,

I ordered a standing desk from you (order 48213) and it arrived on Tuesday with a cracked top. \
I sent photos the same day and nobody has answered.

Can you replace the top, and how long will it take? I would also like to know if I can get part of \
the delivery fee back.

Regards,
Martin Hale"""
SAMPLE_FACTS = "We will replace the top free of charge."


@st.cache_resource(ttl=15, show_spinner=False)
def ollama_status():
    return PROVIDERS["ollama"]().status()


def load_sample() -> None:
    st.session_state.email = SAMPLE_EMAIL
    st.session_state.facts = SAMPLE_FACTS


def start() -> None:
    st.session_state.running = True


def choose_provider() -> str:
    status = ollama_status()
    if "provider" not in st.session_state:
        # Never fall back to Claude by itself: that would send the email to another company.
        st.session_state.provider = "ollama" if status.ready else "demo"
    names = available_providers()
    provider = st.radio("Written by", names, key="provider", format_func=lambda n: PROVIDERS[n].label, horizontal=True)
    if not status.ready and provider != "claude":
        st.warning(f"{status.problem.message} {status.problem.next_step}")
        if st.button("Check again"):
            ollama_status.clear()
            st.session_state.pop("provider")
            st.rerun()
    if provider == "demo":
        st.info("Demo fills a fixed template so you can see the page working. No model reads the email.")
    elif provider == "claude":
        st.caption("The email is sent to Anthropic's API. The local model keeps it on this computer.")
    return provider


def input_form() -> tuple[str, ReplyRequest]:
    provider = choose_provider()
    email = st.text_area("Email you received", key="email", height=260, placeholder="Paste the whole email here")
    st.button("Use a sample email", on_click=load_sample)
    facts = st.text_area(
        "Facts to use in the reply (optional)",
        key="facts",
        height=100,
        placeholder="For example: the refund is approved; delivery takes 3 days",
        help="The reply may only use facts from here and from the email. Anything else becomes a blank.",
    )
    tone_column, length_column = st.columns(2)
    tone = tone_column.selectbox("Tone", get_args(Tone))
    length = length_column.selectbox("Length", get_args(Length), index=1)
    language_column, name_column = st.columns(2)
    language = language_column.selectbox("Reply language", get_args(ReplyLanguage))
    signature = name_column.text_input("Sign as (optional)", max_chars=80)
    st.button("Draft reply", type="primary", on_click=start, disabled=st.session_state.running, width="stretch")
    return provider, ReplyRequest(email, facts, signature, tone, length, language)


def run(provider_name: str, request: ReplyRequest) -> None:
    provider_class = PROVIDERS[provider_name]
    st.session_state.pop("error", None)
    try:
        with st.spinner(f"{provider_class.label} is writing. A local model can take a minute or more."):
            provider = provider_class()
            result = draft_reply(request, provider)
        st.session_state.result = (result, request, provider_name, provider.model)
        st.session_state.subject = result.draft.subject
        st.session_state.body = result.draft.body
    except DraftError as error:
        st.session_state.error = (error.message, error.next_step)
    finally:
        st.session_state.running = False
    st.rerun()


def show_empty() -> None:
    st.html(
        '<div class="empty"><p>Your draft will appear here.</p>'
        '<p>Facts the model does not have are left as <mark class="blank">[blanks]</mark> for you to fill in.</p>'
        '<p>Numbers, dates, links and addresses that are not in the email or your facts are '
        '<mark class="check">marked</mark> so you can check them.</p></div>'
    )


def show_review(subject: str, body: str, result: DraftResult, request: ReplyRequest) -> None:
    subject_review = review(subject, request, result.draft)
    body_review = review(body, request, result.draft)
    blanks = list(dict(subject_review.blanks + body_review.blanks).items())
    unsupported = subject_review.unsupported + body_review.unsupported
    senders_links = subject_review.senders_links + body_review.senders_links

    # If the reply still writes around a gap, say so instead of hiding it.
    dropped = [result.draft.missing_facts[gap] for gap in result.draft.gaps_left_out]

    draft_tab, edit_tab = st.tabs(["Draft", "Edit"])
    with draft_tab:
        names = [placeholder for placeholder, _ in blanks]
        st.html(
            render.sheet(
                render.highlight(subject, names, subject_review.unsupported + subject_review.senders_links),
                render.highlight(body, names, body_review.unsupported + body_review.senders_links),
            )
        )
    with edit_tab:
        # These widgets own the text; the Draft tab and the lists follow every edit.
        st.text_input("Subject", key="subject")
        st.text_area("Reply", key="body", height=380)

    text = f"Subject: {subject}\n\n{body}\n"
    copy_column, download_column = st.columns(2)
    with copy_column:
        copy_button(text)
    download_column.download_button("Download .txt", text, "reply.txt", "text/plain", width="stretch")

    if not blanks and not unsupported and not senders_links and not dropped:
        st.success("No blanks left and nothing flagged. The checks cannot judge plain words, so read it once before sending.")
    if blanks:
        st.markdown(f"**Fill in before sending ({len(blanks)})**")
        st.html(render.blanks_list(blanks))
    if unsupported:
        st.markdown(f"**Not in your input: check this ({len({d.text for d in unsupported})})**")
        st.html(render.details_list(unsupported))
    if senders_links:
        st.markdown("**Links and addresses copied from the sender: do you want to repeat them?**")
        st.html(render.details_list(senders_links))
    if dropped:
        st.markdown("**Asked by the sender, but not answered in the reply**")
        st.html(render.text_list(dropped))


def show_result() -> None:
    result, request, provider_name, model = st.session_state.result
    draft = result.draft
    if provider_name == "demo":
        st.warning("Demo template. No model wrote or analysed this.")
    elif is_suspicious(request, draft):
        st.error("This email looks like spam, phishing or an attempt to give orders to the assistant. Do not open its links, and check the draft for anything the sender planted.")

    show_review(st.session_state.subject, st.session_state.body, result, request)

    if provider_name != "demo":
        with st.expander("What the model understood", expanded=True):
            st.html(
                render.analysis(
                    [("Intent", draft.intent), ("Urgency", draft.urgency.capitalize()), ("Mood", draft.sentiment.capitalize())]
                )
            )
            if draft.questions:
                st.markdown("Questions from the sender")
                st.html(render.text_list([q.question for q in draft.questions]))
        retried = " The first answer had a problem, so it was asked twice." if result.attempts > 1 else ""
        st.caption(f"Written by {model}.{retried} It can be wrong: read the draft before you send it.")


def main() -> None:
    st.set_page_config(page_title="Reply drafter", page_icon=":material/mail:", layout="wide")
    st.session_state.setdefault("running", False)
    # Keep the edited text in the session even in runs that do not draw the editor.
    for key in ("subject", "body"):
        if key in st.session_state:
            st.session_state[key] = st.session_state[key]
    st.html(render.STYLES)
    st.title("Reply drafter", anchor=False)
    st.markdown("Paste an email and get a reply that leaves blanks where it does not know, instead of guessing.")

    left, right = st.columns([5, 6], gap="large")
    with left:
        provider_name, request = input_form()
    with right:
        if st.session_state.running:
            run(provider_name, request)
        if "error" in st.session_state:
            message, next_step = st.session_state.error
            st.error(f"**{message}** {next_step}")
        if "result" in st.session_state:
            show_result()
        elif "error" not in st.session_state:
            show_empty()


main()
