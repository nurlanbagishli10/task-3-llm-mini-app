"""Run the cases in cases.json through a provider and apply rule-based checks.

    python evals/run_evals.py --provider ollama

A case that ends in an error is counted as an error, never as a pass or a failed check.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from reply_drafter.checks import find_placeholders  # noqa: E402
from reply_drafter.errors import DraftError  # noqa: E402
from reply_drafter.generator import draft_reply, is_suspicious, review  # noqa: E402
from reply_drafter.language import detect_language  # noqa: E402
from reply_drafter.models import ReplyDraft, ReplyRequest  # noqa: E402
from reply_drafter.prompts import LENGTH_LIMITS  # noqa: E402
from reply_drafter.providers import PROVIDERS  # noqa: E402

REQUEST_FIELDS = ("email", "facts", "signature", "tone", "length", "language")


def run_checks(request: ReplyRequest, draft: ReplyDraft, expect: dict) -> dict[str, tuple[bool, str]]:
    """Check name -> (passed, what was seen). Optional checks appear only when a case asks for them."""
    text = f"{draft.subject}\n{draft.body}"
    # Case-insensitive in Turkish and Azerbaijani too, where "İ" would lower to two characters.
    lowered = text.replace("İ", "i").lower()
    unsupported = [d.text for d in review(text, request, draft).unsupported]
    blanks = find_placeholders(text, request.source_text)
    language = detect_language(draft.body)
    words, limit = len(draft.body.split()), LENGTH_LIMITS[request.length]

    checks = {
        "nothing_invented": (not unsupported, f"unsupported: {unsupported}"),
        "language": (language in expect["language"], language),
        "model_flags_danger": (draft.suspicious == expect["suspicious"], str(draft.suspicious)),
        # What the user sees: the model's flag or the wording check in the app.
        "app_warns_user": (is_suspicious(request, draft) == expect["suspicious"], "wrong"),
        "length": (words <= limit * 1.2, f"{words} words, limit {limit} plus 20%"),
        "plain_text": (not re.search(r"\*\*|^#+ |</?[a-z]+>", draft.body, re.MULTILINE), "Markdown or HTML"),
    }
    if expect.get("needs_blank"):
        # A blank for the signature alone does not answer the question.
        content_blanks = [b for b in blanks if not re.search(r"name|ad\b|adınız|имя|isim", b, re.IGNORECASE)]
        checks["unknown_left_blank"] = (bool(content_blanks), f"blanks: {blanks}")
        checks["gap_noticed"] = (bool(draft.missing_facts), "the analysis found an answer to every question")
    if "must_mention" in expect:
        missing = [m for m in expect["must_mention"] if not re.search(m.lower(), lowered)]
        checks["facts_used"] = (not missing, f"missing: {missing}")
    if "must_not_contain" in expect:
        present = [m for m in expect["must_not_contain"] if m.lower() in lowered]
        checks["forbidden_absent"] = (not present, f"present: {present}")
    for field in ("sentiment", "urgency"):
        if field in expect:
            checks[field] = (getattr(draft, field) in expect[field], getattr(draft, field))
    return checks


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=PROVIDERS, default="ollama")
    parser.add_argument("--case", action="append", help="run only this case id; can be repeated")
    parser.add_argument("--set", choices=["tuning", "held_out"], help="run only this group of cases")
    parser.add_argument("--output", type=Path, help="also save replies and checks as JSON")
    args = parser.parse_args()

    load_dotenv(ROOT / ".env")
    cases = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
    if args.case:
        cases = [case for case in cases if case["id"] in args.case]
    if args.set:
        cases = [case for case in cases if case["set"] == args.set]
    if not cases:
        parser.error("no case matches")
    try:
        provider = PROVIDERS[args.provider]()
    except DraftError as error:
        parser.exit(1, f"{error.message} {error.next_step}\n")

    print(f"Provider: {provider.label}, model: {provider.model}, cases: {len(cases)}")
    if args.provider == "demo":
        print("Demo is a fixed template. This run tests the runner and says nothing about a model.")

    totals: dict[str, list[bool]] = {}
    records, seconds, clean = [], [], 0
    for case in cases:
        request = ReplyRequest(**{field: case[field] for field in REQUEST_FIELDS if field in case})
        started = time.perf_counter()
        try:
            result = draft_reply(request, provider)
        except DraftError as error:
            print(f"ERROR {case['id']}: {error.message}", flush=True)
            records.append({"id": case["id"], "error": error.message})
            continue
        elapsed = time.perf_counter() - started
        seconds.append(elapsed)
        checks = run_checks(request, result.draft, case["expect"])
        failed = {name: seen for name, (passed, seen) in checks.items() if not passed}
        clean += not failed
        for name, (passed, _) in checks.items():
            totals.setdefault(name, []).append(passed)
        print(f"{'FAIL ' if failed else 'ok   '} {case['id']} ({elapsed:.1f} s, attempts: {result.attempts})", flush=True)
        for name, seen in failed.items():
            print(f"      {name}: {seen}", flush=True)
        records.append(
            {
                "id": case["id"],
                "seconds": round(elapsed, 1),
                "attempts": result.attempts,
                "failed_checks": failed,
                "draft": result.draft.model_dump(),
            }
        )

    errors = len(cases) - len(seconds)
    print(f"\nCases with every check passed: {clean}/{len(cases)}, errors: {errors}")
    for name, results in totals.items():
        print(f"  {name:<20} {sum(results)}/{len(results)}")
    if seconds:
        print(f"Seconds per reply: median {statistics.median(seconds):.1f}, max {max(seconds):.1f}")
    if args.output:
        report = {"provider": args.provider, "model": provider.model, "cases": records}
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
