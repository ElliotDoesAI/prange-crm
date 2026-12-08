from __future__ import annotations
from dataclasses import dataclass, field

ACTION_GOTO = "goto_step"
ACTION_SCORE = "set_score"
ACTION_DISQUALIFY = "disqualify"
ACTION_TAG = "tag"
CONDITION_OPS = ("eq", "in", "range", "any")
COMPOUND_KEYS = ("any", "all")


@dataclass
class StepOutcome:
    next_step_id: str | None
    score_delta: int
    score: int
    disqualified: bool
    tags: list[str] = field(default_factory=list)
    terminal: bool = False


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_list(value) -> list | None:
    if isinstance(value, (list, tuple, set)):
        return list(value)
    return None


def condition_matches(condition: dict | None, answer, answers: dict | None = None) -> bool:
    if not condition:
        return True
    if "all" in condition:
        subs = condition.get("all") or []
        return all((condition_matches(sub, answer, answers) for sub in subs))
    if "any" in condition and isinstance(condition.get("any"), (list, tuple)):
        subs = condition.get("any") or []
        return any((condition_matches(sub, answer, answers) for sub in subs))
    target = answer
    step_ref = condition.get("step_key")
    if step_ref is None:
        step_ref = condition.get("step_id")
    if step_ref is not None:
        amap = answers or {}
        if str(step_ref) in amap:
            target = amap[str(step_ref)]
        elif step_ref in amap:
            target = amap[step_ref]
        else:
            target = None
    op = str(condition.get("op") or "any").lower()
    if op == "any":
        return True
    listed = _as_list(target)
    if op == "eq":
        if listed is not None:
            return str(condition.get("value")) in {str(v) for v in listed}
        return str(target) == str(condition.get("value"))
    if op == "in":
        vals = condition.get("value")
        if not isinstance(vals, (list, tuple, set)):
            vals = [vals]
        want = {str(v) for v in vals}
        if listed is not None:
            return bool(want & {str(v) for v in listed})
        return str(target) in want
    if op == "range":
        if listed is not None:
            return False
        try:
            n = float(target)
        except (TypeError, ValueError):
            return False
        lo, hi = (condition.get("min"), condition.get("max"))
        if lo is not None and n < float(lo):
            return False
        if hi is not None and n > float(hi):
            return False
        return True
    return False


def _ordered_ids(steps: list[dict]) -> list[str]:
    return [
        str(s["id"])
        for s in sorted(steps, key=lambda s: (_int(s.get("order_index")), str(s["id"])))
    ]


def next_step_by_order(steps: list[dict], current_step_id) -> str | None:
    ids = _ordered_ids(steps)
    try:
        i = ids.index(str(current_step_id))
    except ValueError:
        return None
    return ids[i + 1] if i + 1 < len(ids) else None


def first_step_id(steps: list[dict]) -> str | None:
    ids = _ordered_ids(steps)
    return ids[0] if ids else None


def _find_step(steps: list[dict], step_id) -> dict | None:
    for s in steps:
        if str(s["id"]) == str(step_id):
            return s
    return None


def _inline_score(step: dict | None, answer) -> int:
    weights = (step or {}).get("score_weights") if step else None
    if not isinstance(weights, dict):
        return 0
    return _int(weights.get(str(answer)), 0)


def _answers_by_ref(steps: list[dict], answers: dict | None) -> dict:
    if not answers:
        return {}
    by_id = {str(s["id"]): s for s in steps}
    out: dict = {}
    for sid, val in answers.items():
        out[str(sid)] = val
        s = by_id.get(str(sid))
        if s:
            key = (s.get("config") or {}).get("key")
            if key:
                out[str(key)] = val
    return out


def evaluate(
    steps: list[dict],
    rules: list[dict],
    current_step_id,
    answer,
    *,
    current_score: int = 0,
    already_disqualified: bool = False,
    answers: dict | None = None,
) -> StepOutcome:
    ref = _answers_by_ref(steps, answers)
    matching = [
        r
        for r in rules
        if str(r.get("from_step_id")) == str(current_step_id)
        and condition_matches(r.get("condition"), answer, ref)
    ]
    score_delta = sum(
        (_int(r.get("score_delta")) for r in matching if r.get("action") == ACTION_SCORE)
    )
    score_delta += _inline_score(_find_step(steps, current_step_id), answer)
    tags = [
        str((r.get("meta") or {}).get("tag"))
        for r in matching
        if r.get("action") == ACTION_TAG and (r.get("meta") or {}).get("tag")
    ]
    disqualified = already_disqualified or any(
        (r.get("action") == ACTION_DISQUALIFY for r in matching)
    )
    goto = next(
        (
            str(r["target_step_id"])
            for r in matching
            if r.get("action") == ACTION_GOTO and r.get("target_step_id")
        ),
        None,
    )
    if goto is not None:
        next_step_id: str | None = goto
    elif disqualified:
        next_step_id = None
    else:
        next_step_id = next_step_by_order(steps, current_step_id)
    return StepOutcome(
        next_step_id=next_step_id,
        score_delta=score_delta,
        score=current_score + score_delta,
        disqualified=disqualified,
        tags=tags,
        terminal=next_step_id is None,
    )


def recompute(steps: list[dict], rules: list[dict], answers: dict) -> tuple[int, bool, list[str]]:
    score = 0
    disqualified = False
    tags: list[str] = []
    full = dict(answers or {})
    for step_id, value in full.items():
        out = evaluate(
            steps,
            rules,
            step_id,
            value,
            current_score=score,
            already_disqualified=disqualified,
            answers=full,
        )
        score = out.score
        disqualified = out.disqualified
        tags.extend(out.tags)
    return (score, disqualified, sorted(set(tags)))


def compute_qualified(score: int, threshold: int, disqualified: bool) -> bool:
    if disqualified:
        return False
    return _int(score) >= _int(threshold)


def compute_tier(score: int, tiers: list[dict] | None) -> str | None:
    if not tiers or not isinstance(tiers, (list, tuple)):
        return None
    bands: list[tuple[int, str]] = []
    for t in tiers:
        if not isinstance(t, dict):
            continue
        key = t.get("key")
        if key is None:
            continue
        bands.append((_int(t.get("min"), 0), str(key)))
    if not bands:
        return None
    bands.sort(key=lambda b: b[0], reverse=True)
    s = _int(score)
    for minimum, key in bands:
        if s >= minimum:
            return key
    return None
