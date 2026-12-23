"""A copy button. Streamlit has none for plain text, so this is a few lines of JavaScript.

The reply travels in `data` and is only handed to the clipboard, never written into the page.
"""

from __future__ import annotations

import streamlit as st

_HTML = '<button type="button">Copy reply</button>'
_CSS = """
button { width: 100%; min-height: 2.5rem; font: inherit; font-size: .875rem; color: var(--st-text-color); cursor: pointer;
         background: var(--st-background-color); border: 1px solid var(--st-border-color);
         border-radius: var(--st-button-radius); }
button:hover { border-color: var(--st-primary-color); color: var(--st-primary-color); }
button:focus-visible { outline: 3px solid var(--st-primary-color); outline-offset: 2px; }
"""
_JS = """
export default function ({ data, parentElement }) {
  const button = parentElement.querySelector("button");
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(data);
      button.textContent = "Copied";
    } catch {
      // Browsers allow the clipboard only on https and localhost.
      button.textContent = "Copy blocked by the browser; use Download";
    }
    setTimeout(() => { button.textContent = "Copy reply"; }, 2500);
  };
}
"""

_component = st.components.v2.component("reply_copy_button", html=_HTML, css=_CSS, js=_JS)


def copy_button(text: str) -> None:
    _component(data=text, key="copy_reply")
