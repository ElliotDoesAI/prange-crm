from __future__ import annotations
import logging
import re
import uuid
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.intake_form import IntakeFormDef

logger = logging.getLogger(__name__)
QUESTION_TYPES = ("text", "long_text", "select", "multi_select", "list", "file_request", "special")
KNOWN_SPECIALS = (
    "service_area_map",
    "brand_color",
    "confirm",
    "domain_access",
    "connect_calendar",
    "connect_phone",
)
_ALLOWED_QUESTION_KEYS = frozenset(
    {"key", "label", "type", "options", "required", "special", "section", "help"}
)
_KEY_RE = re.compile("^[A-Za-z0-9_]{1,80}$")
MAX_QUESTIONS = 100
MAX_OPTIONS = 100


def _q(
    key: str,
    label: str,
    qtype: str,
    *,
    section: str,
    required: bool = False,
    options: list | None = None,
    special: str | None = None,
    help: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "key": key,
        "label": label,
        "type": qtype,
        "required": required,
        "section": section,
    }
    if options is not None:
        out["options"] = options
    if special is not None:
        out["special"] = special
    if help is not None:
        out["help"] = help
    return out


_US_STATES = [
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "DC",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
]
_REGISTRARS = [
    "GoDaddy",
    "Namecheap",
    "Google Domains / Squarespace",
    "Cloudflare",
    "Porkbun",
    "Name.com",
    "Bluehost",
    "HostGator",
    "Network Solutions",
    "Hover",
    "IONOS",
    "Dynadot",
    "Other",
]


def default_questions() -> list[dict[str, Any]]:
    return [
        _q("company", "Company name", "text", section="Business", required=True),
        _q("services", "Which services do you offer?", "list", section="Business"),
        _q("notes", "What else would you like us to know?", "long_text", section="Business"),
    ]


def validate_questions(questions: Any) -> str | None:
    if not isinstance(questions, list):
        return "questions must be a list"
    if not questions:
        return "questions must not be empty"
    if len(questions) > MAX_QUESTIONS:
        return f"too many questions (max {MAX_QUESTIONS})"
    seen: set[str] = set()
    for i, q in enumerate(questions):
        where = f"questions[{i}]"
        if not isinstance(q, dict):
            return f"{where} must be an object"
        unknown = set(q) - _ALLOWED_QUESTION_KEYS
        if unknown:
            return f"{where} has unknown keys: {sorted(unknown)}"
        key = q.get("key")
        if not isinstance(key, str) or not _KEY_RE.match(key):
            return f"{where}.key must be 1-80 chars of letters/digits/underscore"
        if key in seen:
            return f"duplicate question key: {key}"
        seen.add(key)
        label = q.get("label")
        if not isinstance(label, str) or not 0 < len(label) <= 300:
            return f"{where}.label must be 1-300 characters"
        qtype = q.get("type")
        if qtype not in QUESTION_TYPES:
            return f"{where}.type must be one of {QUESTION_TYPES}"
        if "required" in q and (not isinstance(q["required"], bool)):
            return f"{where}.required must be true or false"
        if "section" in q and (not isinstance(q["section"], str) or len(q["section"]) > 80):
            return f"{where}.section must be a string (max 80 chars)"
        if "help" in q and (not isinstance(q["help"], str) or len(q["help"]) > 500):
            return f"{where}.help must be a string (max 500 chars)"
        if qtype == "special":
            if q.get("special") not in KNOWN_SPECIALS:
                return f"{where}.special must be one of {KNOWN_SPECIALS}"
        elif "special" in q:
            return f"{where}.special is only valid on type 'special'"
        options = q.get("options")
        if options is not None:
            if not isinstance(options, list) or len(options) > MAX_OPTIONS:
                return f"{where}.options must be a list (max {MAX_OPTIONS})"
            for opt in options:
                if isinstance(opt, str):
                    if not 0 < len(opt) <= 200:
                        return f"{where}.options entries must be 1-200 characters"
                elif isinstance(opt, dict):
                    if set(opt) - {"value", "label"}:
                        return f"{where}.options entries allow only value/label"
                    if not isinstance(opt.get("value"), str) or not isinstance(
                        opt.get("label"), str
                    ):
                        return f"{where}.options value/label must be strings"
                else:
                    return f"{where}.options entries must be strings or value/label objects"
        if qtype in ("select", "multi_select") and (not options):
            return f"{where}.options must have at least one choice for type '{qtype}'"
    return None


def code_default_payload() -> dict[str, Any]:
    return {"version": 0, "questions": default_questions(), "source": "code_default"}


def normalize_questions_for_serving(questions: Any) -> list:
    out: list = []
    for q in questions or []:
        if isinstance(q, dict) and q.get("type") == "multi_select" and (not q.get("options")):
            q = {k: v for k, v in q.items() if k != "options"}
            q["type"] = "list"
        out.append(q)
    return out


async def get_active_def(db: AsyncSession, org_id: uuid.UUID) -> IntakeFormDef | None:
    return (
        await db.execute(
            select(IntakeFormDef).where(
                IntakeFormDef.org_id == org_id, IntakeFormDef.status == "active"
            )
        )
    ).scalar_one_or_none()


async def resolve_active_def(
    db: AsyncSession, org_id: uuid.UUID, parent_org_id: uuid.UUID | None = None
) -> IntakeFormDef | None:
    row = await get_active_def(db, org_id)
    if row is not None:
        return row
    if parent_org_id is not None:
        return await get_active_def(db, parent_org_id)
    return None


async def ensure_default_def(db: AsyncSession, org_id: uuid.UUID) -> IntakeFormDef:
    row = await get_active_def(db, org_id)
    if row is not None:
        return row
    row = IntakeFormDef(
        org_id=org_id,
        version=1,
        status="active",
        questions=default_questions(),
        created_by="system",
        meta={"seed": "guided-funnel-transcription-2026-07-12"},
    )
    db.add(row)
    await db.flush()
    logger.info("intake_form_defs.seeded org=%s version=1", org_id)
    return row


async def serve_active_def(
    db: AsyncSession, org_id: uuid.UUID, parent_org_id: uuid.UUID | None = None
) -> IntakeFormDef:
    row = await resolve_active_def(db, org_id, parent_org_id)
    if row is not None:
        return row
    return await ensure_default_def(db, parent_org_id or org_id)


async def put_questions(
    db: AsyncSession, org_id: uuid.UUID, questions: list, *, actor: str
) -> IntakeFormDef:
    current = await ensure_default_def(db, org_id)
    current.status = "retired"
    new_row = IntakeFormDef(
        org_id=org_id,
        version=current.version + 1,
        status="active",
        questions=questions,
        created_by=actor,
    )
    db.add(new_row)
    await db.flush()
    logger.info(
        "intake_form_defs.version_bumped org=%s %d -> %d", org_id, current.version, new_row.version
    )
    return new_row


async def active_form_version(
    db: AsyncSession, org_id: uuid.UUID, parent_org_id: uuid.UUID | None = None
) -> int:
    row = await resolve_active_def(db, org_id, parent_org_id)
    return row.version if row is not None else 0
