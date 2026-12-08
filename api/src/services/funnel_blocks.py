from __future__ import annotations
from typing import Any

BLOCK_TYPES: dict[str, dict[str, Any]] = {
    "headline": {"required": ["text"], "answer": False},
    "paragraph": {"required": ["text"], "answer": False},
    "image": {"required": ["url"], "answer": False},
    "video": {"required": ["url"], "answer": False},
    "button": {"required": ["label"], "answer": False},
    "spacer": {"required": [], "answer": False},
    "divider": {"required": [], "answer": False},
    "choice": {"required": ["options"], "answer": True},
    "multi_choice": {"required": ["options"], "answer": True},
    "dropdown": {"required": ["options"], "answer": True},
    "text_input": {"required": [], "answer": True},
    "long_text": {"required": [], "answer": True},
    "email_input": {"required": [], "answer": False},
    "phone_input": {"required": [], "answer": False},
    "testimonial": {"required": ["quote"], "answer": False},
    "stats": {"required": ["items"], "answer": False},
    "faq": {"required": ["items"], "answer": False},
    "calendar": {"required": [], "answer": False},
    "thank_you": {"required": [], "answer": False},
    "redirect": {"required": ["url"], "answer": False},
}
ANSWER_BLOCK_TYPES = frozenset((t for t, spec in BLOCK_TYPES.items() if spec["answer"]))
CAPTURE_BLOCK_TYPES = frozenset({"email_input", "phone_input"})


def is_known_block(block: dict) -> bool:
    return (block or {}).get("type") in BLOCK_TYPES


def is_answer_block(block: dict) -> bool:
    t = (block or {}).get("type")
    spec = BLOCK_TYPES.get(t)
    if spec is None:
        return False
    if t == "text_input":
        return not (block.get("props") or {}).get("contact_field")
    return bool(spec["answer"])


def is_capture_block(block: dict) -> bool:
    t = (block or {}).get("type")
    if t in CAPTURE_BLOCK_TYPES:
        return True
    if t == "text_input" and (block.get("props") or {}).get("contact_field"):
        return True
    return False


def answer_block_count(config: dict | None) -> int:
    return sum((1 for b in (config or {}).get("blocks") or [] if is_answer_block(b)))


def validate_block(block: dict) -> list[str]:
    t = (block or {}).get("type")
    spec = BLOCK_TYPES.get(t)
    if spec is None:
        return [f"unknown block type {t!r}"]
    props = block.get("props") or {}
    return [f"{t} missing required prop {p!r}" for p in spec["required"] if not props.get(p)]


def validate_page(config: dict | None) -> list[str]:
    errors: list[str] = []
    blocks = (config or {}).get("blocks") or []
    for b in blocks:
        errors.extend(validate_block(b))
    n = sum((1 for b in blocks if is_answer_block(b)))
    if n > 1:
        errors.append(f"page has {n} answer blocks (max 1 per page)")
    return errors


def derive_kind(config: dict | None) -> str:
    blocks = (config or {}).get("blocks") or []
    types = {b.get("type") for b in blocks}
    if "calendar" in types:
        return "booking"
    if "thank_you" in types or "redirect" in types:
        return "result"
    if any((is_capture_block(b) for b in blocks)):
        return "capture"
    if any((is_answer_block(b) for b in blocks)):
        return "question"
    return "content"


def _capture_field_block(field: str, idx: int, key: str | None) -> dict:
    field = str(field)
    bid = f"{key or 'p'}-b{idx}"
    if field == "email":
        return {
            "id": bid,
            "type": "email_input",
            "props": {"label": "Email", "contact_field": "email"},
        }
    if field == "phone":
        return {
            "id": bid,
            "type": "phone_input",
            "props": {"label": "Phone", "contact_field": "phone"},
        }
    return {
        "id": bid,
        "type": "text_input",
        "props": {"label": field.replace("_", " ").title(), "contact_field": field},
    }


def upgrade_step_config(kind: str, config: dict | None) -> dict:
    config = dict(config or {})
    if config.get("v") == 2:
        return config
    key = config.get("key")
    name = (
        config.get("name") or config.get("headline") or config.get("question") or str(key or kind)
    )
    blocks: list[dict] = []

    def add(btype: str, props: dict | None = None) -> None:
        blocks.append({"id": f"{key or 'p'}-b{len(blocks)}", "type": btype, "props": props or {}})

    if kind == "question":
        q = config.get("question") or config.get("headline")
        if q:
            add("headline", {"text": str(q)})
        add("choice", {"key": key, "options": config.get("options") or []})
    elif kind == "content":
        if config.get("headline"):
            add("headline", {"text": str(config["headline"])})
        if config.get("body"):
            add("paragraph", {"text": str(config["body"])})
        add("button", {"label": str(config.get("cta") or "Continue"), "action": "next"})
    elif kind == "capture":
        if config.get("headline"):
            add("headline", {"text": str(config["headline"])})
        fields = config.get("fields") or ["first_name", "email", "phone"]
        for f in fields:
            blocks.append(_capture_field_block(f, len(blocks), key))
        add("button", {"label": str(config.get("cta") or "Submit"), "action": "submit"})
    elif kind == "result":
        add(
            "thank_you",
            {
                "headline": str(config.get("headline") or "Thank you!"),
                "body": str(config.get("body") or ""),
            },
        )
    elif kind == "booking":
        if config.get("headline"):
            add("headline", {"text": str(config["headline"])})
        add("calendar", {"calendar_slug": config.get("calendar_slug")})
    elif kind == "payment":
        pass
    elif config.get("headline"):
        add("headline", {"text": str(config["headline"])})
    settings = {
        "show_progress": bool(config.get("show_progress", True)),
        "show_back": bool(config.get("show_back", True)),
        "next_label": str(config.get("next_label") or config.get("cta") or "Continue"),
    }
    return {"v": 2, "name": str(name), "key": key, "blocks": blocks, "settings": settings}
