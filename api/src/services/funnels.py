from __future__ import annotations
import logging
import re
import uuid
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.beachhead import (
    Funnel,
    FunnelEvent,
    FunnelLogicRule,
    FunnelSession,
    FunnelStep,
)
from src.core.models.crm import Contact
from src.core.models.organization import Organization
from src.services import funnel_blocks
from src.services import funnel_engine as engine
from src.services.acquisition_channel import derive_channel
from src.services.automations import emit_event
from src.services.branding import resolve_unique_org_by_custom_domain
from src.services.timeline import record

logger = logging.getLogger(__name__)
DEFAULT_SCORE_THRESHOLD = 1
HOST_SLUG_RE = re.compile("^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$")
HOST_SLUG_SETTINGS_KEY = "funnel_host_slug"


def normalize_funnel_host(host: str | None) -> str:
    return (host or "").split(":")[0].strip().lower()


def parse_funnel_host_bases(raw: str | None) -> tuple[str, ...]:
    seen: list[str] = []
    for token in (raw or "").split(","):
        token = token.strip().lower().lstrip(".")
        if not token:
            continue
        if "://" in token or "/" in token or ":" in token:
            continue
        if token not in seen:
            seen.append(token)
    return tuple(sorted(seen, key=lambda base: (-len(base), base)))


def platform_identity(norm: str, bases: tuple[str, ...] | list[str]) -> tuple[str, str] | None:
    if not norm:
        return None
    ordered = tuple(sorted((b for b in bases if b), key=lambda b: (-len(b), b)))
    labels = norm.split(".")
    for base in ordered:
        base_labels = base.split(".")
        if len(labels) != len(base_labels) + 1:
            continue
        if ".".join(labels[1:]) != base:
            continue
        label = labels[0]
        if HOST_SLUG_RE.match(label) and norm == f"{label}.{base}":
            return (label, base)
    return None


def _v2_config(kind: str, config: dict | None) -> dict:
    return funnel_blocks.upgrade_step_config(kind, config or {})


def step_to_dict(s: FunnelStep) -> dict:
    return {
        "id": str(s.id),
        "order_index": s.order_index,
        "kind": s.kind,
        "config": _v2_config(s.kind, s.config or {}),
        "score_weights": s.score_weights or {},
    }


def rule_to_dict(r: FunnelLogicRule) -> dict:
    return {
        "id": str(r.id),
        "from_step_id": str(r.from_step_id) if r.from_step_id else None,
        "condition": r.condition or {},
        "action": r.action,
        "target_step_id": str(r.target_step_id) if r.target_step_id else None,
        "score_delta": r.score_delta,
        "meta": r.meta or {},
    }


def public_step(step: dict | FunnelStep | None) -> dict | None:
    if step is None:
        return None
    s = step if isinstance(step, dict) else step_to_dict(step)
    cfg = s.get("config") or {}
    if cfg.get("v") != 2:
        cfg = _v2_config(s.get("kind"), cfg)
    return {"id": s["id"], "order_index": s["order_index"], "kind": s["kind"], "config": cfg}


def serialize_funnel(
    f: Funnel, steps: list[FunnelStep] | None = None, rules: list[FunnelLogicRule] | None = None
) -> dict:
    out: dict = {
        "id": str(f.id),
        "slug": f.slug,
        "name": f.name,
        "status": f.status,
        "template_kind": f.template_kind,
        "theme": f.theme or {},
        "meta": f.meta or {},
        "score_threshold": (f.meta or {}).get("score_threshold", DEFAULT_SCORE_THRESHOLD),
        "created_at": f.created_at.isoformat() if f.created_at else None,
    }
    if steps is not None:
        out["steps"] = [step_to_dict(s) for s in steps]
    if rules is not None:
        out["rules"] = [rule_to_dict(r) for r in rules]
    return out


async def load_funnel(
    db: AsyncSession, funnel_id: uuid.UUID, org_id: uuid.UUID | None = None
) -> Funnel | None:
    stmt = select(Funnel).where(Funnel.id == funnel_id)
    if org_id is not None:
        stmt = stmt.where(Funnel.org_id == org_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def load_steps(db: AsyncSession, funnel_id: uuid.UUID) -> list[FunnelStep]:
    return list(
        (
            await db.execute(
                select(FunnelStep)
                .where(FunnelStep.funnel_id == funnel_id)
                .order_by(FunnelStep.order_index)
            )
        )
        .scalars()
        .all()
    )


async def load_rules(db: AsyncSession, funnel_id: uuid.UUID) -> list[FunnelLogicRule]:
    return list(
        (await db.execute(select(FunnelLogicRule).where(FunnelLogicRule.funnel_id == funnel_id)))
        .scalars()
        .all()
    )


async def load_session(db: AsyncSession, session_id: uuid.UUID) -> FunnelSession | None:
    return (
        await db.execute(select(FunnelSession).where(FunnelSession.id == session_id))
    ).scalar_one_or_none()


def _find_step_obj(steps: list[FunnelStep], step_id: str | None) -> FunnelStep | None:
    if not step_id:
        return None
    for s in steps:
        if str(s.id) == str(step_id):
            return s
    return None


async def record_event(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    funnel_id: uuid.UUID,
    kind: str,
    session_id: uuid.UUID | None = None,
    step_id: uuid.UUID | None = None,
    device: str | None = None,
    meta: dict | None = None,
) -> FunnelEvent:
    ev = FunnelEvent(
        org_id=org_id,
        funnel_id=funnel_id,
        session_id=session_id,
        step_id=step_id,
        kind=kind,
        device=device or None,
        meta=meta or None,
    )
    db.add(ev)
    return ev


async def start_session(
    db: AsyncSession,
    funnel: Funnel,
    steps: list[FunnelStep],
    *,
    visitor_id: str | None,
    utm: dict | None,
    device: str | None = None,
    referrer: str | None = None,
    params: dict | None = None,
    preview: bool = False,
) -> tuple[FunnelSession, FunnelStep | None]:
    merged_utm = dict(utm or {})
    if isinstance(params, dict):
        for k, v in params.items():
            if v is not None and v != "":
                merged_utm[str(k)] = v
    sess = FunnelSession(
        org_id=funnel.org_id,
        funnel_id=funnel.id,
        visitor_id=visitor_id or None,
        answers={},
        score=0,
        qualified=False,
        utm=merged_utm or None,
        meta={
            "disqualified": False,
            "tags": [],
            "device": device or None,
            "referrer": referrer or None,
            **({"preview": True} if preview else {}),
        },
    )
    db.add(sess)
    await db.flush()
    first = steps[0] if steps else None
    return (sess, first)


def _session_device(session: FunnelSession) -> str | None:
    return (session.meta or {}).get("device")


async def record_answer(
    db: AsyncSession,
    session: FunnelSession,
    steps: list[FunnelStep],
    rules: list[FunnelLogicRule],
    *,
    step_id: str,
    value,
) -> dict:
    step_dicts = [step_to_dict(s) for s in steps]
    rule_dicts = [rule_to_dict(r) for r in rules]
    answers = dict(session.answers or {})
    answers[str(step_id)] = value
    session.answers = answers
    nav = engine.evaluate(step_dicts, rule_dicts, step_id, value, answers=answers)
    score, disqualified, tags = engine.recompute(step_dicts, rule_dicts, answers)
    session.score = score
    meta = dict(session.meta or {})
    meta["disqualified"] = disqualified
    meta["tags"] = tags
    session.meta = meta
    await record_event(
        db,
        org_id=session.org_id,
        funnel_id=session.funnel_id,
        kind="answer",
        session_id=session.id,
        step_id=uuid.UUID(str(step_id)),
        device=_session_device(session),
        meta={"value": value},
    )
    await db.flush()
    next_obj = _find_step_obj(steps, nav.next_step_id)
    return {
        "next": public_step(next_obj),
        "terminal": nav.next_step_id is None,
        "disqualified": disqualified,
        "score": score,
    }


def _answer_options(cfg: dict) -> list[dict]:
    for b in cfg.get("blocks") or []:
        if b.get("type") in ("choice", "multi_choice", "dropdown"):
            return (b.get("props") or {}).get("options") or []
    return cfg.get("options") or []


def _readable_answers(steps: list[FunnelStep], answers: dict) -> dict:
    by_id = {str(s.id): s for s in steps}
    out: dict[str, str] = {}
    for step_id, value in (answers or {}).items():
        s = by_id.get(str(step_id))
        if s is None:
            continue
        cfg = _v2_config(s.kind, s.config or {})
        key = cfg.get("key") or f"q{s.order_index}"
        opts = _answer_options(cfg)

        def label_for(v, _opts=opts):
            for opt in _opts:
                if str(opt.get("value")) == str(v):
                    return opt.get("label") or v
            return v

        if isinstance(value, (list, tuple)):
            out[str(key)] = ", ".join((str(label_for(v)) for v in value))
        else:
            out[str(key)] = str(label_for(value))
    return out


def _score_tier_qualified(
    funnel: Funnel, score: int, disqualified: bool
) -> tuple[int, str | None, bool]:
    threshold = int((funnel.meta or {}).get("score_threshold", DEFAULT_SCORE_THRESHOLD))
    tiers = ((funnel.meta or {}).get("scoring") or {}).get("tiers")
    tier = engine.compute_tier(score, tiers)
    qualified = engine.compute_qualified(score, threshold, disqualified)
    return (threshold, tier, qualified)


async def capture_session(
    db: AsyncSession,
    session: FunnelSession,
    funnel: Funnel,
    steps: list[FunnelStep],
    rules: list[FunnelLogicRule],
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    company: str | None = None,
    test: bool = False,
) -> dict:
    org_id = funnel.org_id
    first_capture = session.captured_contact_id is None
    test = bool(test) or bool((session.meta or {}).get("preview"))
    step_dicts = [step_to_dict(s) for s in steps]
    rule_dicts = [rule_to_dict(r) for r in rules]
    score, disqualified, rule_tags = engine.recompute(step_dicts, rule_dicts, session.answers or {})
    threshold, tier, qualified = _score_tier_qualified(funnel, score, disqualified)
    custom_stamp = {
        **_readable_answers(steps, session.answers or {}),
        "funnel_score": str(score),
        "funnel_tier": tier or "",
        "funnel_qualified": "yes" if qualified else "no",
    }
    base_tags = {"funnel-lead", "qualified" if qualified else "disqualified", *rule_tags}
    if tier:
        base_tags.add(f"tier-{tier}")
    if test:
        base_tags.add("test-lead")
    merged_utm = dict(session.utm or {})
    contact: Contact | None = None
    if session.captured_contact_id is not None:
        contact = await db.get(Contact, session.captured_contact_id)
    if contact is None and phone:
        contact = (
            await db.execute(
                select(Contact).where(Contact.org_id == org_id, Contact.phone == phone)
            )
        ).scalar_one_or_none()
    if contact is None and email:
        contact = (
            await db.execute(
                select(Contact).where(Contact.org_id == org_id, Contact.email == email)
            )
        ).scalar_one_or_none()
    created = False
    if contact is None:
        contact = Contact(
            org_id=org_id,
            first_name=first_name or None,
            last_name=last_name or None,
            phone=phone or None,
            email=email or None,
            company=company or None,
            source="funnel",
            attribution=merged_utm or None,
            acquisition_channel=derive_channel(
                source="funnel", attribution=merged_utm, custom=None
            ),
            custom=custom_stamp,
            tags=sorted(base_tags),
            created_by="system",
            updated_by="system",
        )
        db.add(contact)
        await db.flush()
        created = True
    else:
        if first_name and (not contact.first_name):
            contact.first_name = first_name
        if last_name and (not contact.last_name):
            contact.last_name = last_name
        if email and (not contact.email):
            contact.email = email
        if phone and (not contact.phone):
            contact.phone = phone
        if company and (not contact.company):
            contact.company = company
        merged_custom = dict(contact.custom or {})
        merged_custom.update(custom_stamp)
        contact.custom = merged_custom
        contact.tags = sorted({*(contact.tags or []), *base_tags})
        contact.updated_by = "system"
        await db.flush()
    session.captured_contact_id = contact.id
    session.score = score
    meta = dict(session.meta or {})
    meta.update(
        {
            "disqualified": disqualified,
            "tags": rule_tags,
            "threshold": threshold,
            "tier": tier,
            "test": bool(test),
            "captured": True,
        }
    )
    session.meta = meta
    await db.flush()
    await record_event(
        db,
        org_id=org_id,
        funnel_id=funnel.id,
        kind="capture",
        session_id=session.id,
        device=_session_device(session),
        meta={"contact_id": str(contact.id), "score": score, "tier": tier},
    )
    if first_capture:
        await record(
            db,
            org_id=org_id,
            contact_id=contact.id,
            kind="lead_created",
            body=f"Funnel lead - score {score}, tier {tier or 'n/a'}, {('qualified' if qualified else 'disqualified' if disqualified else 'unqualified')}",
            actor="system",
            meta={
                "source": "funnel",
                "funnel_id": str(funnel.id),
                "funnel_name": funnel.name,
                "funnel_session_id": str(session.id),
                "score": score,
                "tier": tier,
                "qualified": qualified,
                "disqualified": disqualified,
            },
        )
        if not test:
            await emit_event(
                db,
                org_id=org_id,
                event="lead_created",
                data={
                    "contact_id": str(contact.id),
                    "first_name": contact.first_name,
                    "last_name": contact.last_name,
                    "phone": contact.phone,
                    "email": contact.email,
                    "source": "funnel",
                    "funnel_id": str(funnel.id),
                    "funnel_name": funnel.name,
                    "funnel_session_id": str(session.id),
                    "funnel_score": score,
                    "funnel_tier": tier,
                    "funnel_qualified": qualified,
                },
            )
    return {
        "ok": True,
        "contact_id": str(contact.id),
        "created": created,
        "captured": True,
        "qualified": qualified,
        "disqualified": disqualified,
        "score": score,
        "tier": tier,
    }


async def complete_session(
    db: AsyncSession,
    session: FunnelSession,
    funnel: Funnel,
    steps: list[FunnelStep],
    rules: list[FunnelLogicRule],
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    company: str | None = None,
    utm: dict | None = None,
    test: bool = False,
) -> dict:
    org_id = funnel.org_id
    test = bool(test) or bool((session.meta or {}).get("preview"))
    has_contact_fields = any((v for v in (first_name, last_name, email, phone)))
    if session.captured_contact_id is None and has_contact_fields:
        await capture_session(
            db,
            session,
            funnel,
            steps,
            rules,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            company=company,
            test=test,
        )
    step_dicts = [step_to_dict(s) for s in steps]
    rule_dicts = [rule_to_dict(r) for r in rules]
    score, disqualified, rule_tags = engine.recompute(step_dicts, rule_dicts, session.answers or {})
    threshold, tier, qualified = _score_tier_qualified(funnel, score, disqualified)
    if utm:
        merged_utm = dict(session.utm or {})
        for k, v in utm.items():
            if v is not None and v != "":
                merged_utm[str(k)] = v
        session.utm = merged_utm or None
    contact: Contact | None = None
    if session.captured_contact_id is not None:
        contact = await db.get(Contact, session.captured_contact_id)
    if contact is not None:
        merged_custom = dict(contact.custom or {})
        merged_custom.update(
            {
                "funnel_score": str(score),
                "funnel_tier": tier or "",
                "funnel_qualified": "yes" if qualified else "no",
            }
        )
        contact.custom = merged_custom
        enrich_tags = {"funnel-lead", *rule_tags}
        if tier:
            enrich_tags.add(f"tier-{tier}")
        contact.tags = sorted({*(contact.tags or []), *enrich_tags})
        contact.updated_by = "system"
    session.score = score
    session.qualified = qualified
    session.completed_at = datetime.now(timezone.utc)
    meta = dict(session.meta or {})
    meta.update(
        {
            "disqualified": disqualified,
            "tags": rule_tags,
            "threshold": threshold,
            "tier": tier,
            "test": bool(test),
            "completed": True,
        }
    )
    session.meta = meta
    await db.flush()
    await record_event(
        db,
        org_id=org_id,
        funnel_id=funnel.id,
        kind="complete",
        session_id=session.id,
        device=_session_device(session),
        meta={"score": score, "tier": tier, "qualified": qualified},
    )
    return {
        "ok": True,
        "contact_id": str(session.captured_contact_id) if session.captured_contact_id else None,
        "qualified": qualified,
        "disqualified": disqualified,
        "score": score,
        "tier": tier,
        "completed": True,
    }


async def get_host_slug(db: AsyncSession, org_id: uuid.UUID) -> str | None:
    org = await db.get(Organization, org_id)
    if org is None:
        return None
    return (org.settings or {}).get(HOST_SLUG_SETTINGS_KEY)


async def set_host_slug(db: AsyncSession, org_id: uuid.UUID, slug: str) -> tuple[bool, str]:
    slug = (slug or "").strip().lower()
    if not HOST_SLUG_RE.match(slug):
        return (False, "invalid")
    clash = (
        await db.execute(
            select(Organization.id).where(
                Organization.id != org_id,
                Organization.settings[HOST_SLUG_SETTINGS_KEY].astext == slug,
            )
        )
    ).scalar_one_or_none()
    if clash is not None:
        return (False, "collision")
    org = await db.get(Organization, org_id)
    if org is None:
        return (False, "invalid")
    settings = dict(org.settings or {})
    settings[HOST_SLUG_SETTINGS_KEY] = slug
    org.settings = settings
    await db.flush()
    return (True, slug)


async def _published_by_slug(db: AsyncSession, org_id: uuid.UUID, slug: str) -> Funnel | None:
    return (
        await db.execute(
            select(Funnel).where(
                Funnel.org_id == org_id, Funnel.slug == slug, Funnel.status == "published"
            )
        )
    ).scalar_one_or_none()


async def resolve_by_host(db: AsyncSession, host: str, slug: str) -> Funnel | None:
    norm = normalize_funnel_host(host)
    if not norm or not slug:
        return None
    raw = getattr(settings, "funnel_host_bases", "") or ""
    bases = parse_funnel_host_bases(raw)
    if not bases and "." in norm:
        logger.warning("FUNNEL_HOST_BASES is empty; refusing platform resolve for host %s", norm)
    ident = platform_identity(norm, bases)
    if ident is not None:
        label, _base = ident
        org = (
            await db.execute(
                select(Organization).where(
                    Organization.settings[HOST_SLUG_SETTINGS_KEY].astext == label
                )
            )
        ).scalar_one_or_none()
        if org is None:
            return None
        return await _published_by_slug(db, org.id, slug)
    org = await resolve_unique_org_by_custom_domain(db, norm)
    if org is None:
        return None
    return await _published_by_slug(db, org.id, slug)


def _template_threshold(tiers: list[dict] | None) -> int:
    mins = sorted({int(t.get("min") or 0) for t in tiers or [] if int(t.get("min") or 0) > 0})
    return mins[0] if mins else DEFAULT_SCORE_THRESHOLD


async def _unique_slug(db: AsyncSession, org_id: uuid.UUID, base: str) -> str:
    base = (base or "funnel").strip().lower() or "funnel"
    slug = base
    n = 1
    while (
        await db.execute(select(Funnel.id).where(Funnel.org_id == org_id, Funnel.slug == slug))
    ).scalar_one_or_none():
        n += 1
        slug = f"{base}-{n}"
    return slug


async def instantiate_template(
    db: AsyncSession,
    org_id: uuid.UUID,
    spec: dict,
    *,
    name: str | None = None,
    slug: str | None = None,
) -> Funnel:
    tiers = spec.get("tiers")
    real_slug = await _unique_slug(db, org_id, slug or spec["key"])
    f = Funnel(
        org_id=org_id,
        slug=real_slug,
        name=name or spec["name"],
        template_kind=spec["key"],
        theme=spec.get("theme") or None,
        status="draft",
        meta={"scoring": {"tiers": tiers}, "score_threshold": _template_threshold(tiers)},
    )
    db.add(f)
    await db.flush()
    key_to_id: dict[str, uuid.UUID] = {}
    for i, page in enumerate(spec.get("steps") or []):
        cfg = dict(page)
        step = FunnelStep(
            org_id=org_id,
            funnel_id=f.id,
            order_index=i,
            kind=funnel_blocks.derive_kind(cfg),
            config=cfg,
        )
        db.add(step)
        await db.flush()
        if page.get("key"):
            key_to_id[page["key"]] = step.id
    for r in spec.get("rules") or []:
        db.add(
            FunnelLogicRule(
                org_id=org_id,
                funnel_id=f.id,
                from_step_id=key_to_id.get(r.get("from")),
                condition=r.get("condition") or {},
                action=r["action"],
                target_step_id=key_to_id.get(r["target"]) if r.get("target") else None,
                score_delta=int(r.get("score_delta") or 0),
                meta=r.get("meta") or None,
            )
        )
    await db.flush()
    return f


async def public_funnel_payload(db: AsyncSession, funnel: Funnel, steps: list[FunnelStep]) -> dict:
    host_slug = await get_host_slug(db, funnel.org_id)
    return {
        "id": str(funnel.id),
        "slug": funnel.slug,
        "name": funnel.name,
        "status": funnel.status,
        "theme": funnel.theme or {},
        "seo": (funnel.meta or {}).get("seo") or {},
        "steps": [public_step(s) for s in steps],
        "step_count": len(steps),
        "first_step_id": str(steps[0].id) if steps else None,
        "host_slug": host_slug,
    }
