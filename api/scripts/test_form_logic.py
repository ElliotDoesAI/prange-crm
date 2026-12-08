"""Offline tests for form logic."""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services import form_logic as fl  # noqa: E402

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


def _schema(fields: list[dict], logic: list[dict] | None = None) -> dict:
    return {"steps": [{"id": "step_1", "fields": fields}], "logic": logic or []}


def test_op_vocabulary() -> None:
    values = {"a": "hello world", "b": "5", "c": "", "n": ["x", "y"], "ok": True}
    check(
        "equals matches",
        fl._cond_matches({"field": "a", "op": "equals", "value": "hello world"}, values),
    )
    check(
        "equals no-match",
        not fl._cond_matches({"field": "a", "op": "equals", "value": "nope"}, values),
    )
    check(
        "not_equals matches",
        fl._cond_matches({"field": "a", "op": "not_equals", "value": "nope"}, values),
    )
    check(
        "contains scalar",
        fl._cond_matches({"field": "a", "op": "contains", "value": "world"}, values),
    )
    check(
        "contains list membership",
        fl._cond_matches({"field": "n", "op": "contains", "value": "x"}, values),
    )
    check("empty true", fl._cond_matches({"field": "c", "op": "empty"}, values))
    check("empty false on non-empty", not fl._cond_matches({"field": "a", "op": "empty"}, values))
    check("not_empty true", fl._cond_matches({"field": "a", "op": "not_empty"}, values))
    check("gt matches", fl._cond_matches({"field": "b", "op": "gt", "value": 1}, values))
    check("gt no-match", not fl._cond_matches({"field": "b", "op": "gt", "value": 10}, values))
    check("lt matches", fl._cond_matches({"field": "b", "op": "lt", "value": 10}, values))
    check(
        "gt non-numeric fails closed",
        not fl._cond_matches({"field": "a", "op": "gt", "value": 1}, values),
    )
    check("checked true (bool)", fl._cond_matches({"field": "ok", "op": "checked"}, values))
    check(
        "checked true (string yes)",
        fl._cond_matches({"field": "a2", "op": "checked"}, {"a2": "yes"}),
    )
    check("unknown op fails closed", not fl._cond_matches({"field": "a", "op": "bogus"}, values))


def test_and_or_match() -> None:
    values = {"service": "lawn", "budget": "high"}
    and_rule = {
        "match": "and",
        "conditions": [
            {"field": "service", "op": "equals", "value": "lawn"},
            {"field": "budget", "op": "equals", "value": "high"},
        ],
        "action": "show",
        "targets": ["upsell"],
    }
    check("AND - both true", fl._rule_matches(and_rule, values))
    and_rule2 = {
        **and_rule,
        "conditions": [
            and_rule["conditions"][0],
            {"field": "budget", "op": "equals", "value": "low"},
        ],
    }
    check("AND - one false -> no match", not fl._rule_matches(and_rule2, values))

    or_rule = {
        "match": "or",
        "conditions": [
            {"field": "service", "op": "equals", "value": "roofing"},
            {"field": "budget", "op": "equals", "value": "high"},
        ],
        "action": "show",
        "targets": ["upsell"],
    }
    check("OR - one true -> match", fl._rule_matches(or_rule, values))
    or_rule2 = {
        **or_rule,
        "conditions": [
            {"field": "service", "op": "equals", "value": "roofing"},
            {"field": "budget", "op": "equals", "value": "low"},
        ],
    }
    check("OR - none true -> no match", not fl._rule_matches(or_rule2, values))


def test_hidden_skips_required() -> None:
    schema = _schema(
        [
            {
                "id": "f1",
                "type": "select",
                "key": "service",
                "label": "Service",
                "required": True,
                "options": [
                    {"value": "lawn", "label": "Lawn"},
                    {"value": "other", "label": "Other"},
                ],
            },
            {
                "id": "f2",
                "type": "text",
                "key": "other_detail",
                "label": "Details",
                "required": True,
            },
        ],
        logic=[
            {
                "match": "and",
                "conditions": [{"field": "service", "op": "not_equals", "value": "other"}],
                "action": "hide",
                "targets": ["other_detail"],
            }
        ],
    )
    # service=lawn -> other_detail hidden -> required check SKIPS it even though empty
    result = fl.evaluate_logic(schema, {"service": "lawn"})
    check("hide rule hid the target", "other_detail" in result["hidden"])
    missing = fl.missing_required(schema, {"service": "lawn"}, result["hidden"])
    check("hidden required field is NOT in missing", "other_detail" not in missing)

    # service=other -> other_detail VISIBLE and empty -> required check catches it
    result2 = fl.evaluate_logic(schema, {"service": "other"})
    check("show branch - not hidden", "other_detail" not in result2["hidden"])
    missing2 = fl.missing_required(
        schema, {"service": "other", "other_detail": ""}, result2["hidden"]
    )
    check("visible required empty field IS missing", "other_detail" in missing2)
    missing3 = fl.missing_required(
        schema, {"service": "other", "other_detail": "leaky pipe"}, result2["hidden"]
    )
    check("visible required filled field is NOT missing", "other_detail" not in missing3)


def test_later_rule_overrides_earlier() -> None:
    schema = _schema(
        [{"id": "f1", "type": "text", "key": "x", "label": "X"}],
        logic=[
            {
                "match": "and",
                "conditions": [{"field": "x", "op": "not_empty"}],
                "action": "hide",
                "targets": ["y"],
            },
            {
                "match": "and",
                "conditions": [{"field": "x", "op": "not_empty"}],
                "action": "show",
                "targets": ["y"],
            },
        ],
    )
    result = fl.evaluate_logic(schema, {"x": "hi"})
    check(
        "a later 'show' overrides an earlier 'hide' for the same target",
        "y" not in result["hidden"],
    )


def test_disqualify() -> None:
    schema = _schema(
        [
            {
                "id": "f1",
                "type": "select",
                "key": "budget",
                "label": "Budget",
                "options": [
                    {"value": "under_100", "label": "Under $100"},
                    {"value": "over_1000", "label": "Over $1000"},
                ],
            }
        ],
        logic=[
            {
                "match": "and",
                "conditions": [{"field": "budget", "op": "equals", "value": "under_100"}],
                "action": "disqualify",
                "message": "Sorry, we can't help with that budget.",
            }
        ],
    )
    dq = fl.evaluate_logic(schema, {"budget": "under_100"})
    check("disqualify true on match", dq["disqualified"] is True)
    check("disqualify message carried", dq["message"] == "Sorry, we can't help with that budget.")
    ok = fl.evaluate_logic(schema, {"budget": "over_1000"})
    check("disqualify false on no-match", ok["disqualified"] is False)


def test_redirect() -> None:
    schema = _schema(
        [
            {
                "id": "f1",
                "type": "select",
                "key": "state",
                "label": "State",
                "options": [{"value": "out_of_area", "label": "Out of area"}],
            }
        ],
        logic=[
            {
                "match": "and",
                "conditions": [{"field": "state", "op": "equals", "value": "out_of_area"}],
                "action": "redirect",
                "redirect_url": "https://example.com/not-in-area",
            }
        ],
    )
    r = fl.evaluate_logic(schema, {"state": "out_of_area"})
    check("redirect_url set on match", r["redirect_url"] == "https://example.com/not-in-area")
    r2 = fl.evaluate_logic(schema, {"state": "other"})
    check("redirect_url None on no-match", r2["redirect_url"] is None)


def test_honeypot() -> None:
    check("empty honeypot -> not filled", not fl.is_honeypot_filled(""))
    check("None honeypot -> not filled", not fl.is_honeypot_filled(None))
    check("whitespace honeypot -> not filled", not fl.is_honeypot_filled("   "))
    check("filled honeypot -> filled", fl.is_honeypot_filled("i am a bot"))


def test_duplicate_window() -> None:
    now = datetime(2026, 7, 2, 12, 0, 0, tzinfo=timezone.utc)
    check("no prior submission -> not duplicate", not fl.within_duplicate_window(None, now, 30))
    recent = now - timedelta(minutes=10)
    check("within window -> duplicate", fl.within_duplicate_window(recent, now, 30))
    old = now - timedelta(minutes=45)
    check("outside window -> not duplicate", not fl.within_duplicate_window(old, now, 30))
    check("window_min=0 disables the check", not fl.within_duplicate_window(recent, now, 0))
    boundary = now - timedelta(minutes=30)
    check("exact boundary counts as within", fl.within_duplicate_window(boundary, now, 30))


def test_readable_values() -> None:
    schema = _schema(
        [
            {"id": "f1", "type": "text", "key": "first_name", "label": "First Name"},
            {
                "id": "f2",
                "type": "select",
                "key": "service",
                "label": "Service",
                "options": [
                    {"value": "lawn", "label": "Lawn Care"},
                    {"value": "roof", "label": "Roofing"},
                ],
            },
            {
                "id": "f3",
                "type": "checkboxes",
                "key": "addons",
                "label": "Add-ons",
                "options": [
                    {"value": "edge", "label": "Edging"},
                    {"value": "mulch", "label": "Mulching"},
                ],
            },
            {"id": "f4", "type": "heading", "content": "Section header"},
        ]
    )
    values = {"first_name": "Sample", "service": "lawn", "addons": ["edge", "mulch"]}
    out = fl.readable_values(schema, values)
    check("plain text projects to label", out.get("First Name") == "Sample")
    check("select option resolves to its label", out.get("Service") == "Lawn Care")
    check("checkboxes join resolved labels", out.get("Add-ons") == "Edging, Mulching")
    check("display-only field never appears", "Section header" not in out and len(out) == 3)


def test_validators() -> None:
    good = _schema(
        [{"id": "f1", "type": "email", "key": "email", "label": "Email", "required": True}]
    )
    check("valid schema -> no errors", fl.validate_schema(good) == [])
    check("non-dict schema -> error", len(fl.validate_schema(None)) > 0)
    check("no steps -> error", len(fl.validate_schema({"steps": []})) > 0)
    bad_type = _schema([{"id": "f1", "type": "bogus", "key": "x", "label": "X"}])
    check("unknown field type -> error", len(fl.validate_schema(bad_type)) > 0)
    dup_key = _schema(
        [
            {"id": "f1", "type": "text", "key": "x", "label": "X"},
            {"id": "f2", "type": "text", "key": "x", "label": "X2"},
        ]
    )
    check("duplicate key -> error", any("duplicate" in e for e in fl.validate_schema(dup_key)))
    no_options = _schema([{"id": "f1", "type": "select", "key": "x", "label": "X"}])
    check("select with no options -> error", len(fl.validate_schema(no_options)) > 0)
    bad_rule = _schema(
        [{"id": "f1", "type": "text", "key": "x", "label": "X"}],
        logic=[
            {
                "match": "and",
                "conditions": [{"field": "x", "op": "bogus"}],
                "action": "show",
                "targets": ["y"],
            }
        ],
    )
    check("unknown op in a rule -> error", len(fl.validate_schema(bad_rule)) > 0)
    missing_targets = _schema(
        [{"id": "f1", "type": "text", "key": "x", "label": "X"}],
        logic=[
            {"match": "and", "conditions": [{"field": "x", "op": "not_empty"}], "action": "show"}
        ],
    )
    check("show with no targets -> error", len(fl.validate_schema(missing_targets)) > 0)

    check("valid settings -> no errors", fl.validate_settings({"duplicate_window_min": 15}) == [])
    check(
        "duplicate_window_min out of range -> error",
        len(fl.validate_settings({"duplicate_window_min": 999999})) > 0,
    )
    check(
        "notify_emails too many -> error",
        len(fl.validate_settings({"notify_emails": [f"a{i}@example.com" for i in range(25)]})) > 0,
    )
    check("None settings -> no errors (optional)", fl.validate_settings(None) == [])


def main() -> int:
    test_op_vocabulary()
    test_and_or_match()
    test_hidden_skips_required()
    test_later_rule_overrides_earlier()
    test_disqualify()
    test_redirect()
    test_honeypot()
    test_duplicate_window()
    test_readable_values()
    test_validators()
    print(f"\n{_checks - _fails}/{_checks} passed")
    return 1 if _fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
