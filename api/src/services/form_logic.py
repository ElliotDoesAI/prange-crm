from __future__ import annotations
from datetime import datetime, timedelta
from src.core.models.marketing import FORM_FIELD_TYPES, FORM_LOGIC_ACTIONS, FORM_LOGIC_OPS

MAX_STEPS = 10
MAX_FIELDS_PER_STEP = 40
MAX_LOGIC_RULES = 40
MAX_LABEL_LEN = 300
MAX_OPTION_LEN = 200
MAX_OPTIONS = 60
MAX_KEY_LEN = 64
MAX_CONTENT_LEN = 5000
OPTION_FIELD_TYPES = {"select", "radio", "checkboxes"}
DISPLAY_FIELD_TYPES = {"heading", "paragraph", "divider"}
DEFAULT_SETTINGS: dict = {
    "thank_you": {
        "mode": "message",
        "message": "Thanks! We'll be in touch shortly.",
        "redirect_url": None,
    },
    "notify_emails": [],
    "honeypot": True,
    "duplicate_window_min": 30,
    "tags": [],
    "disqualify_message": "Thanks for your interest - we're not able to help with this right now.",
}


def _validate_rule(rule, ri: int) -> list[str]:
    errors: list[str] = []
    if not isinstance(rule, dict):
        return [f"logic rule {ri} must be an object"]
    match = rule.get("match", "and")
    if match not in ("and", "or"):
        errors.append(f"logic rule {ri}: match must be 'and' or 'or'")
    conditions = rule.get("conditions")
    if not isinstance(conditions, list) or not conditions:
        errors.append(f"logic rule {ri}: conditions must be a non-empty list")
    else:
        for ci, cond in enumerate(conditions):
            if not isinstance(cond, dict):
                errors.append(f"logic rule {ri} condition {ci} must be an object")
                continue
            if not isinstance(cond.get("field"), str) or not cond["field"].strip():
                errors.append(f"logic rule {ri} condition {ci}: field is required")
            if cond.get("op") not in FORM_LOGIC_OPS:
                errors.append(f"logic rule {ri} condition {ci}: unknown op {cond.get('op')!r}")
    action = rule.get("action")
    if action not in FORM_LOGIC_ACTIONS:
        errors.append(f"logic rule {ri}: unknown action {action!r}")
    elif action in ("show", "hide"):
        targets = rule.get("targets")
        if not isinstance(targets, list) or not targets:
            errors.append(f"logic rule {ri}: {action} needs targets")
    elif action == "redirect":
        if not isinstance(rule.get("redirect_url"), str) or not rule["redirect_url"].strip():
            errors.append(f"logic rule {ri}: redirect needs redirect_url")
    return errors


def validate_schema(schema: dict | None) -> list[str]:
    errors: list[str] = []
    if not isinstance(schema, dict):
        return ["schema must be an object"]
    steps = schema.get("steps")
    if not isinstance(steps, list) or not steps:
        return ["schema.steps must be a non-empty list"]
    if len(steps) > MAX_STEPS:
        errors.append(f"at most {MAX_STEPS} steps")
    seen_keys: set[str] = set()
    for si, step in enumerate(steps):
        if not isinstance(step, dict):
            errors.append(f"step {si} must be an object")
            continue
        fields = step.get("fields")
        if not isinstance(fields, list):
            errors.append(f"step {si}.fields must be a list")
            continue
        if len(fields) > MAX_FIELDS_PER_STEP:
            errors.append(f"step {si}: at most {MAX_FIELDS_PER_STEP} fields")
        for fi, field in enumerate(fields):
            if not isinstance(field, dict):
                errors.append(f"step {si} field {fi} must be an object")
                continue
            ftype = field.get("type")
            if ftype not in FORM_FIELD_TYPES:
                errors.append(f"step {si} field {fi}: unknown field type {ftype!r}")
                continue
            if ftype not in DISPLAY_FIELD_TYPES:
                key = field.get("key")
                if not isinstance(key, str) or not key.strip():
                    errors.append(f"step {si} field {fi}: key is required")
                elif len(key) > MAX_KEY_LEN:
                    errors.append(f"step {si} field {fi}: key exceeds {MAX_KEY_LEN} chars")
                elif key in seen_keys:
                    errors.append(f"duplicate field key {key!r}")
                else:
                    seen_keys.add(key)
            label = field.get("label")
            if label is not None and (not isinstance(label, str) or len(label) > MAX_LABEL_LEN):
                errors.append(
                    f"step {si} field {fi}: label must be a string <= {MAX_LABEL_LEN} chars"
                )
            width = field.get("width")
            if width is not None and width not in ("full", "half"):
                errors.append(f"step {si} field {fi}: width must be 'full' or 'half'")
            if ftype == "consent" and field.get("consent_channel") not in (None, "sms", "email"):
                errors.append(f"step {si} field {fi}: choose sms or email for consent")
            if ftype in OPTION_FIELD_TYPES:
                options = field.get("options")
                if not isinstance(options, list) or not options:
                    errors.append(f"step {si} field {fi}: options required for type {ftype!r}")
                elif len(options) > MAX_OPTIONS:
                    errors.append(f"step {si} field {fi}: at most {MAX_OPTIONS} options")
                else:
                    for oi, opt in enumerate(options):
                        if not isinstance(opt, dict) or "value" not in opt:
                            errors.append(f"step {si} field {fi} option {oi}: must carry a value")
                        elif (
                            isinstance(opt.get("label"), str) and len(opt["label"]) > MAX_OPTION_LEN
                        ):
                            errors.append(f"step {si} field {fi} option {oi}: label too long")
            if ftype in ("heading", "paragraph") and field.get("content") is not None:
                if not isinstance(field["content"], str) or len(field["content"]) > MAX_CONTENT_LEN:
                    errors.append(f"step {si} field {fi}: content too long")
    logic = schema.get("logic")
    if logic is not None:
        if not isinstance(logic, list):
            errors.append("schema.logic must be a list")
        elif len(logic) > MAX_LOGIC_RULES:
            errors.append(f"at most {MAX_LOGIC_RULES} logic rules")
        else:
            for ri, rule in enumerate(logic):
                errors.extend(_validate_rule(rule, ri))
    return errors


def validate_settings(settings: dict | None) -> list[str]:
    errors: list[str] = []
    if settings is None:
        return errors
    if not isinstance(settings, dict):
        return ["settings must be an object"]
    thank_you = settings.get("thank_you")
    if thank_you is not None:
        if not isinstance(thank_you, dict):
            errors.append("settings.thank_you must be an object")
        elif thank_you.get("mode") not in (None, "message", "redirect"):
            errors.append("settings.thank_you.mode must be 'message' or 'redirect'")
    notify = settings.get("notify_emails")
    if notify is not None and (not isinstance(notify, list) or len(notify) > 20):
        errors.append("settings.notify_emails must be a list of at most 20 emails")
    dup_window = settings.get("duplicate_window_min")
    if dup_window is not None and (
        not isinstance(dup_window, (int, float)) or dup_window < 0 or dup_window > 10080
    ):
        errors.append("settings.duplicate_window_min must be between 0 and 10080 (minutes)")
    tags = settings.get("tags")
    if tags is not None and (not isinstance(tags, list) or len(tags) > 30):
        errors.append("settings.tags must be a list of at most 30 tags")
    return errors


def all_fields(schema: dict) -> list[dict]:
    out: list[dict] = []
    for step in schema.get("steps") or []:
        for f in step.get("fields") or []:
            if isinstance(f, dict):
                out.append(f)
    return out


def _coerce_str(v) -> str:
    if isinstance(v, list):
        return ", ".join((str(x) for x in v))
    return "" if v is None else str(v)


def _cond_matches(cond: dict, values: dict) -> bool:
    field = cond.get("field")
    op = cond.get("op")
    target = cond.get("value")
    raw = values.get(field)
    sval = _coerce_str(raw).strip()
    if op == "equals":
        return sval == _coerce_str(target).strip()
    if op == "not_equals":
        return sval != _coerce_str(target).strip()
    if op == "contains":
        if isinstance(raw, list):
            return _coerce_str(target) in [str(x) for x in raw]
        return _coerce_str(target).strip().lower() in sval.lower()
    if op == "empty":
        return sval == ""
    if op == "not_empty":
        return sval != ""
    if op == "checked":
        return raw is True or sval.lower() in ("true", "yes", "on", "1")
    if op == "gt":
        try:
            return float(sval) > float(target)
        except (TypeError, ValueError):
            return False
    if op == "lt":
        try:
            return float(sval) < float(target)
        except (TypeError, ValueError):
            return False
    return False


def _rule_matches(rule: dict, values: dict) -> bool:
    conditions = rule.get("conditions") or []
    match = rule.get("match", "and")
    results = [_cond_matches(c, values) for c in conditions]
    if not results:
        return False
    return all(results) if match == "and" else any(results)


def evaluate_logic(schema: dict, values: dict) -> dict:
    hidden: set[str] = set()
    disqualified = False
    redirect_url: str | None = None
    message: str | None = None
    for rule in schema.get("logic") or []:
        if not isinstance(rule, dict):
            continue
        if not _rule_matches(rule, values):
            continue
        action = rule.get("action")
        if action == "hide":
            for t in rule.get("targets") or []:
                hidden.add(t)
        elif action == "show":
            for t in rule.get("targets") or []:
                hidden.discard(t)
        elif action == "disqualify":
            disqualified = True
            message = rule.get("message") or message
        elif action == "redirect":
            redirect_url = rule.get("redirect_url")
    return {
        "hidden": hidden,
        "disqualified": disqualified,
        "redirect_url": redirect_url,
        "message": message,
    }


def missing_required(schema: dict, values: dict, hidden: set[str]) -> list[str]:
    missing: list[str] = []
    for f in all_fields(schema):
        key = f.get("key")
        if not key or f.get("type") in DISPLAY_FIELD_TYPES:
            continue
        if key in hidden or not f.get("required"):
            continue
        raw = values.get(key)
        if isinstance(raw, list):
            if not raw:
                missing.append(key)
        elif _coerce_str(raw).strip() == "":
            missing.append(key)
    return missing


def readable_values(schema: dict, values: dict) -> dict:
    out: dict[str, str] = {}
    for f in all_fields(schema):
        key = f.get("key")
        if not key or f.get("type") in DISPLAY_FIELD_TYPES or key not in values:
            continue
        label = f.get("label") or key
        raw = values[key]
        if f.get("type") in OPTION_FIELD_TYPES:
            opts = {
                str(o.get("value")): o.get("label") or o.get("value")
                for o in f.get("options") or []
                if isinstance(o, dict)
            }
            if isinstance(raw, list):
                out[label] = ", ".join((str(opts.get(str(v), v)) for v in raw))
            else:
                out[label] = str(opts.get(str(raw), raw))
        else:
            out[label] = _coerce_str(raw)
    return out


def is_honeypot_filled(hp_value) -> bool:
    return bool(hp_value) and _coerce_str(hp_value).strip() != ""


def within_duplicate_window(
    last_submitted_at: datetime | None, now: datetime, window_min: int | float
) -> bool:
    if last_submitted_at is None or not window_min or window_min <= 0:
        return False
    return now - last_submitted_at <= timedelta(minutes=window_min)
