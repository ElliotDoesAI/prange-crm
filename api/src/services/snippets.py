from __future__ import annotations
import uuid
from datetime import datetime, timezone

MAX_TITLE_LEN = 120
MAX_BODY_LEN = 5000
MAX_SNIPPETS = 200


class SnippetError(ValueError):
    pass


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _coerce_one(raw: object, seen_ids: set[str]) -> dict:
    if not isinstance(raw, dict):
        raise SnippetError("each snippet must be an object")
    title = raw.get("title")
    body = raw.get("body")
    if not isinstance(title, str) or not title.strip():
        raise SnippetError("snippet title is required")
    if not isinstance(body, str) or not body.strip():
        raise SnippetError("snippet body is required")
    title = title.strip()
    body = body.strip()
    if len(title) > MAX_TITLE_LEN:
        raise SnippetError(f"snippet title must be ≤ {MAX_TITLE_LEN} characters")
    if len(body) > MAX_BODY_LEN:
        raise SnippetError(f"snippet body must be ≤ {MAX_BODY_LEN} characters")
    sid = raw.get("id")
    if not isinstance(sid, str) or not sid.strip():
        sid = str(uuid.uuid4())
    else:
        sid = sid.strip()
    if sid in seen_ids:
        raise SnippetError(f"duplicate snippet id {sid!r}")
    seen_ids.add(sid)
    return {"id": sid, "title": title, "body": body, "updated_at": _now_iso()}


def validate_snippets(payload: object) -> list[dict]:
    if not isinstance(payload, list):
        raise SnippetError("snippets must be a list")
    if len(payload) > MAX_SNIPPETS:
        raise SnippetError(f"at most {MAX_SNIPPETS} snippets are allowed")
    seen: set[str] = set()
    return [_coerce_one(item, seen) for item in payload]


def stored_snippets(raw: object) -> list[dict]:
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    for item in raw:
        if (
            isinstance(item, dict)
            and isinstance(item.get("id"), str)
            and isinstance(item.get("title"), str)
            and isinstance(item.get("body"), str)
        ):
            out.append(
                {
                    "id": item["id"],
                    "title": item["title"],
                    "body": item["body"],
                    "updated_at": item.get("updated_at"),
                }
            )
    return out
