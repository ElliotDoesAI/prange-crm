from __future__ import annotations
import hashlib
import json
from typing import Any
from sqlalchemy import Numeric, and_, cast, func, or_

_NO_VALUE_OPS = {"empty", "not_empty", "is_true", "is_false"}
_LIST_OPS = {"any_of", "none_of"}
_RANGE_OPS = {"between"}
KNOWN_OPERATORS = {
    "is",
    "is_not",
    "contains",
    "not_contains",
    "eq",
    "neq",
    "gt",
    "gte",
    "lt",
    "lte",
    "between",
    "any_of",
    "none_of",
    "empty",
    "not_empty",
    "is_true",
    "is_false",
}
_OPS_BY_TYPE: dict[str, set[str]] = {
    "string": {"is", "is_not", "contains", "not_contains", "empty", "not_empty"},
    "number": {"eq", "neq", "gt", "gte", "lt", "lte", "between", "empty", "not_empty"},
    "date": {"eq", "gt", "lt", "between", "empty", "not_empty"},
    "tags": {"any_of", "none_of", "empty", "not_empty"},
    "enum": {"is", "is_not", "any_of", "none_of"},
    "boolean": {"is_true", "is_false"},
}
FIELD_REGISTRY: dict[str, str] = {
    "name": "string",
    "first_name": "string",
    "last_name": "string",
    "email": "string",
    "phone": "string",
    "company": "string",
    "source": "string",
    "notes": "string",
    "tags": "tags",
    "dnc": "boolean",
    "created_at": "date",
}
MAX_GROUPS = 10
MAX_CONDITIONS_PER_GROUP = 25
_CUSTOM_PREFIX = "custom."
_NUMERIC_RE = "^-?[0-9]+(\\.[0-9]+)?$"


def _field_type(field: str) -> str | None:
    if field in FIELD_REGISTRY:
        return FIELD_REGISTRY[field]
    if field.startswith(_CUSTOM_PREFIX) and field[len(_CUSTOM_PREFIX) :].strip():
        return "custom"
    return None


def validate_query(raw: Any) -> dict:
    if raw is None:
        return {"groups": []}
    if not isinstance(raw, dict):
        raise ValueError("query must be an object with a 'groups' list")
    groups_raw = raw.get("groups", [])
    if not isinstance(groups_raw, list):
        raise ValueError("query.groups must be a list")
    if len(groups_raw) > MAX_GROUPS:
        raise ValueError(f"too many filter groups (max {MAX_GROUPS})")
    clean_groups: list[dict] = []
    for gi, group in enumerate(groups_raw):
        if not isinstance(group, dict):
            raise ValueError(f"group {gi} must be an object")
        conds_raw = group.get("conditions", [])
        if not isinstance(conds_raw, list):
            raise ValueError(f"group {gi}.conditions must be a list")
        if len(conds_raw) > MAX_CONDITIONS_PER_GROUP:
            raise ValueError(f"group {gi} has too many conditions (max {MAX_CONDITIONS_PER_GROUP})")
        clean_conds = [_validate_condition(c, gi, ci) for ci, c in enumerate(conds_raw)]
        if clean_conds:
            clean_groups.append({"conditions": clean_conds})
    return {"groups": clean_groups}


def _validate_condition(cond: Any, gi: int, ci: int) -> dict:
    where = f"group {gi} condition {ci}"
    if not isinstance(cond, dict):
        raise ValueError(f"{where} must be an object")
    field = cond.get("field")
    op = cond.get("op")
    value = cond.get("value")
    if not isinstance(field, str) or not field.strip():
        raise ValueError(f"{where}: 'field' is required")
    ftype = _field_type(field)
    if ftype is None:
        raise ValueError(f"{where}: unknown field {field!r}")
    if not isinstance(op, str) or op not in KNOWN_OPERATORS:
        raise ValueError(f"{where}: unknown operator {op!r}")
    if ftype != "custom" and op not in _OPS_BY_TYPE[ftype]:
        raise ValueError(f"{where}: operator {op!r} not valid for {field!r} ({ftype})")
    if op in _NO_VALUE_OPS:
        value = None
    elif op in _RANGE_OPS:
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            raise ValueError(f"{where}: operator {op!r} needs a [low, high] value")
        value = [value[0], value[1]]
    elif op in _LIST_OPS:
        if not isinstance(value, (list, tuple)) or len(value) == 0:
            raise ValueError(f"{where}: operator {op!r} needs a non-empty list value")
        value = [v for v in value if v is not None and str(v) != ""]
        if not value:
            raise ValueError(f"{where}: operator {op!r} needs a non-empty list value")
    elif value is None or (isinstance(value, str) and value.strip() == ""):
        raise ValueError(f"{where}: operator {op!r} needs a value")
    return {"field": field, "op": op, "value": value}


def build_where(query: dict, contact_model) -> Any | None:
    groups = query.get("groups", [])
    group_clauses = []
    for group in groups:
        cond_clauses = [_condition_clause(c, contact_model) for c in group.get("conditions", [])]
        cond_clauses = [c for c in cond_clauses if c is not None]
        if cond_clauses:
            group_clauses.append(and_(*cond_clauses))
    if not group_clauses:
        return None
    return or_(*group_clauses)


def _column_for(field: str, contact_model):
    if field == "name":
        return func.concat_ws(" ", contact_model.first_name, contact_model.last_name)
    if field in ("first_name", "last_name", "email", "phone", "company", "source", "notes"):
        return getattr(contact_model, field)
    if field.startswith(_CUSTOM_PREFIX):
        key = field[len(_CUSTOM_PREFIX) :]
        return contact_model.custom[key].astext
    return None


def _condition_clause(cond: dict, contact_model):
    field = cond["field"]
    op = cond["op"]
    value = cond.get("value")
    vals = list(value) if isinstance(value, (list, tuple)) else []
    if field == "tags":
        tags_col = contact_model.tags
        length = func.jsonb_array_length(tags_col)
        if op == "any_of":
            return or_(*[tags_col.contains([v]) for v in vals])
        if op == "none_of":
            return and_(tags_col.isnot(None), *[~tags_col.contains([v]) for v in vals])
        if op == "empty":
            return or_(tags_col.is_(None), length == 0)
        if op == "not_empty":
            return and_(tags_col.isnot(None), length > 0)
        return None
    if field == "dnc":
        if op == "is_true":
            return contact_model.dnc.is_(True)
        if op == "is_false":
            return or_(contact_model.dnc.is_(False), contact_model.dnc.is_(None))
        return None
    if field == "created_at":
        col = contact_model.created_at
        if op == "eq":
            return func.date(col) == value
        if op == "gt":
            return col > value
        if op == "lt":
            return col < value
        if op == "between":
            return col.between(vals[0], vals[1]) if len(vals) == 2 else None
        if op == "empty":
            return col.is_(None)
        if op == "not_empty":
            return col.isnot(None)
        return None
    col = _column_for(field, contact_model)
    if col is None:
        return None
    is_custom = field.startswith(_CUSTOM_PREFIX)
    if op in {"eq", "neq", "gt", "gte", "lt", "lte", "between"}:
        guard = col.op("~")(_NUMERIC_RE)
        num = cast(col, Numeric)
        if op == "between":
            if len(vals) != 2:
                return None
            return and_(guard, num >= vals[0], num <= vals[1])
        cmp = {
            "eq": num == value,
            "neq": num != value,
            "gt": num > value,
            "gte": num >= value,
            "lt": num < value,
            "lte": num <= value,
        }[op]
        return and_(guard, cmp)
    lowered_val = str(value).lower() if value is not None else ""
    if op == "is":
        return func.lower(col) == lowered_val
    if op == "is_not":
        return func.lower(col).is_distinct_from(lowered_val)
    if op == "contains":
        return col.ilike(f"%{value}%")
    if op == "not_contains":
        return or_(col.is_(None), ~col.ilike(f"%{value}%"))
    if op == "any_of":
        return or_(*[func.lower(col) == str(v).lower() for v in vals])
    if op == "none_of":
        return and_(*[func.lower(col).is_distinct_from(str(v).lower()) for v in vals])
    if op == "empty":
        if is_custom:
            return or_(col.is_(None), col == "")
        return or_(col.is_(None), func.length(func.trim(col)) == 0)
    if op == "not_empty":
        if is_custom:
            return and_(col.isnot(None), col != "")
        return and_(col.isnot(None), func.length(func.trim(col)) > 0)
    return None


SAVED_VIEWS_KEY = "contact_views"
MAX_SAVED_VIEWS = 100


def views_revision(views: list) -> str:
    payload = json.dumps(views, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_saved_views(payload: Any) -> list[dict]:
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise ValueError("views must be a list")
    if len(payload) > MAX_SAVED_VIEWS:
        raise ValueError(f"too many saved views (max {MAX_SAVED_VIEWS})")
    clean: list[dict] = []
    for i, view in enumerate(payload):
        if not isinstance(view, dict):
            raise ValueError(f"view {i} must be an object")
        vid = view.get("id")
        name = view.get("name")
        if not isinstance(vid, str) or not vid.strip():
            raise ValueError(f"view {i}: 'id' is required")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"view {i}: 'name' is required")
        query = validate_query(view.get("query"))
        item: dict[str, Any] = {"id": vid.strip(), "name": name.strip()[:120], "query": query}
        q = view.get("q")
        if isinstance(q, str) and q.strip():
            item["q"] = q.strip()[:200]
        company = view.get("company")
        if isinstance(company, str) and company.strip():
            item["company"] = company.strip()[:200]
        clean.append(item)
    return clean
