from __future__ import annotations
import logging
import re
import uuid
from dataclasses import dataclass, field as dc_field
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Tenant
from src.services.agent_autopopulate import extract_contact_fields
from src.services.agent_governance import ALLOWED_CONTACT_FIELDS, create_proposal, log_action
from src.services.timeline import record

log = logging.getLogger(__name__)
AGENT = "agent:autopopulate"
COMPLETED = "completed"
PROVIDER_FAILED = "provider-failed"
SKIP = "skip"
ENRICH_MAX_ATTEMPTS_PER_INBOUND = 2
_CORE = ["first_name", "last_name", "company", "email"]
_CUSTOM = ["service_need", "address", "city", "state", "budget", "timeline"]
_NAME_FIELDS = {"first_name", "last_name"}
_BUSINESS_TOKENS = {
    "landscaping",
    "landscape",
    "lawn",
    "lawns",
    "services",
    "service",
    "plumbing",
    "electric",
    "electrical",
    "hvac",
    "heating",
    "cooling",
    "roofing",
    "roof",
    "construction",
    "contracting",
    "contractors",
    "contractor",
    "llc",
    "inc",
    "incorporated",
    "co",
    "corp",
    "company",
    "group",
    "solutions",
    "enterprises",
    "enterprise",
    "sons",
    "brothers",
    "bros",
    "painting",
    "painters",
    "cleaning",
    "cleaners",
    "pressure",
    "washing",
    "detailing",
    "fence",
    "fencing",
    "concrete",
    "paving",
    "irrigation",
    "tree",
    "trees",
    "pool",
    "pools",
    "remodeling",
    "remodel",
    "restoration",
    "exteriors",
    "exterior",
    "builders",
    "build",
    "design",
    "designs",
    "nursery",
    "garden",
    "gardening",
    "outdoor",
    "outdoors",
    "properties",
    "property",
    "maintenance",
    "mgmt",
    "management",
    "pros",
    "pro",
    "handyman",
    "junk",
    "removal",
    "moving",
    "movers",
    "pest",
    "control",
    "septic",
    "drain",
    "sewer",
    "appliance",
    "repair",
    "windows",
    "window",
    "gutter",
    "gutters",
    "siding",
    "flooring",
    "tile",
    "masonry",
    "excavation",
    "grading",
    "snow",
    "removal",
    "deck",
    "decks",
    "patio",
    "patios",
    "hardscape",
    "hardscapes",
}
_GENERIC_LOCALS = {
    "info",
    "sales",
    "admin",
    "contact",
    "hello",
    "office",
    "support",
    "team",
    "accounts",
    "accounting",
    "billing",
    "noreply",
    "no-reply",
    "donotreply",
    "mail",
    "inquiries",
    "inquiry",
    "jobs",
    "hr",
    "service",
    "services",
    "help",
    "marketing",
    "owner",
    "manager",
    "general",
    "main",
    "booking",
    "bookings",
    "scheduling",
    "dispatch",
    "estimates",
    "quote",
    "quotes",
    "customerservice",
}
_ALPHA_NAME_RE = re.compile("^[A-Za-z][A-Za-z'\\-]{1,19}$")
_VOWELS = set("aeiouy")
_MAX_NAME_TOKEN = 12


def _plausible_name_token(tok: str) -> bool:
    t = tok.strip()
    if not (_ALPHA_NAME_RE.match(t) and 2 <= len(t) <= _MAX_NAME_TOKEN):
        return False
    if not set(t.lower()) & _VOWELS:
        return False
    if t.lower() in _GENERIC_LOCALS or looks_like_business(t):
        return False
    return True


def _collapse(s: str | None) -> str:
    return re.sub("[^a-z]", "", (s or "").lower())


def looks_like_business(name: str | None) -> bool:
    if not name:
        return False
    s = name.strip()
    if not s:
        return False
    if "&" in s:
        return True
    tokens = [t.strip(".,").lower() for t in re.split("\\s+", s) if t.strip(".,")]
    if any((t in _BUSINESS_TOKENS for t in tokens)):
        return True
    return False


def looks_like_person_name(name: str | None) -> bool:
    if not name:
        return False
    tokens = [t for t in re.split("\\s+", name.strip()) if t]
    if not tokens or len(tokens) > 3:
        return False
    if looks_like_business(name):
        return False
    return all((_ALPHA_NAME_RE.match(t) for t in tokens))


def is_placeholder_first_name(first_name: str | None, company: str | None) -> bool:
    if not first_name or not first_name.strip():
        return True
    fn = first_name.strip()
    if company and fn.lower() == company.strip().lower():
        return True
    if looks_like_business(fn):
        return True
    return False


def name_from_email(email: str | None, company: str | None = None) -> tuple[str | None, str | None]:
    if not email or "@" not in email:
        return (None, None)
    local = email.split("@", 1)[0].strip().lower()
    if not local or local in _GENERIC_LOCALS or looks_like_business(local):
        return (None, None)
    parts = [p for p in re.split("[._\\-]+", local) if p]
    if not parts or len(parts) > 2:
        return (None, None)
    if any((not _plausible_name_token(p) for p in parts)):
        return (None, None)
    first = parts[0].capitalize()
    last = parts[1].capitalize() if len(parts) == 2 else None
    comp = _collapse(company)
    cand = _collapse((first or "") + (last or ""))
    if comp and cand and (cand in comp or comp in cand):
        return (None, None)
    return (first, last)


@dataclass
class EnrichmentPlan:
    auto_core: dict[str, Any] = dc_field(default_factory=dict)
    auto_custom: dict[str, Any] = dc_field(default_factory=dict)
    propose_core: dict[str, Any] = dc_field(default_factory=dict)
    propose_custom: dict[str, Any] = dc_field(default_factory=dict)
    provenance: dict[str, Any] = dc_field(default_factory=dict)

    @property
    def has_auto(self) -> bool:
        return bool(self.auto_core or self.auto_custom)

    @property
    def has_propose(self) -> bool:
        return bool(self.propose_core or self.propose_custom)

    @property
    def empty(self) -> bool:
        return not (self.has_auto or self.has_propose)


@dataclass
class EnrichmentOutcome:
    status: str
    result: dict[str, Any] | None = None
    error: str | None = None


def needs_enrichment(current: dict[str, Any]) -> bool:
    if is_placeholder_first_name(current.get("first_name"), current.get("company")):
        return True
    if not (current.get("email") or "").strip():
        return True
    if not (current.get("company") or "").strip():
        return True
    if not (current.get("last_name") or "").strip():
        return True
    custom = current.get("custom") or {}
    if any((not custom.get(k) for k in _CUSTOM)):
        return True
    return False


def decide_enrichment(
    current: dict[str, Any], facts: list[dict[str, Any]], *, mode: str = "auto"
) -> EnrichmentPlan:
    plan = EnrichmentPlan()
    custom = current.get("custom") or {}
    company = current.get("company")

    def _add_auto(field: str, value: str, quote: str, basis: str, conf: str) -> None:
        if field in _CORE:
            plan.auto_core[field] = value
        else:
            plan.auto_custom[field] = value
        plan.provenance[field] = {
            "old": current.get(field) if field in _CORE else custom.get(field),
            "value": value,
            "quote": quote,
            "confidence": conf,
            "basis": basis,
        }

    def _add_propose(field: str, value: str, quote: str, conf: str) -> None:
        if field in _CORE:
            plan.propose_core[field] = value
        else:
            plan.propose_custom[field] = value
        plan.provenance[field] = {
            "old": current.get(field) if field in _CORE else custom.get(field),
            "value": value,
            "quote": quote,
            "confidence": conf,
            "basis": "transcript",
        }

    for f in facts:
        field = str(f.get("field") or "")
        value = str(f.get("value") or "").strip()
        quote = str(f.get("quote") or "")
        conf = str(f.get("confidence") or "")
        if not value or field not in _CORE + _CUSTOM:
            continue
        if field in _CORE:
            if field not in ALLOWED_CONTACT_FIELDS:
                continue
            cur = (
                (current.get(field) or "").strip()
                if isinstance(current.get(field), str)
                else current.get(field)
            )
            if not cur:
                _add_auto(field, value, quote, "missing_field", conf)
            elif (
                field in _NAME_FIELDS
                and is_placeholder_first_name(cur, company)
                and looks_like_person_name(value)
                and (conf == "high")
            ):
                _add_auto(field, value, quote, "placeholder_correction", conf)
            elif str(cur).strip().lower() == value.lower():
                continue
            else:
                _add_propose(field, value, quote, conf)
        elif not custom.get(field):
            _add_auto(field, value, quote, "missing_field", conf)
        elif str(custom.get(field)).strip().lower() == value.lower():
            continue
        else:
            _add_propose(field, value, quote, conf)
    if (
        "first_name" not in plan.auto_core
        and "first_name" not in plan.propose_core
        and is_placeholder_first_name(current.get("first_name"), company)
    ):
        efirst, elast = name_from_email(current.get("email"), company)
        if efirst:
            _add_auto(
                "first_name", efirst, str(current.get("email") or ""), "email_local_part", "high"
            )
            if elast and (not (current.get("last_name") or "").strip()):
                _add_auto(
                    "last_name", elast, str(current.get("email") or ""), "email_local_part", "high"
                )
    if mode == "propose":
        plan.propose_core.update(plan.auto_core)
        plan.propose_custom.update(plan.auto_custom)
        plan.auto_core = {}
        plan.auto_custom = {}
    return plan


async def resolve_enrich_config(db: AsyncSession, org_id: uuid.UUID) -> tuple[bool, str]:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    cfg = ((tenant.agent_config or {}).get("auto_enrich") if tenant else None) or {}
    enabled = cfg.get("enabled", True) is not False
    mode = "propose" if str(cfg.get("mode", "auto")).lower() == "propose" else "auto"
    return (enabled, mode)


def _contact_view(contact: Contact) -> dict[str, Any]:
    return {
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "company": contact.company,
        "email": contact.email,
        "custom": dict(contact.custom or {}),
    }


def _change_summary(plan: EnrichmentPlan) -> str:
    bits = []
    for k, v in {**plan.auto_core, **plan.auto_custom}.items():
        prov = plan.provenance.get(k) or {}
        old = prov.get("old")
        bits.append(f"**{k}**: {old or '∅'} → {v}")
    return "; ".join(bits)


async def apply_enrichment(
    db: AsyncSession,
    org_id: uuid.UUID,
    contact: Contact,
    plan: EnrichmentPlan,
    *,
    source: str,
    source_id: str | None = None,
    channel: str = "ai-proposals",
) -> dict[str, Any]:
    result: dict[str, Any] = {"applied": {}, "proposed": None}
    if plan.has_auto:
        applied_core: dict[str, Any] = {}
        for k, v in plan.auto_core.items():
            if k in ALLOWED_CONTACT_FIELDS:
                setattr(contact, k, v)
                applied_core[k] = v
        if plan.auto_custom:
            custom = dict(contact.custom or {})
            custom.update(plan.auto_custom)
            contact.custom = custom
        contact.updated_by = AGENT
        await db.flush()
        changes = {k: plan.provenance.get(k) for k in {**plan.auto_core, **plan.auto_custom}}
        await log_action(
            db,
            org_id=org_id,
            agent=AGENT,
            action_type="auto_field_write",
            target_type="contact",
            target_id=contact.id,
            input={"core": applied_core, "custom": plan.auto_custom},
            reasoning=f"auto-reflection from {source} touchpoint",
            output={"changes": changes, "source": source, "source_id": source_id},
            risk="low",
            status="applied",
            actor=AGENT,
        )
        quote = ""
        for k in ("first_name", "last_name", "company"):
            prov = changes.get(k) or {}
            if prov.get("quote"):
                quote = str(prov["quote"])[:160]
                break
        body = f"🪄 Auto-updated from {source}: {_change_summary(plan)}"
        if quote:
            body += f'\n\n_heard: "{quote}"_'
        await record(
            db,
            org_id=org_id,
            contact_id=contact.id,
            kind="note",
            body=body,
            actor=AGENT,
            meta={
                "auto_enrich": True,
                "source": source,
                "source_id": source_id,
                "changes": changes,
            },
        )
        result["applied"] = {"core": applied_core, "custom": plan.auto_custom}
    if plan.has_propose:
        name = f"{contact.first_name or ''} {contact.last_name or ''}".strip() or "this contact"
        filled = ", ".join(list(plan.propose_core) + list(plan.propose_custom))
        prop = await create_proposal(
            db,
            org_id=org_id,
            agent=AGENT,
            kind="field_write",
            title=f"Update {filled} for {name}",
            summary=f"Heard on the {source} touchpoint - propose updating: "
            + "; ".join(
                (f"**{k}** = {v}" for k, v in {**plan.propose_core, **plan.propose_custom}.items())
            ),
            payload={"fields": plan.propose_core, "custom": plan.propose_custom},
            provenance={"source": source, "source_id": source_id, "facts": plan.provenance},
            target_type="contact",
            target_id=contact.id,
            channel=channel,
        )
        result["proposed"] = str(prop.id)
    return result


async def enrich_contact_from_text(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    contact_id: uuid.UUID,
    transcript: str | None,
    summary: str | None = None,
    source: str = "call",
    source_id: str | None = None,
) -> dict[str, Any] | None:
    try:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id)
            )
        ).scalar_one_or_none()
        if contact is None:
            return None
        enabled, mode = await resolve_enrich_config(db, org_id)
        if not enabled:
            return None
        view = _contact_view(contact)
        if not needs_enrichment(view):
            return None
        facts: list[dict[str, Any]] = []
        if transcript and len(transcript.strip()) >= 80:
            facts = await extract_contact_fields(transcript, summary, org_id=org_id)
        plan = decide_enrichment(view, facts, mode=mode)
        if plan.empty:
            return None
        return await apply_enrichment(db, org_id, contact, plan, source=source, source_id=source_id)
    except Exception as exc:
        log.warning("agent_enrich.from_text_failed contact=%s %s", contact_id, str(exc)[:200])
        return None


async def _recent_touchpoint_text(
    db: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID, *, limit: int = 25
) -> str:
    from src.core.models.activity import Activity

    acts = (
        (
            await db.execute(
                select(Activity)
                .where(
                    Activity.org_id == org_id,
                    Activity.contact_id == contact_id,
                    Activity.kind.in_(["sms", "email", "call"]),
                )
                .order_by(Activity.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    chunks: list[str] = []
    for a in acts:
        meta = a.meta or {}
        if a.kind == "call":
            t = meta.get("transcript")
            if isinstance(t, str) and t.strip():
                chunks.append(f"[call] {t.strip()}")
        elif a.direction == "inbound" and a.body and a.body.strip():
            chunks.append(f"[{a.kind} from prospect] {a.body.strip()}")
        elif a.body and a.body.strip():
            chunks.append(f"[{a.kind} to prospect] {a.body.strip()}")
    blob = "\n".join(chunks)
    return blob[:12000]


async def enrich_contact_from_conversation(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    contact_id: uuid.UUID,
    source: str = "message",
    source_id: str | None = None,
) -> EnrichmentOutcome:
    try:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id)
            )
        ).scalar_one_or_none()
        if contact is None:
            return EnrichmentOutcome(status=SKIP)
        enabled, mode = await resolve_enrich_config(db, org_id)
        if not enabled:
            return EnrichmentOutcome(status=SKIP)
        view = _contact_view(contact)
        if not needs_enrichment(view):
            return EnrichmentOutcome(status=SKIP)
        blob = await _recent_touchpoint_text(db, org_id, contact_id)
        facts: list[dict[str, Any]] = []
        provider_called = False
        try:
            if blob and len(blob.strip()) >= 80:
                provider_called = True
                facts = await extract_contact_fields(blob, org_id=org_id)
        except Exception as exc:
            log.warning(
                "agent_enrich.from_conversation_failed contact=%s %s", contact_id, str(exc)[:200]
            )
            return EnrichmentOutcome(status=PROVIDER_FAILED, error=str(exc)[:200])
        plan = decide_enrichment(view, facts, mode=mode)
        if plan.empty:
            if provider_called and (not facts):
                return EnrichmentOutcome(status=PROVIDER_FAILED, error="provider returned no facts")
            return EnrichmentOutcome(status=COMPLETED)
        result = await apply_enrichment(
            db, org_id, contact, plan, source=source, source_id=source_id
        )
        return EnrichmentOutcome(status=COMPLETED, result=result)
    except Exception as exc:
        log.warning(
            "agent_enrich.from_conversation_failed contact=%s %s", contact_id, str(exc)[:200]
        )
        return EnrichmentOutcome(status=PROVIDER_FAILED, error=str(exc)[:200])


def _attempt_inbound(custom: dict[str, Any]) -> str | None:
    err = custom.get("_enrich_last_error")
    if isinstance(err, dict):
        inbound = err.get("inbound")
        return inbound if isinstance(inbound, str) else None
    return None


async def enrich_recent_active(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    since_hours: int = 12,
    limit: int = 50,
    now: datetime | None = None,
) -> dict[str, Any]:
    from sqlalchemy import text as _text

    enabled = (await resolve_enrich_config(db, org_id))[0]
    if not enabled:
        return {"org_id": str(org_id), "status": "disabled", "processed": 0, "applied": 0}
    now_ts = now or datetime.now(timezone.utc)
    since = now_ts - timedelta(hours=since_hours)
    rows = (
        await db.execute(
            _text(
                "SELECT contact_id, MAX(created_at) AS last_in FROM crm.activities WHERE org_id = :o AND contact_id IS NOT NULL AND kind IN ('sms','email') AND direction = 'inbound' AND created_at >= :since GROUP BY contact_id ORDER BY MAX(created_at) DESC LIMIT :lim"
            ),
            {"o": str(org_id), "since": since, "lim": limit},
        )
    ).all()
    processed = applied = proposed = 0
    for contact_id, last_in in rows:
        contact = (
            await db.execute(
                select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id)
            )
        ).scalar_one_or_none()
        if contact is None or not needs_enrichment(_contact_view(contact)):
            continue
        custom = dict(contact.custom or {})
        seen = custom.get("_enrich_seen_at")
        if seen and last_in is not None and (str(seen) >= last_in.isoformat()):
            continue
        attempts = int(custom.get("_enrich_attempts") or 0)
        attempt_in = _attempt_inbound(custom)
        inbound_iso = last_in.isoformat() if last_in is not None else None
        if inbound_iso is not None and attempt_in not in (None, inbound_iso):
            attempts = 0
        if attempts >= ENRICH_MAX_ATTEMPTS_PER_INBOUND:
            continue
        processed += 1
        outcome = await enrich_contact_from_conversation(
            db, org_id, contact_id=contact.id, source="message"
        )
        status = getattr(outcome, "status", None)
        custom = dict(contact.custom or {})
        if status == COMPLETED:
            custom["_enrich_seen_at"] = inbound_iso
            custom.pop("_enrich_attempts", None)
            custom.pop("_enrich_last_error", None)
            contact.custom = custom
            await db.flush()
            res = getattr(outcome, "result", None) or {}
            if res.get("applied", {}).get("core") or res.get("applied", {}).get("custom"):
                applied += 1
            if res.get("proposed"):
                proposed += 1
        elif status == PROVIDER_FAILED:
            prev_in = _attempt_inbound(custom)
            n = int(custom.get("_enrich_attempts") or 0)
            if inbound_iso is not None and prev_in not in (None, inbound_iso):
                n = 0
            custom["_enrich_attempts"] = n + 1
            custom["_enrich_last_error"] = {
                "message": (getattr(outcome, "error", None) or "provider-failed")[:200],
                "at": now_ts.isoformat(),
                "inbound": inbound_iso,
            }
            contact.custom = custom
            await db.flush()
    return {
        "org_id": str(org_id),
        "status": "ok",
        "processed": processed,
        "applied": applied,
        "proposed": proposed,
    }


async def backfill_enrichment(
    db: AsyncSession, org_id: uuid.UUID, *, limit: int = 200, dry_run: bool = False
) -> dict[str, Any]:
    enabled, mode = await resolve_enrich_config(db, org_id)
    if not enabled:
        return {
            "org_id": str(org_id),
            "status": "disabled",
            "dry_run": dry_run,
            "examined": 0,
            "candidates": 0,
            "applied": 0,
            "proposed": 0,
            "samples": [],
        }
    contacts = (
        (
            await db.execute(
                select(Contact)
                .where(Contact.org_id == org_id)
                .order_by(Contact.created_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )
    examined = candidates = applied = proposed = 0
    samples: list[dict[str, Any]] = []
    for contact in contacts:
        examined += 1
        view = _contact_view(contact)
        if not needs_enrichment(view):
            continue
        candidates += 1
        if dry_run:
            facts: list[dict[str, Any]] = []
            plan = decide_enrichment(view, facts, mode=mode)
            if plan.empty:
                continue
            if len(samples) < 10:
                samples.append(
                    {
                        "contact_id": str(contact.id),
                        "current_first_name": contact.first_name,
                        "would_set": {**plan.auto_core, **plan.auto_custom},
                        "would_propose": {**plan.propose_core, **plan.propose_custom},
                    }
                )
            if plan.has_auto:
                applied += 1
            if plan.has_propose:
                proposed += 1
            continue
        outcome = await enrich_contact_from_conversation(
            db, org_id, contact_id=contact.id, source="backfill"
        )
        if getattr(outcome, "status", None) != COMPLETED:
            continue
        res = getattr(outcome, "result", None) or {}
        if res.get("applied", {}).get("core") or res.get("applied", {}).get("custom"):
            applied += 1
            if len(samples) < 10:
                samples.append({"contact_id": str(contact.id), "applied": res["applied"]})
        if res.get("proposed"):
            proposed += 1
    return {
        "org_id": str(org_id),
        "status": "ok",
        "dry_run": dry_run,
        "examined": examined,
        "candidates": candidates,
        "applied": applied,
        "proposed": proposed,
        "samples": samples,
    }
