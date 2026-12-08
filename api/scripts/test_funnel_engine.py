"""Offline tests for funnel engine."""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.services import funnel_engine as e  # noqa: E402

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


def test_scalar_ops() -> None:
    check("eq matches", e.condition_matches({"op": "eq", "value": "a"}, "a"))
    check("eq no-match", not e.condition_matches({"op": "eq", "value": "a"}, "b"))
    check("in matches", e.condition_matches({"op": "in", "value": ["a", "b"]}, "b"))
    check("in no-match", not e.condition_matches({"op": "in", "value": ["a", "b"]}, "c"))
    check("range in", e.condition_matches({"op": "range", "min": 1, "max": 10}, "5"))
    check("range out", not e.condition_matches({"op": "range", "min": 1, "max": 10}, "50"))
    check("empty condition matches any", e.condition_matches({}, "anything"))
    check("unknown op fails closed", not e.condition_matches({"op": "wat", "value": "x"}, "x"))


def test_list_answers() -> None:
    ans = ["mow", "fertilize"]
    check("list eq - any element equals", e.condition_matches({"op": "eq", "value": "mow"}, ans))
    check(
        "list eq - absent element", not e.condition_matches({"op": "eq", "value": "cleanup"}, ans)
    )
    check(
        "list in - intersection non-empty",
        e.condition_matches({"op": "in", "value": ["cleanup", "fertilize"]}, ans),
    )
    check(
        "list in - no intersection",
        not e.condition_matches({"op": "in", "value": ["cleanup", "full"]}, ans),
    )
    check(
        "list range - always False",
        not e.condition_matches({"op": "range", "min": 0, "max": 9}, ans),
    )


def test_compounds() -> None:
    all_cond = {"all": [{"op": "eq", "value": "x"}, {"op": "eq", "value": "x"}]}
    # each sub is evaluated against the SAME answer here
    check("all - both true", e.condition_matches(all_cond, "x"))
    check(
        "all - one false",
        not e.condition_matches(
            {"all": [{"op": "eq", "value": "x"}, {"op": "eq", "value": "y"}]}, "x"
        ),
    )
    check("all - empty is vacuously true", e.condition_matches({"all": []}, "x"))
    check(
        "any - one true",
        e.condition_matches({"any": [{"op": "eq", "value": "y"}, {"op": "eq", "value": "x"}]}, "x"),
    )
    check(
        "any - none true",
        not e.condition_matches(
            {"any": [{"op": "eq", "value": "y"}, {"op": "eq", "value": "z"}]}, "x"
        ),
    )
    check("any - empty is False", not e.condition_matches({"any": []}, "x"))


def test_cross_step() -> None:
    answers = {"lot_size": "large", "frequency": "weekly"}
    # a compound AND referencing OTHER steps by step_key
    cond = {
        "all": [
            {"step_key": "lot_size", "op": "in", "value": ["large", "huge"]},
            {"step_key": "frequency", "op": "in", "value": ["weekly", "biweekly"]},
        ]
    }
    check("cross-step all - both hit", e.condition_matches(cond, "ignored", answers))
    answers2 = {"lot_size": "small", "frequency": "weekly"}
    check("cross-step all - one misses", not e.condition_matches(cond, "ignored", answers2))
    # a single cross-step scalar ref
    check(
        "cross-step eq",
        e.condition_matches({"step_key": "lot_size", "op": "eq", "value": "large"}, "z", answers),
    )
    check(
        "cross-step missing step -> fail closed",
        not e.condition_matches({"step_key": "nope", "op": "eq", "value": "x"}, "z", answers),
    )


def test_compute_tier() -> None:
    tiers = [{"key": "hot", "min": 20}, {"key": "warm", "min": 10}, {"key": "cold", "min": 0}]
    check("tier hot", e.compute_tier(25, tiers) == "hot")
    check("tier hot boundary", e.compute_tier(20, tiers) == "hot")
    check("tier warm", e.compute_tier(15, tiers) == "warm")
    check("tier cold", e.compute_tier(0, tiers) == "cold")
    check("tier below all -> None", e.compute_tier(-5, tiers) is None)
    check("no tiers -> None", e.compute_tier(50, None) is None)
    check("empty tiers -> None", e.compute_tier(50, []) is None)
    # order-independent (unsorted input)
    unsorted_tiers = [
        {"key": "cold", "min": 0},
        {"key": "hot", "min": 20},
        {"key": "warm", "min": 10},
    ]
    check("tier order-independent", e.compute_tier(15, unsorted_tiers) == "warm")


def test_engine_navigation_and_score() -> None:
    steps = [
        {"id": "s1", "order_index": 0, "config": {"key": "service"}},
        {"id": "s2", "order_index": 1, "config": {"key": "budget"}},
        {"id": "s3", "order_index": 2, "config": {"key": "capture"}},
    ]
    rules = [
        {
            "from_step_id": "s1",
            "condition": {"op": "eq", "value": "emergency"},
            "action": "goto_step",
            "target_step_id": "s3",
        },
        {
            "from_step_id": "s1",
            "condition": {"op": "eq", "value": "emergency"},
            "action": "set_score",
            "score_delta": 15,
        },
        {"from_step_id": "s1", "condition": {"op": "eq", "value": "diy"}, "action": "disqualify"},
        {
            "from_step_id": "s2",
            "condition": {"op": "eq", "value": "over_2000"},
            "action": "set_score",
            "score_delta": 20,
        },
    ]
    out = e.evaluate(steps, rules, "s1", "emergency", answers={"s1": "emergency"})
    check("goto branch wins", out.next_step_id == "s3")
    check("branch score applied", out.score_delta == 15)
    lin = e.evaluate(steps, rules, "s1", "routine", answers={"s1": "routine"})
    check("linear next by order", lin.next_step_id == "s2")
    dq = e.evaluate(steps, rules, "s1", "diy", answers={"s1": "diy"})
    check("disqualify soft-exits terminal", dq.disqualified and dq.next_step_id is None)
    # recompute is order-independent + additive
    score, disq, tags = e.recompute(steps, rules, {"s1": "emergency", "s2": "over_2000"})
    check("recompute additive score", score == 35)
    check("recompute not disqualified", disq is False)
    # cross-step compound rule fires during recompute
    rules2 = rules + [
        {
            "from_step_id": "s2",
            "condition": {
                "all": [
                    {"step_key": "service", "op": "eq", "value": "emergency"},
                    {"step_key": "budget", "op": "eq", "value": "over_2000"},
                ]
            },
            "action": "tag",
            "meta": {"tag": "premium"},
        }
    ]
    _, _, tags2 = e.recompute(steps, rules2, {"s1": "emergency", "s2": "over_2000"})
    check("cross-step compound tag fires in recompute", "premium" in tags2)
    _, _, tags3 = e.recompute(steps, rules2, {"s1": "routine", "s2": "over_2000"})
    check("cross-step compound tag absent when AND unmet", "premium" not in tags3)


def test_qualified() -> None:
    check("qualified over threshold", e.compute_qualified(15, 10, False) is True)
    check("not qualified under threshold", e.compute_qualified(5, 10, False) is False)
    check("disqualified never qualifies", e.compute_qualified(50, 10, True) is False)


def main() -> int:
    test_scalar_ops()
    test_list_answers()
    test_compounds()
    test_cross_step()
    test_compute_tier()
    test_engine_navigation_and_score()
    test_qualified()
    print(f"\ntest_funnel_engine: {_checks - _fails}/{_checks} checks passed")
    return 1 if _fails else 0


if __name__ == "__main__":
    sys.exit(main())
