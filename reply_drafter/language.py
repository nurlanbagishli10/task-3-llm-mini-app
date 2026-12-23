"""Rough language detection by letters and common words. Used by Demo and by the evaluation."""

from __future__ import annotations

import re

_COMMON_WORDS = {
    "English": "the and you your for is are we to of with this that have our please can will not thank",
    "Turkish": "ve bir bu için ile değil lütfen teşekkür teşekkürler ederim sayın merhaba size sizin saygılarımla olarak var yok mı ne",
    "Azerbaijani": "və bir bu üçün ilə deyil zəhmət təşəkkür edirəm hörmətli salam sizin sizə hörmətlə olaraq var yox xahiş nə",
}


def detect_language(text: str) -> str:
    text = text.replace("İ", "i").lower()
    letters = re.findall(r"[^\W\d_]", text)
    if not letters:
        return "Unknown"
    if sum("а" <= c <= "я" or c == "ё" for c in letters) > len(letters) / 2:
        return "Russian"
    words = re.findall(r"[^\W\d_]+", text)
    scores = {lang: sum(w in common.split() for w in words) for lang, common in _COMMON_WORDS.items()}
    # Turkish has no ə, so it settles the closest pair.
    if text.count("ə") > len(letters) * 0.01:
        scores["Azerbaijani"] += scores["Turkish"] + 1
        scores["Turkish"] = 0
    best = max(scores, key=scores.get)
    return best if scores[best] else "Unknown"
