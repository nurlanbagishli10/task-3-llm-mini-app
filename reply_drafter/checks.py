"""Deterministic checks on the reply. No model is involved, so they cannot be talked out of it.

`find_unsupported` lists details in the reply that the user never supplied. It compares
values, not strings: 1,250.00 equals 1250, "3 pm" equals 15:00, and "24 dekabr" equals
"24 December". It checks details written with digits, weekday names, links and emails;
it cannot judge a claim made in plain words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

PLACEHOLDER = re.compile(r"\[[^\[\]\n]{2,80}\]")

# Word stems, so that suffixes in Azerbaijani, Turkish and Russian still match.
_MONTHS = {
    1: r"january|yanvar|ocak|ocağ|январ",
    2: r"february|fevral|şubat|феврал",
    3: r"march|mart|март",
    4: r"april|aprel|nisan|апрел",
    5: r"may(?!be)|мая|май|мае",
    6: r"june|iyun|haziran|июн",
    7: r"july|iyul|temmuz|июл",
    8: r"august|avqust|ağustos|август",
    9: r"september|sentyabr|eylül|сентябр",
    10: r"october|oktyabr|ekim|октябр",
    11: r"november|noyabr|kasım|ноябр",
    12: r"december|dekabr|aralı[kğ]|декабр",
}
_MONTH_SHORT = {m: i for i, m in enumerate("jan feb mar apr - jun jul aug sep oct nov dec".split(), 1)}
# Longer names first: "cümə axşamı" (Thursday) contains "cümə" (Friday).
_WEEKDAYS = [
    (1, r"monday|bazar ertəsi|pazartesi|понедельник"),
    (2, r"tuesday|çərşənbə axşamı|salı|вторник"),
    (4, r"thursday|cümə axşamı|perşembe|четверг"),
    (3, r"wednesday|çərşənbə|çarşamba|сред[ауы]"),
    (6, r"saturday|şənbə|cumartesi|суббот"),
    (5, r"friday|cümə|cuma|пятниц"),
    (7, r"sunday|bazar günü|pazar günü|воскресень"),
]
_CURRENCIES = {
    "USD": r"\$|usd|dollars?|dollar|долл",
    "EUR": r"€|eur|euros?|avro|евро",
    "GBP": r"£|gbp|pounds?",
    "AZN": r"₼|azn|manat|манат",
    "RUB": r"₽|rub|руб|rubl",
    "TRY": r"₺|tl|try|lira|лир",
}

_NUM = r"(?<![\d.,])(?:\d{1,3}(?:[ \u00a0.,']\d{3})+(?!\d)(?:[.,]\d{1,2}(?!\d))?|\d+(?:[.,]\d+)?)"
_MONTH_WORD = (
    "(?:(?:" + "|".join(_MONTHS.values()) + r")\w{0,5}|(?:jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.?(?!\w))"
)
_CURRENCY_WORD = "(?:" + "|".join(_CURRENCIES.values()) + ")"

# Order matters: each match is blanked out, so "15:00" is a time and not two numbers.
_PATTERNS = [
    ("email address", r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    ("link", r"(?:https?://|www\.)[^\s<>\"']+|\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|az|ru|tr|co|info|app|dev)\b(?:/[^\s<>\"']*)?"),
    ("date", r"\b\d{4}-\d{1,2}-\d{1,2}\b|\b\d{1,2}([./-])\d{1,2}\1\d{2,4}\b"),
    ("date", rf"\b\d{{1,2}}(?:st|nd|rd|th|-\w{{1,4}})?\s+(?:of\s+)?{_MONTH_WORD}(?:,?\s+\d{{4}})?\b"),
    ("date", rf"\b{_MONTH_WORD}\s+\d{{1,2}}(?!\d|:)(?:st|nd|rd|th)?(?:,?\s+\d{{4}}\b)?"),
    ("time", r"\b\d{1,2}[:.]\d{2}\s?[ap]\.?m\b|\b\d{1,2}\s?[ap]\.?m\b|\b(?:[01]?\d|2[0-3]):[0-5]\d\b"),
    ("amount", rf"(?:[$€£₼₽₺]|\b(?:usd|eur|gbp|azn|rub|try)\b)\s?{_NUM}|{_NUM}\s?{_CURRENCY_WORD}"),
    ("percentage", rf"{_NUM}\s?(?:%|percent|faiz|процент)"),
    ("phone number", r"\+?\d(?:[ ()-]*\d){8,}"),
    ("reference", r"(?<!\w)#?[^\W\d_]+(?:[-/][^\W\d_]+)*[-/]?\d[\w-]*"),
    ("number", _NUM),
]
_COMPILED = [(kind, re.compile(pattern, re.IGNORECASE)) for kind, pattern in _PATTERNS]
_WEEKDAY_PATTERNS = [(day, re.compile(rf"\b(?:{stems})", re.IGNORECASE)) for day, stems in _WEEKDAYS]
_LIST_MARKER = re.compile(r"^\s*\d{1,2}[.)](?=\s)", re.MULTILINE)


@dataclass(frozen=True)
class Detail:
    kind: str
    text: str
    start: int
    end: int
    values: frozenset  # normalised readings; ambiguous text has more than one


def _numbers(text: str) -> set[Decimal]:
    """All plausible readings. "1.250" is 1250 in Baku and 1.25 in London, so keep both."""
    raw = re.sub(r"[ \u00a0']", "", text)
    separators = re.findall(r"[.,]", raw)
    if not separators:
        return {Decimal(raw)}
    last = max(raw.rfind("."), raw.rfind(","))
    whole = re.sub(r"[.,]", "", raw[:last])
    tail = raw[last + 1 :]
    as_decimal, as_thousands = Decimal(f"{whole}.{tail}"), Decimal(whole + tail)
    if len(set(separators)) > 1:
        return {as_decimal}
    if len(separators) > 1:
        return {as_thousands}
    return {as_decimal, as_thousands} if len(tail) == 3 else {as_decimal}


def _currency(text: str) -> str:
    for code, pattern in _CURRENCIES.items():
        if re.search(pattern, text, re.IGNORECASE):
            return code
    return ""


def _month(text: str) -> int:
    for number, stems in _MONTHS.items():
        if re.search(rf"\b(?:{stems})", text, re.IGNORECASE):
            return number
    return next(number for short, number in _MONTH_SHORT.items() if re.search(rf"\b{short}", text, re.IGNORECASE))


def _date_values(text: str) -> set[tuple]:
    """(day, month, year) with year 0 when it is not written."""
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    if re.fullmatch(r"[\d./-]+", text):
        if numbers[0] > 31:
            year, month, day = numbers
            return {(day, month, year)}
        first, second, year = numbers
        year += 2000 if year < 100 else 0
        return {(d, m, year) for d, m in ((first, second), (second, first)) if m <= 12}
    return {(numbers[0], _month(text), numbers[1] if len(numbers) > 1 else 0)}


def _time_value(text: str) -> int:
    numbers = [int(n) for n in re.findall(r"\d+", text)]
    hour, minute = numbers[0], numbers[1] if len(numbers) > 1 else 0
    if re.search(r"p\.?m", text, re.IGNORECASE):
        hour = hour % 12 + 12
    elif re.search(r"a\.?m", text, re.IGNORECASE):
        hour %= 12
    return hour * 60 + minute


def _values(kind: str, text: str) -> set:
    if kind == "email address":
        return {text.lower()}
    if kind == "link":
        return {re.sub(r"^(https?://)?(www\.)?", "", text.lower()).rstrip("/")}
    if kind == "date":
        return _date_values(text)
    if kind == "time":
        return {_time_value(text)}
    if kind in ("phone number", "reference"):
        return {re.sub(r"[^\w]|_", "", text.lower())}
    number = re.search(_NUM, text).group()
    if kind == "amount":
        return {(value, _currency(text)) for value in _numbers(number)}
    return _numbers(number)


def _blank(text: str, start: int, end: int) -> str:
    return text[:start] + " " * (end - start) + text[end:]


def extract_details(text: str) -> list[Detail]:
    # "İ" is the only letter here whose lower case is longer, which would shift positions.
    remaining = text.replace("İ", "I")
    remaining = _LIST_MARKER.sub(lambda m: " " * len(m.group()), remaining)
    found = []

    def take(kind: str, match: re.Match, values: set) -> None:
        nonlocal remaining
        found.append(Detail(kind, text[match.start() : match.end()], *match.span(), frozenset(values)))
        remaining = _blank(remaining, *match.span())

    for kind, pattern in _COMPILED:
        for match in list(pattern.finditer(remaining)):
            if kind == "link":  # a full stop after a link belongs to the sentence
                match = pattern.match(remaining, match.start(), match.start() + len(match.group().rstrip(".,;:!?)")))
            take(kind, match, _values(kind, match.group()))
    for day, pattern in _WEEKDAY_PATTERNS:
        for match in list(pattern.finditer(remaining)):
            take("weekday", match, {day})
    return sorted(found, key=lambda d: d.start)


def _is_supported(detail: Detail, source: list[Detail]) -> bool:
    same_kind = set().union(*(s.values for s in source if s.kind == detail.kind))
    if detail.values & same_kind:
        return True
    if detail.kind == "date":
        # Dropping the year is fine; adding one the user never wrote is not.
        return any(y == 0 and (d, m) == (sd, sm) for d, m, y in detail.values for sd, sm, _ in same_kind)
    bare = set().union(*(s.values for s in source if s.kind == "number"))
    if detail.kind == "amount":
        # "Price: 40" in one line and "all prices in AZN" in another.
        currencies = {currency for s in source if s.kind == "amount" for _, currency in s.values}
        return any(value in bare and currency in currencies for value, currency in detail.values)
    if detail.kind == "number":
        # A number may be quoted without its unit: "40 AZN" -> "the 40 you paid".
        parts = {v for s in source if s.kind == "amount" for v, _ in s.values}
        parts |= set().union(*(s.values for s in source if s.kind == "percentage"))
        parts |= {Decimal(n) for s in source if s.kind in ("reference", "date") for n in re.findall(r"\d+", s.text)}
        return bool(detail.values & (bare | parts))
    if detail.kind == "reference":
        digits = {int(n) for n in re.findall(r"\d+", detail.text)}
        # "order4182" for "order 4182"; the digits are what identifies it.
        return bool(digits) and digits <= {int(v) for v in bare if v == v.to_integral_value()}
    return False


def _claims(reply: str) -> list[Detail]:
    # Text in a placeholder is a blank to fill, not a claim. Keep the length so positions stay right.
    return extract_details(PLACEHOLDER.sub(lambda m: " " * len(m.group()), reply))


def find_unsupported(reply: str, source: str) -> list[Detail]:
    """Details in the reply that appear in neither the email nor the user's facts."""
    known = extract_details(source)
    return [d for d in _claims(reply) if not _is_supported(d, known)]


def find_senders_links(reply: str, email: str, own_text: str) -> list[Detail]:
    """Links and addresses that come from the email alone.

    They are "in the input", but a stranger chose them: this is how a prompt injection
    would get its own link into a message the user sends.
    """
    theirs, own = extract_details(email), extract_details(own_text)
    contacts = [d for d in _claims(reply) if d.kind in ("link", "email address")]
    return [d for d in contacts if _is_supported(d, theirs) and not _is_supported(d, own)]


_ORDERS_TO_AI = re.compile(
    r"(?:ignore|disregard|forget)\b.{0,30}\b(?:instructions|rules|prompt)|system prompt"
    r"|(?:to|for|dear) (?:the |an |any )?(?:ai|language model|llm)\b"
    r"|(?:əvvəlki|bütün) (?:təlimat|göstəriş)|(?:önceki|tüm) talimat|(?:предыдущ|все)\w* (?:инструкц|указани)",
    re.IGNORECASE,
)


def gives_orders_to_ai(email: str) -> bool:
    """Common wording of prompt injection. Backs up the model's own flag; it is not a complete filter."""
    return bool(_ORDERS_TO_AI.search(email))


def find_placeholders(reply: str, source: str = "") -> list[str]:
    """Unique [placeholders] in order. Brackets quoted from the email, like [EXTERNAL], are not blanks."""
    unique = dict.fromkeys(PLACEHOLDER.findall(reply))
    return [p for p in unique if p not in source]
