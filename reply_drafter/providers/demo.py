"""Fills a fixed template. There is no model here, and the text says so."""

from __future__ import annotations

import json
import re

from ..language import detect_language
from ..models import ReplyRequest

NOTICE = "=== DEMO TEMPLATE, NOT WRITTEN BY A MODEL ==="
# On purpose: without a model there is nothing else that would show the "not in your input" check.
INVENTED_LINE = "(Demo: this invented date shows the check below: 15 January 2031.)"

_TEMPLATES = {
    "English": ("Hello,", "Thank you for your email.", "About your question", "answer", "Kind regards,", "your name"),
    "Azerbaijani": ("Salam,", "Məktubunuz üçün təşəkkür edirəm.", "Sualınız", "cavab", "Hörmətlə,", "adınız"),
    "Russian": ("Здравствуйте!", "Спасибо за ваше письмо.", "По вашему вопросу", "ответ", "С уважением,", "ваше имя"),
    "Turkish": ("Merhaba,", "E-postanız için teşekkür ederim.", "Sorunuz", "cevap", "Saygılarımla,", "adınız"),
}


class DemoProvider:
    label = "Demo (template, no model)"
    model = "none"

    def complete(self, request: ReplyRequest, retry_note: str = "") -> str:
        language = detect_language(request.email) if request.language == "Same as the email" else request.language
        hello, thanks, about, answer, regards, name = _TEMPLATES.get(language, _TEMPLATES["English"])
        questions = [q.strip() for q in re.findall(r"[^.!?\n]+\?", request.email)][:5]

        lines = [NOTICE, "", hello, "", thanks]
        answers = []
        for number, question in enumerate(questions, 1):
            placeholder = f"[{answer} {number}]"
            lines += ["", f"{about}: {question}", placeholder]
            answers.append({"question": question, "answer": placeholder, "sentence": placeholder})
        if request.facts.strip():
            lines += ["", request.facts.strip()]
        lines += ["", INVENTED_LINE, "", regards]
        lines.append(request.signature.strip() or f"[{name}]")

        return json.dumps(
            {
                "intent": "Not analysed in Demo mode",
                "urgency": "normal",
                "sentiment": "neutral",
                "suspicious": False,
                "questions": answers,
                "subject": "DEMO: Re: your email",
                "body": "\n".join(lines),
            },
            ensure_ascii=False,
        )
