import pytest

from reply_drafter.checks import extract_details, find_placeholders, find_unsupported


def flagged(reply, source):
    return [d.text for d in find_unsupported(reply, source)]


@pytest.mark.parametrize(
    "reply, source",
    [
        ("The total is 1,250.00 AZN.", "We paid 1250 manat."),
        ("The total is 1.250 AZN.", "Total: 1 250 AZN"),
        ("See you at 15:00.", "Can we meet at 3 pm?"),
        ("See you on 24 December.", "Görüş 24 dekabr tarixində olacaq."),
        ("Görüşümüz dekabrın 24-də olacaq.", "Meeting on December 24, 2026"),
        ("Встреча 24 декабря 2026", "Meeting on 2026-12-24"),
        ("See you on Thursday.", "Cümə axşamı görüşək?"),
        ("Order #48213 is on its way.", "order 48213"),
        ("Invoice INV-2043 is paid.", "About invoice inv-2043."),
        ("See https://example.com/a.", "Link: example.com/a"),
        ("Write to help@example.com.", "HELP@example.com"),
        ("Call +994 50 123 45 67.", "tel: +994501234567"),
        ("It costs $40.", "Price 40. All prices are in USD, for example 10 USD."),
        ("You paid 40 on time.", "I paid 40 AZN"),
        ("1. First point\n2) Second point", "no digits here"),
        ("We may be able to help.", ""),
    ],
)
def test_supported_details_are_not_flagged(reply, source):
    assert flagged(reply, source) == []


@pytest.mark.parametrize(
    "reply, source, expected",
    [
        ("It costs 45 AZN.", "What does it cost?", ["45 AZN"]),
        ("It costs 120 USD.", "I paid 120 AZN", ["120 USD"]),
        ("You get a 10% discount.", "I waited 10 days", ["10%"]),
        ("Delivery on 5 March.", "I ordered on 3 March", ["5 March"]),
        ("Delivery on 3 March 2027.", "I ordered on 3 March", ["3 March 2027"]),
        ("We reply within 24 hours.", "Please answer soon", ["24"]),
        ("See you on Friday at 10:30.", "Are you free on Monday?", ["Friday", "10:30"]),
        ("Cümə günü görüşərik.", "Bazar ertəsi görüşək?", ["Cümə"]),
        ("Pay at http://pay.example.net/x now", "How do I pay?", ["http://pay.example.net/x"]),
        ("Write to boss@example.com", "me@example.com", ["boss@example.com"]),
        ("Your ticket is AB-771.", "ticket AB-770", ["AB-771"]),
        ("Call +994 50 000 00 00", "Call me", ["+994 50 000 00 00"]),
    ],
)
def test_invented_details_are_flagged(reply, source, expected):
    assert flagged(reply, source) == expected


def test_positions_point_at_the_original_text_even_with_turkish_letters():
    text = "İSTANBUL ofisi: 45 TL"
    detail = extract_details(text)[0]
    assert text[detail.start : detail.end] == "45 TL"


def test_text_inside_a_placeholder_is_not_a_claim():
    assert flagged("It arrives on [date, e.g. 5 May].", "") == []


def test_placeholders_are_unique_and_ignore_brackets_from_the_email():
    reply = "Re: [EXTERNAL] It costs [price]. Yes, [price]. Regards, [your name]"
    assert find_placeholders(reply, "Subject: [EXTERNAL] desk") == ["[price]", "[your name]"]


def test_long_text_without_digits_is_fast():
    # Guards against a regular expression that backtracks for minutes.
    assert flagged("a" * 5000 + "-b" * 2000, "") == []
