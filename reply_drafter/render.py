"""Turns model output into HTML that is safe to show.

Everything is escaped first; the only tags in the result are written here. The text is
never treated as Markdown, so a reply cannot load an image or hide a link.
"""

from __future__ import annotations

import re
from html import escape

from .checks import Detail

STYLES = """
<style>
.sheet { border: 1px solid #C3CFDB; border-top: 3px solid #1F4E8C; padding: 1.25rem 1.4rem 1.5rem;
         line-height: 1.6; overflow-wrap: anywhere; }
.sheet .subject { font-weight: 600; font-size: 1.1rem; margin: 0 0 .9rem; padding-bottom: .8rem;
                  border-bottom: 1px solid #DDE5EC; }
.sheet .body { white-space: pre-wrap; margin: 0; max-width: 72ch; }
mark { color: inherit; padding: .05em .2em; }
mark.blank { background: #FFE58A; }
mark.check { background: #FBDCD8; text-decoration: underline wavy #B3261E 1px; text-underline-offset: 3px; }
.sheet, .checklist, .facts, .empty { font-size: .95rem; }
/* !important: Streamlit indents every list it finds. */
.checklist { margin: 0 !important; padding: 0 !important; list-style: none !important; }
.checklist li { margin: 0 !important; padding: .45rem 0; border-bottom: 1px solid #DDE5EC; overflow-wrap: anywhere; }
.checklist li:last-child { border-bottom: 0; }
.checklist .why { color: #4A5B6B; }
.facts { display: grid; grid-template-columns: max-content 1fr; gap: .35rem 1rem; margin: 0 !important; padding: 0 !important; }
.facts dt { color: #4A5B6B; }
.facts dt, .facts dd { margin: 0 !important; } .facts dd { overflow-wrap: anywhere; }
.empty { border: 1px dashed #9FB0C0; padding: 1.5rem 1.4rem; color: #3B4A58; line-height: 1.6; }
.empty p { margin: 0 0 .8rem; } .empty p:last-child { margin: 0; }
</style>
"""


def highlight(text: str, blanks: list[str], unsupported: list[Detail]) -> str:
    spans = [(m.start(), m.end(), "blank") for p in blanks for m in re.finditer(re.escape(p), text)]
    spans += [(d.start, d.end, "check") for d in unsupported]
    parts, position = [], 0
    for start, end, css_class in sorted(spans):
        parts.append(escape(text[position:start]))
        parts.append(f'<mark class="{css_class}">{escape(text[start:end])}</mark>')
        position = end
    parts.append(escape(text[position:]))
    return "".join(parts)


def sheet(subject_html: str, body_html: str) -> str:
    return f'<div class="sheet"><p class="subject">{subject_html}</p><p class="body">{body_html}</p></div>'


def blanks_list(blanks: list[tuple[str, str]]) -> str:
    items = "".join(
        f'<li><mark class="blank">{escape(p)}</mark> <span class="why">{escape(needed)}</span></li>' for p, needed in blanks
    )
    return f'<ul class="checklist">{items}</ul>'


def details_list(details: list[Detail]) -> str:
    unique = {d.text: d.kind for d in details}
    items = "".join(
        f'<li><mark class="check">{escape(text)}</mark> <span class="why">{escape(kind)}</span></li>'
        for text, kind in unique.items()
    )
    return f'<ul class="checklist">{items}</ul>'


def analysis(rows: list[tuple[str, str]]) -> str:
    items = "".join(f"<dt>{escape(name)}</dt><dd>{escape(value)}</dd>" for name, value in rows)
    return f'<dl class="facts">{items}</dl>'


def text_list(items: list[str]) -> str:
    return '<ul class="checklist">' + "".join(f"<li>{escape(item)}</li>" for item in items) + "</ul>"
