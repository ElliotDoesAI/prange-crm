"""Offline tests for funnel blocks."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services import funnel_blocks as fb  # noqa: E402
from src.services import funnel_templates as ft  # noqa: E402

_checks = 0
_fails = 0


def check(label: str, cond: bool) -> None:
    global _checks, _fails
    _checks += 1
    if cond:
        print(f"  ok    {label}")
    else:
        _fails += 1
        print(f"  FAIL  {label}")


def test_upgrade_question() -> None:
    cfg = fb.upgrade_step_config(
        "question",
        {"key": "service", "question": "What service?", "options": [{"value": "a", "label": "A"}]},
    )
    check("question -> v2", cfg.get("v") == 2)
    check("question keeps key", cfg.get("key") == "service")
    types = [b["type"] for b in cfg["blocks"]]
    check("question -> headline + choice", types == ["headline", "choice"])
    check("question -> exactly 1 answer block", fb.answer_block_count(cfg) == 1)
    check("question derive_kind == question", fb.derive_kind(cfg) == "question")


def test_upgrade_content() -> None:
    cfg = fb.upgrade_step_config("content", {"headline": "Hi", "body": "Body", "cta": "Go"})
    types = [b["type"] for b in cfg["blocks"]]
    check("content -> headline + paragraph + button", types == ["headline", "paragraph", "button"])
    check("content has 0 answer blocks", fb.answer_block_count(cfg) == 0)
    check("content derive_kind == content", fb.derive_kind(cfg) == "content")


def test_upgrade_capture() -> None:
    cfg = fb.upgrade_step_config(
        "capture", {"headline": "Quote", "fields": ["first_name", "email", "phone"]}
    )
    types = [b["type"] for b in cfg["blocks"]]
    check(
        "capture -> headline + text + email + phone + button",
        types == ["headline", "text_input", "email_input", "phone_input", "button"],
    )
    check(
        "capture has 0 answer blocks (contact fields, not answers)", fb.answer_block_count(cfg) == 0
    )
    check("capture derive_kind == capture", fb.derive_kind(cfg) == "capture")


def test_upgrade_result_and_booking() -> None:
    r = fb.upgrade_step_config("result", {"headline": "Done", "body": "thanks"})
    check("result -> thank_you", [b["type"] for b in r["blocks"]] == ["thank_you"])
    check("result derive_kind == result", fb.derive_kind(r) == "result")
    b = fb.upgrade_step_config("booking", {"headline": "Book", "calendar_slug": "x"})
    check(
        "booking -> headline + calendar",
        [x["type"] for x in b["blocks"]] == ["headline", "calendar"],
    )
    check("booking derive_kind == booking", fb.derive_kind(b) == "booking")


def test_idempotent() -> None:
    once = fb.upgrade_step_config("question", {"key": "k", "question": "Q?", "options": []})
    twice = fb.upgrade_step_config("question", once)
    check("upgrade is idempotent for v2 input", once == twice)


def test_derive_kind_combos() -> None:
    def page(*types_with_props):
        return {
            "v": 2,
            "blocks": [
                {"id": f"b{i}", "type": t, "props": p} for i, (t, p) in enumerate(types_with_props)
            ],
        }

    check("calendar -> booking", fb.derive_kind(page(("calendar", {}))) == "booking")
    check("thank_you -> result", fb.derive_kind(page(("thank_you", {}))) == "result")
    check("redirect -> result", fb.derive_kind(page(("redirect", {"url": "x"}))) == "result")
    check(
        "email_input -> capture",
        fb.derive_kind(page(("email_input", {"contact_field": "email"}))) == "capture",
    )
    check("choice -> question", fb.derive_kind(page(("choice", {"options": []}))) == "question")
    check(
        "multi_choice -> question",
        fb.derive_kind(page(("multi_choice", {"options": []}))) == "question",
    )
    check(
        "text_input w/ contact_field -> capture",
        fb.derive_kind(page(("text_input", {"contact_field": "first_name"}))) == "capture",
    )
    check(
        "text_input w/o contact_field -> question",
        fb.derive_kind(page(("text_input", {"label": "Notes"}))) == "question",
    )
    check(
        "headline only -> content", fb.derive_kind(page(("headline", {"text": "hi"}))) == "content"
    )
    # ending precedence: calendar (booking) wins over an answer block on the same page
    check(
        "booking precedence over question",
        fb.derive_kind(page(("choice", {"options": []}), ("calendar", {}))) == "booking",
    )


def test_page_invariant() -> None:
    good = {
        "v": 2,
        "blocks": [{"id": "a", "type": "choice", "props": {"options": [{"value": "x"}]}}],
    }
    check("single answer block valid", fb.validate_page(good) == [])
    two = {
        "v": 2,
        "blocks": [
            {"id": "a", "type": "choice", "props": {"options": []}},
            {"id": "b", "type": "dropdown", "props": {"options": []}},
        ],
    }
    check("two answer blocks -> error", any("answer block" in e for e in fb.validate_page(two)))
    bad = {"v": 2, "blocks": [{"id": "a", "type": "wat", "props": {}}]}
    check("unknown block -> error", any("unknown block" in e for e in fb.validate_page(bad)))
    missing = {"v": 2, "blocks": [{"id": "a", "type": "image", "props": {}}]}
    check(
        "missing required prop -> error",
        any("missing required prop" in e for e in fb.validate_page(missing)),
    )


def test_templates() -> None:
    check("exactly 6 templates", len(ft.TEMPLATES) == 6)
    keys = set(ft.TEMPLATES)
    expected = {
        "lawn-quote",
        "roofing-estimate",
        "hvac-tuneup",
        "plumbing-emergency",
        "cleaning-recurring",
        "pest-control",
    }
    check("all 6 verticals present", keys == expected)
    endings = {t["ending"] for t in ft.TEMPLATES.values()}
    check(
        "endings vary (booking + thank_you + redirect)",
        {"booking", "thank_you", "redirect"} <= endings,
    )
    for key, spec in ft.TEMPLATES.items():
        errs = ft.validate_template(spec)
        check(f"template {key} validates (blocks + rule keys)", errs == [])
        rules = spec.get("rules") or []
        has_compound = any(
            isinstance(r.get("condition"), dict)
            and ("any" in r["condition"] or "all" in r["condition"])
            for r in rules
        )
        has_disqualify = any(r.get("action") == "disqualify" for r in rules)
        check(f"template {key} has a compound rule", has_compound)
        check(f"template {key} has a disqualify rule", has_disqualify)
        check(f"template {key} has tiers", bool(spec.get("tiers")))
        for s in spec["steps"]:
            check(f"template {key}/{s['key']} <=1 answer block", fb.answer_block_count(s) <= 1)
    check("list_templates summary count == 6", len(ft.list_templates()) == 6)
    check("get_template unknown -> None", ft.get_template("nope") is None)


def main() -> int:
    test_upgrade_question()
    test_upgrade_content()
    test_upgrade_capture()
    test_upgrade_result_and_booking()
    test_idempotent()
    test_derive_kind_combos()
    test_page_invariant()
    test_templates()
    print(f"\ntest_funnel_blocks: {_checks - _fails}/{_checks} checks passed")
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
