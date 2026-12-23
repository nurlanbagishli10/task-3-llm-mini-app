from reply_drafter import render
from reply_drafter.checks import find_unsupported

HOSTILE = "<img src=https://evil.example/x.png> ![x](https://evil.example/y.png) costs 45 AZN, ask [who <b>]"


def test_model_output_is_escaped_and_marked():
    amounts = [d for d in find_unsupported(HOSTILE, "") if d.kind == "amount"]
    html = render.highlight(HOSTILE, ["[who <b>]"], amounts)
    assert "<img" not in html and "<b>" not in html
    assert '<mark class="check">45 AZN</mark>' in html
    assert '<mark class="blank">[who &lt;b&gt;]</mark>' in html


def test_every_list_escapes():
    bad = "<script>"
    html = render.blanks_list([("[<i>]", bad)]) + render.text_list([bad]) + render.analysis([("a", bad)])
    assert bad not in html and "<i>" not in html
