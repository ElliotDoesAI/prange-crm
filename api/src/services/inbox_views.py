from __future__ import annotations
import uuid

VIEW_MODES: tuple[str, ...] = ("all", "unread", "read", "starred", "recents")
DIRECTIONS: tuple[str, ...] = ("inbound", "outbound")


class InboxViewError(ValueError):
    pass


def normalize_filters(raw: dict | None) -> dict:
    raw = raw or {}
    if not isinstance(raw, dict):
        raise InboxViewError("filters must be an object")
    out: dict = {}
    view = raw.get("view")
    if view is not None:
        if view not in VIEW_MODES:
            raise InboxViewError(f"unknown view {view!r} (allowed: {', '.join(VIEW_MODES)})")
        out["view"] = view
    assigned_to = raw.get("assigned_to")
    if assigned_to not in (None, ""):
        try:
            out["assigned_to"] = str(uuid.UUID(str(assigned_to)))
        except (ValueError, AttributeError, TypeError):
            raise InboxViewError(f"assigned_to must be a UUID, got {assigned_to!r}")
    tags = raw.get("tags")
    if tags not in (None, []):
        if not isinstance(tags, list) or not all((isinstance(t, str) for t in tags)):
            raise InboxViewError("tags must be a list of strings")
        seen: set[str] = set()
        clean: list[str] = []
        for t in tags:
            t = t.strip()
            if t and t not in seen:
                seen.add(t)
                clean.append(t)
        if clean:
            out["tags"] = clean
    channel = raw.get("channel")
    if channel not in (None, ""):
        if not isinstance(channel, str):
            raise InboxViewError("channel must be a string")
        out["channel"] = channel.strip()
    direction = raw.get("direction")
    if direction not in (None, ""):
        if direction not in DIRECTIONS:
            raise InboxViewError(
                f"unknown direction {direction!r} (allowed: {', '.join(DIRECTIONS)})"
            )
        out["direction"] = direction
    return out


def merge_params_into_filters(
    base: dict | None,
    *,
    view: str | None = None,
    assigned_to: str | None = None,
    tag: str | None = None,
    channel: str | None = None,
    direction: str | None = None,
) -> dict:
    merged = dict(base or {})
    if view is not None:
        merged["view"] = view
    if assigned_to is not None:
        merged["assigned_to"] = assigned_to
    if tag is not None:
        merged["tags"] = [tag]
    if channel is not None:
        merged["channel"] = channel
    if direction is not None:
        merged["direction"] = direction
    return normalize_filters(merged)


SYSTEM_VIEWS: list[dict] = [
    {
        "id": "sys_unread",
        "name": "Unread",
        "icon": "mail",
        "filters": {"view": "unread"},
        "position": 0,
        "system": True,
    },
    {
        "id": "sys_recents",
        "name": "Recents",
        "icon": "clock",
        "filters": {"view": "recents"},
        "position": 1,
        "system": True,
    },
    {
        "id": "sys_starred",
        "name": "Starred",
        "icon": "star",
        "filters": {"view": "starred"},
        "position": 2,
        "system": True,
    },
    {
        "id": "sys_all",
        "name": "All",
        "icon": "inbox",
        "filters": {"view": "all"},
        "position": 3,
        "system": True,
    },
]
SYSTEM_VIEW_IDS: frozenset[str] = frozenset((v["id"] for v in SYSTEM_VIEWS))


def _default_system_view(view_id: str) -> dict:
    for v in SYSTEM_VIEWS:
        if v["id"] == view_id:
            return dict(v, filters=dict(v["filters"]))
    raise KeyError(view_id)


def seed_system_views(stored: list | None) -> tuple[list[dict], bool]:
    stored = list(stored or [])
    by_id = {v.get("id"): v for v in stored if isinstance(v, dict) and v.get("id")}
    changed = False
    for sysv in SYSTEM_VIEWS:
        if sysv["id"] not in by_id:
            stored.append(_default_system_view(sysv["id"]))
            changed = True
    for v in stored:
        if isinstance(v, dict) and v.get("id") in SYSTEM_VIEW_IDS:
            if not v.get("system"):
                v["system"] = True
                changed = True
    stored.sort(key=lambda v: (v.get("position", 999), str(v.get("name", ""))))
    return (stored, changed)


def validate_views(payload: list | None) -> list[dict]:
    if payload is None:
        payload = []
    if not isinstance(payload, list):
        raise InboxViewError("views payload must be a list")
    out: list[dict] = []
    seen_ids: set[str] = set()
    for idx, row in enumerate(payload):
        if not isinstance(row, dict):
            raise InboxViewError(f"view #{idx} must be an object")
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise InboxViewError(f"view #{idx} requires a non-empty name")
        vid = row.get("id")
        if vid is not None and (not isinstance(vid, str)):
            raise InboxViewError(f"view #{idx} id must be a string")
        is_system = vid in SYSTEM_VIEW_IDS
        if vid is None:
            vid = f"view_{uuid.uuid4().hex[:12]}"
        if vid in seen_ids:
            raise InboxViewError(f"duplicate view id {vid!r}")
        seen_ids.add(vid)
        filters = normalize_filters(row.get("filters"))
        position = row.get("position", idx)
        if not isinstance(position, int):
            raise InboxViewError(f"view #{idx} position must be an integer")
        icon = row.get("icon")
        if icon is not None and (not isinstance(icon, str)):
            raise InboxViewError(f"view #{idx} icon must be a string")
        out.append(
            {
                "id": vid,
                "name": name.strip(),
                "icon": icon,
                "filters": filters,
                "position": position,
                "system": bool(is_system),
            }
        )
    present_ids = {v["id"] for v in out}
    for sysv in SYSTEM_VIEWS:
        if sysv["id"] not in present_ids:
            v = _default_system_view(sysv["id"])
            v["position"] = len(out)
            out.append(v)
    out.sort(key=lambda v: (v.get("position", 999), str(v.get("name", ""))))
    return out
