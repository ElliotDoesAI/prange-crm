from __future__ import annotations
import inspect
import ipaddress
import logging
import uuid
import urllib.parse
from contextvars import ContextVar, Token
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm.attributes import flag_modified
from src.services import webhook_delivery
from src.services.url_guard import safe_request
from src.core.models.automation import ScheduledAction
from src.core.models.crm import Contact, Conversation, Opportunity, Pipeline, Tag, Tenant
from src.integrations.telephony import send_sms
from src.services.email_accounts import fresh_access_token
from src.services.forecast import terminal_status_for_stage
from src.services.suppression import messaging_allowed
from src.services.timeline import record

logger = logging.getLogger(__name__)
ACTOR = "agent:automation"
ACTION_TYPES = (
    "send_sms",
    "send_email",
    "add_tag",
    "webhook",
    "http_request",
    "move_stage",
    "update_contact_field",
    "notify",
    "schedule",
    "cancel_scheduled",
)
TIMING_KEYS = ("delay_minutes", "at", "before_start_minutes")


def present_timing_keys(node: object) -> list[str]:
    if not isinstance(node, dict):
        return []
    return [k for k in TIMING_KEYS if node.get(k) is not None]


def gate_lookup(key: str, contact: Contact | None, data: dict | None) -> object:
    actual = (data or {}).get(key)
    if actual is None and contact is not None:
        actual = getattr(contact, key, None)
    return actual


async def fetch_event_contact(
    db: AsyncSession, tenant: Tenant, data: dict | None
) -> Contact | None:
    contact_id = (data or {}).get("contact_id")
    if not contact_id:
        return None
    return (
        await db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.org_id == tenant.org_id)
        )
    ).scalar_one_or_none()


RECEIPT_LEASE_SECONDS = 120
PRE_RECEIPT_OPEN_HOOK = None


@dataclass(frozen=True)
class ReceiptContext:
    scheduled_action_id: uuid.UUID
    org_id: uuid.UUID
    attempt: int
    bind: async_sessionmaker


_RECEIPT_CTX: ContextVar[ReceiptContext | None] = ContextVar("automation_receipt_ctx", default=None)


def bind_receipt_context(
    *, scheduled_action_id: uuid.UUID, org_id: uuid.UUID, attempt: int, bind: async_sessionmaker
) -> Token:
    return _RECEIPT_CTX.set(
        ReceiptContext(
            scheduled_action_id=scheduled_action_id, org_id=org_id, attempt=attempt, bind=bind
        )
    )


def reset_receipt_context(token: Token | None) -> None:
    if token is None:
        _RECEIPT_CTX.set(None)
        return
    _RECEIPT_CTX.reset(token)


async def _maybe_await(hook) -> None:
    if hook is None:
        return
    result = hook()
    if inspect.isawaitable(result):
        await result


_RECEIPTS_READY: dict[int, bool] = {}


async def receipts_ready(db: AsyncSession) -> bool:
    bind = db.get_bind()
    key = id(bind)
    cached = _RECEIPTS_READY.get(key)
    if cached is not None:
        return cached
    present = (
        await db.execute(text("SELECT to_regclass('crm.scheduled_action_receipts')"))
    ).scalar()
    ready = present is not None
    _RECEIPTS_READY[key] = ready
    return ready


def _lease_seconds() -> int:
    try:
        from src.tasks.automations import LEASE_SECONDS as _ls

        return int(_ls)
    except Exception:
        return RECEIPT_LEASE_SECONDS


async def _receipt_open(channel: str, target_key: str | None) -> uuid.UUID | None:
    ctx = _RECEIPT_CTX.get()
    if ctx is None:
        return None
    await _maybe_await(PRE_RECEIPT_OPEN_HOOK)
    rid = uuid.uuid4()
    async with ctx.bind() as session:
        await session.execute(
            text(
                "\n                INSERT INTO crm.scheduled_action_receipts\n                    (id, org_id, scheduled_action_id, attempt, channel, target_key)\n                VALUES\n                    (:id, :org, :sid, :attempt, :channel, :target)\n                "
            ),
            {
                "id": rid,
                "org": ctx.org_id,
                "sid": ctx.scheduled_action_id,
                "attempt": ctx.attempt,
                "channel": channel,
                "target": target_key,
            },
        )
        await session.execute(
            text(
                "\n                UPDATE crm.scheduled_actions\n                SET leased_until = now() + (:secs * interval '1 second')\n                WHERE id = :sid AND org_id = :org\n                "
            ),
            {"secs": _lease_seconds(), "sid": ctx.scheduled_action_id, "org": ctx.org_id},
        )
        await session.commit()
    return rid


async def _receipt_stamp(receipt_id: uuid.UUID | None, status: str | None, ref: str | None) -> None:
    if receipt_id is None:
        return
    ctx = _RECEIPT_CTX.get()
    if ctx is None:
        return
    async with ctx.bind() as session:
        await session.execute(
            text(
                "\n                UPDATE crm.scheduled_action_receipts\n                SET stamped_at = now(),\n                    provider_status = :status,\n                    provider_ref = :ref\n                WHERE id = :id AND org_id = :org\n                "
            ),
            {
                "status": None if status is None else str(status)[:80],
                "ref": None if ref is None else str(ref)[:200],
                "id": receipt_id,
                "org": ctx.org_id,
            },
        )
        await session.commit()


async def apply_receipt_recovery(
    db: AsyncSession, *, org_id: uuid.UUID, scheduled_action_id: uuid.UUID, current_attempt: int
) -> str:
    if not await receipts_ready(db):
        return "none"
    rows = (
        await db.execute(
            text(
                "\n                SELECT attempt, stamped_at\n                FROM crm.scheduled_action_receipts\n                WHERE org_id = :org AND scheduled_action_id = :sid\n                "
            ),
            {"org": org_id, "sid": scheduled_action_id},
        )
    ).fetchall()
    if not rows:
        return "none"
    for attempt, stamped_at in rows:
        if attempt < current_attempt and stamped_at is None:
            return "ambiguous"
    return "prior"


async def has_unstamped_current(
    db: AsyncSession, *, org_id: uuid.UUID, scheduled_action_id: uuid.UUID, attempt: int
) -> bool:
    if not await receipts_ready(db):
        return False
    row = (
        await db.execute(
            text(
                "\n                SELECT 1\n                FROM crm.scheduled_action_receipts\n                WHERE org_id = :org\n                  AND scheduled_action_id = :sid\n                  AND attempt = :attempt\n                  AND stamped_at IS NULL\n                LIMIT 1\n                "
            ),
            {"org": org_id, "sid": scheduled_action_id, "attempt": attempt},
        )
    ).first()
    return row is not None


_CONTACT_CORE_FIELDS = ("first_name", "last_name", "email", "phone", "company", "source")
SCHEDULABLE_ACTION_TYPES = tuple((t for t in ACTION_TYPES if t != "schedule"))
_RENDER_CONTROL_KEYS = ("tz", "timezone")


def render_template(
    template: str,
    contact: Contact | None,
    extra: dict | None = None,
    custom_values: dict | None = None,
    raw: bool = False,
) -> str:
    out = template
    extra = extra or {}
    if custom_values or extra:
        from src.services.custom_values import apply_custom_values

        effective_cv = dict(custom_values or {})
        for key, value in extra.items():
            if str(key) in _RENDER_CONTROL_KEYS:
                continue
            if isinstance(value, (str, int, float)) and (not isinstance(value, bool)):
                sval = str(value).strip()
                if sval:
                    effective_cv[str(key)] = sval
        if effective_cv:
            out = apply_custom_values(out, effective_cv)
    tz = None
    if not raw:
        for ck in _RENDER_CONTROL_KEYS:
            val = extra.get(ck)
            if isinstance(val, str) and val.strip():
                tz = val.strip()
                break
    pairs: list[tuple[str, str]] = []
    if contact is not None:
        pairs += [
            ("first_name", contact.first_name or ""),
            ("last_name", contact.last_name or ""),
            ("phone", contact.phone or ""),
            ("email", contact.email or ""),
            ("company", contact.company or ""),
        ]
    for key, value in extra.items():
        if str(key) in _RENDER_CONTROL_KEYS:
            continue
        if isinstance(value, (str, int, float)) and (not isinstance(value, bool)):
            if not raw:
                from src.services.friendly_date import format_friendly, is_iso_datetime

                if is_iso_datetime(value):
                    pairs.append((f"{key}_iso", str(value)))
                    pairs.append((str(key), format_friendly(value, tz)))
                    continue
            pairs.append((str(key), str(value)))
    for key, value in pairs:
        out = out.replace("{{" + key + "}}", value)
    return out


async def act_add_tag(db: AsyncSession, *, tenant: Tenant, contact: Contact, tag: str) -> bool:
    name = (tag or "").strip()
    if not name:
        return False
    tags = list(contact.tags or [])
    if name in tags:
        return False
    tags.append(name)
    contact.tags = tags
    flag_modified(contact, "tags")
    existing = (
        await db.execute(select(Tag).where(Tag.org_id == tenant.org_id, Tag.name == name))
    ).scalar_one_or_none()
    if existing is None:
        db.add(Tag(org_id=tenant.org_id, name=name))
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id,
        kind="tag_added",
        body=f"Tag '{name}' added by automation",
        actor=ACTOR,
        meta={"tag": name},
    )
    await db.flush()
    return True


_INTERNAL_HOSTNAMES = {
    "localhost",
    "api",
    "web",
    "worker",
    "redis",
    "db",
    "postgres",
    "bridge",
    "telephony",
    "supabase-db",
    "supabase-kong",
    "metadata.google.internal",
}


def _url_refusal(url: str) -> str | None:
    try:
        parsed = urllib.parse.urlsplit(url)
    except ValueError:
        return "unparseable url"
    if parsed.scheme not in ("http", "https"):
        return f"scheme '{parsed.scheme}' not allowed"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return "no host"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if host in _INTERNAL_HOSTNAMES or "." not in host:
            return f"internal hostname '{host}' refused"
        return None
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_unspecified:
        return f"private/loopback ip '{host}' refused"
    return None


def _contact_context(contact: Contact | None) -> dict:
    if contact is None:
        return {}
    return {
        "id": str(contact.id),
        "first_name": contact.first_name,
        "last_name": contact.last_name,
        "phone": contact.phone,
        "email": contact.email,
        "company": contact.company,
        "tags": contact.tags or [],
        "source": contact.source,
    }


async def act_webhook(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    url: str,
    payload_template: str | None = None,
    event: str = "",
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    refusal = _url_refusal(url)
    payload: dict = {
        "event": event,
        "location_id": tenant.location_id,
        "contact": _contact_context(contact),
        "data": data or {},
    }
    if payload_template:
        payload["message"] = render_template(payload_template, contact, data, custom_values)
    status = "failed"
    status_code: int | None = None
    error: str | None = None
    if refusal:
        error = refusal
        logger.warning("automations.webhook.refused url=%s %s", url[:120], refusal)
    else:
        rid = await _receipt_open("webhook", url)
        try:
            key = await webhook_delivery.signing_key(db, tenant.org_id)
            resp = await webhook_delivery.deliver(url, payload, key)
            status_code = resp.status_code
            status = "sent" if resp.status_code < 400 else "failed"
            await _receipt_stamp(rid, status, str(status_code))
            if resp.status_code >= 400:
                logger.warning("automations.webhook.http_%s url=%s", resp.status_code, url[:120])
        except Exception as exc:
            error = type(exc).__name__
            logger.warning("automations.webhook.error url=%s %s", url[:120], error)
            await _receipt_stamp(rid, "failed", None)
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id if contact else None,
        kind="automation",
        body=f"Webhook → {url}"[:280],
        actor=ACTOR,
        meta={
            "action": "webhook",
            "url": url,
            "status": status,
            "status_code": status_code,
            "error": error,
            "event": event,
        },
    )
    return status


async def act_http_request(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    method: str,
    url: str,
    headers: dict | None = None,
    body_template: str | None = None,
    event: str = "",
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    method = (method or "GET").upper()
    refusal = _url_refusal(url)
    status = "failed"
    status_code: int | None = None
    error: str | None = None
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        error = f"method '{method}' not allowed"
    elif refusal:
        error = refusal
        logger.warning("automations.http.refused url=%s %s", url[:120], refusal)
    else:
        req_headers = {"Content-Type": "application/json"}
        for k, v in (headers or {}).items():
            if isinstance(k, str) and isinstance(v, str):
                req_headers[k] = v
        body = (
            render_template(body_template, contact, data, custom_values) if body_template else None
        )
        rid = await _receipt_open("http_request", url)
        try:
            resp = await safe_request(method, url, headers=req_headers,
                                      content=body.encode() if body is not None else None)
            status_code = resp.status_code
            status = "sent" if resp.status_code < 400 else "failed"
            await _receipt_stamp(rid, status, str(status_code))
        except Exception as exc:
            error = type(exc).__name__
            logger.warning("automations.http.error url=%s %s", url[:120], error)
            await _receipt_stamp(rid, "failed", None)
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id if contact else None,
        kind="automation",
        body=f"{method} {url}"[:280],
        actor=ACTOR,
        meta={
            "action": "http_request",
            "method": method,
            "url": url,
            "status": status,
            "status_code": status_code,
            "error": error,
            "event": event,
        },
    )
    return status


async def act_move_stage(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact,
    stage_name: str,
    pipeline_name: str | None = None,
) -> str:
    name = (stage_name or "").strip()
    if not name:
        return "skipped"
    pipeline: Pipeline | None = None
    if pipeline_name:
        pipelines = (
            (await db.execute(select(Pipeline).where(Pipeline.org_id == tenant.org_id)))
            .scalars()
            .all()
        )
        pipeline = next(
            (p for p in pipelines if p.name.lower() == pipeline_name.strip().lower()), None
        )
    if pipeline is None:
        pipeline = (
            await db.execute(
                select(Pipeline).where(
                    Pipeline.org_id == tenant.org_id, Pipeline.is_default.is_(True)
                )
            )
        ).scalar_one_or_none() or (
            await db.execute(select(Pipeline).where(Pipeline.org_id == tenant.org_id))
        ).scalars().first()
    if pipeline is None:
        logger.warning("automations.move_stage.no_pipeline org=%s", tenant.org_id)
        return "skipped"
    stage = next((s for s in pipeline.stages if s.name.lower() == name.lower()), None)
    if stage is None:
        logger.warning(
            "automations.move_stage.no_stage org=%s pipeline=%s stage=%s",
            tenant.org_id,
            pipeline.name,
            name,
        )
        return "skipped"
    opp = (
        (
            await db.execute(
                select(Opportunity).where(
                    Opportunity.org_id == tenant.org_id,
                    Opportunity.contact_id == contact.id,
                    Opportunity.status == "open",
                )
            )
        )
        .scalars()
        .first()
    )
    if opp is None:
        opp = Opportunity(
            org_id=tenant.org_id,
            contact_id=contact.id,
            pipeline_id=pipeline.id,
            stage_id=stage.id,
            title=contact.full_name,
        )
        db.add(opp)
        await db.flush()
        await record(
            db,
            org_id=tenant.org_id,
            contact_id=contact.id,
            kind="opportunity_created",
            body=f"Opportunity created in {stage.name}",
            actor=ACTOR,
            meta={"opportunity_id": str(opp.id), "stage": stage.name},
        )
        return "created"
    if opp.stage_id == stage.id:
        return "noop"
    old = next((s for s in pipeline.stages if s.id == opp.stage_id), None)
    opp.stage_id = stage.id
    opp.pipeline_id = pipeline.id
    _coupled = terminal_status_for_stage(stage.name)
    if _coupled is not None:
        opp.status = _coupled
    await db.flush()
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id,
        kind="stage_changed",
        body=f"Moved to {stage.name}",
        actor=ACTOR,
        meta={
            "opportunity_id": str(opp.id),
            "old_stage": old.name if old else None,
            "new_stage": stage.name,
        },
    )
    return "moved"


async def act_update_contact_field(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact,
    field_name: str,
    value_template: str,
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    field_name = (field_name or "").strip()
    if not field_name:
        return "skipped"
    value = render_template(value_template or "", contact, data, custom_values).strip()
    if field_name.startswith("custom."):
        key = field_name[len("custom.") :].strip()
        if not key:
            return "skipped"
        custom = dict(contact.custom or {})
        if str(custom.get(key, "")) == value:
            return "noop"
        custom[key] = value
        contact.custom = custom
        flag_modified(contact, "custom")
    elif field_name in _CONTACT_CORE_FIELDS:
        if str(getattr(contact, field_name, "") or "") == value:
            return "noop"
        setattr(contact, field_name, value or None)
    else:
        logger.warning("automations.update_field.bad_field %s", field_name)
        return "skipped"
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id,
        kind="contact_updated",
        body=f"Set {field_name} via automation",
        actor=ACTOR,
        meta={"action": "update_contact_field", "field": field_name},
    )
    await db.flush()
    return "updated"


def _resolve_run_at(action: dict, contact: Contact | None, data: dict | None) -> datetime:
    at = action.get("at")
    if at:
        rendered = render_template(str(at), contact, data, raw=True).strip()
        return datetime.fromisoformat(rendered.replace("Z", "+00:00"))
    before = action.get("before_start_minutes")
    if before is not None:
        start = (data or {}).get("start")
        if not start:
            raise ValueError("before_start_minutes requires event data['start']")
        start_dt = datetime.fromisoformat(str(start).replace("Z", "+00:00"))
        return start_dt - timedelta(minutes=float(before))
    delay = action.get("delay_minutes")
    if delay is None:
        raise ValueError("schedule needs at | before_start_minutes | delay_minutes")
    return datetime.now(timezone.utc) + timedelta(minutes=float(delay))


async def act_schedule(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    action: dict,
    event: str = "",
    data: dict | None = None,
    rule_key: str | None = None,
) -> str:
    nested = action.get("action") or {}
    nested_type = nested.get("type")
    if nested_type not in SCHEDULABLE_ACTION_TYPES:
        logger.warning("automations.schedule.bad_nested %s", nested_type)
        return "skipped"
    try:
        run_at = _resolve_run_at(action, contact, data)
    except (ValueError, TypeError) as exc:
        logger.warning("automations.schedule.bad_run_at %s", str(exc)[:200])
        return "skipped"
    dedupe_key = action.get("dedupe_key")
    if dedupe_key:
        dedupe_key = render_template(str(dedupe_key), contact, data, raw=True).strip() or None
    stored_action = dict(nested)
    stored_action["_event"] = event
    stored_action["_data"] = data or {}
    existing: ScheduledAction | None = None
    if dedupe_key:
        existing = (
            await db.execute(
                select(ScheduledAction).where(
                    ScheduledAction.org_id == tenant.org_id,
                    ScheduledAction.dedupe_key == dedupe_key,
                    ScheduledAction.status == "pending",
                )
            )
        ).scalar_one_or_none()
    if existing is not None:
        existing.run_at = run_at
        existing.action = stored_action
        existing.contact_id = contact.id if contact else existing.contact_id
        existing.rule_key = rule_key or existing.rule_key
        await db.flush()
        row_id = existing.id
        outcome = "rescheduled"
    else:
        row = ScheduledAction(
            org_id=tenant.org_id,
            contact_id=contact.id if contact else None,
            run_at=run_at,
            action=stored_action,
            dedupe_key=dedupe_key,
            rule_key=rule_key,
        )
        db.add(row)
        await db.flush()
        row_id = row.id
        outcome = "scheduled"
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id if contact else None,
        kind="automation",
        body=f"Scheduled {nested_type} for {run_at.isoformat()}"[:280],
        actor=ACTOR,
        meta={
            "action": "schedule",
            "scheduled_action_id": str(row_id),
            "nested_type": nested_type,
            "run_at": run_at.isoformat(),
            "dedupe_key": dedupe_key,
            "outcome": outcome,
            "event": event,
        },
    )
    return outcome


async def cancel_scheduled_by_key(
    db: AsyncSession, *, org_id, dedupe_key: str, prefix: bool = False
) -> int:
    cond = (
        ScheduledAction.dedupe_key.like(dedupe_key.replace("%", "\\%") + "%")
        if prefix
        else ScheduledAction.dedupe_key == dedupe_key
    )
    result = await db.execute(
        update(ScheduledAction)
        .where(ScheduledAction.org_id == org_id, ScheduledAction.status == "pending", cond)
        .values(status="canceled", updated_at=datetime.now(timezone.utc))
    )
    return int(getattr(result, "rowcount", 0) or 0)


async def act_cancel_scheduled(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    dedupe_key: str,
    prefix: bool = False,
    event: str = "",
    data: dict | None = None,
) -> str:
    key = render_template(str(dedupe_key or ""), contact, data, raw=True).strip()
    if not key:
        return "skipped"
    count = await cancel_scheduled_by_key(db, org_id=tenant.org_id, dedupe_key=key, prefix=prefix)
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id if contact else None,
        kind="automation",
        body=f"Canceled {count} scheduled action(s) for {key}"[:280],
        actor=ACTOR,
        meta={
            "action": "cancel_scheduled",
            "dedupe_key": key,
            "prefix": prefix,
            "canceled": count,
            "event": event,
        },
    )
    return "canceled"


async def act_notify(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    body_template: str,
    title: str = "",
    numbers: list[str] | None = None,
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    rendered = render_template(body_template or "", contact, data, custom_values).strip()
    if not rendered:
        return "skipped"
    rendered_title = (
        render_template(title or "", contact, data, custom_values).strip() or "Automation alert"
    )
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id if contact else None,
        kind="automation",
        body=rendered,
        actor=ACTOR,
        meta={"notify": True, "title": rendered_title},
    )
    try:
        from src.core.models.seams import DeviceToken
        from src.services.push import _default_transport, build_messages

        tokens = (
            (
                await db.execute(
                    select(DeviceToken.expo_push_token).where(DeviceToken.org_id == tenant.org_id)
                )
            )
            .scalars()
            .all()
        )
        tokens = [t for t in tokens if t]
        if tokens:
            rid_push = await _receipt_open("push", None)
            try:
                messages = build_messages(
                    tokens, rendered_title, rendered, {"event": "automation_notify"}
                )
                await _default_transport(messages)
                await _receipt_stamp(rid_push, "sent", None)
            except Exception as exc:
                logger.warning("automations.notify.push_failed %s", str(exc)[:200])
                await _receipt_stamp(rid_push, "failed", None)
    except Exception as exc:
        logger.warning("automations.notify.push_failed %s", str(exc)[:200])
    sent_count = 0
    if numbers:
        sms_from = tenant.sms_number or tenant.primary_number
        for raw in numbers:
            num = str(raw or "").strip()
            if not num:
                continue
            rid_n = None
            try:
                rid_n = await _receipt_open("notify_sms", num)
                result = await send_sms(
                    db=db,
                    location_id=tenant.location_id,
                    to=num,
                    body=rendered,
                    from_number=sms_from,
                )
                message_id = result.get("provider_message_id")
                if not message_id:
                    await _receipt_stamp(rid_n, "failed", None)
                    continue
                await _receipt_stamp(rid_n, "sent", message_id)
                sent_count += 1
            except Exception as exc:
                logger.warning('automations.notify.sms_failed type=%s', type(exc).__name__)
                if rid_n is not None:
                    await _receipt_stamp(rid_n, "failed", None)
    return f"notified+sms:{sent_count}" if numbers else "notified"


_FIRST_TOUCH_EVENTS = frozenset({"lead_created", "missed_call", "call_missed"})
_MISSED_CALL_EVENTS = frozenset({"missed_call", "call_missed"})
_CHAT_WIDGET_SOURCES = frozenset({"webchat", "chat_widget", "chat-widget"})
_CONTACT_REQUIRED = {
    "add_tag",
    "send_sms",
    "send_email",
    "move_stage",
    "update_contact_field",
}


async def act_send_sms(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact,
    body: str,
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    if not await messaging_allowed(db, tenant, contact, "sms"):
        return "skipped"
    if "{{trigger_link." in (body or ""):
        from src.services.trigger_links import resolve_trigger_link_tokens

        data = {**(data or {}), **await resolve_trigger_link_tokens(db, tenant.org_id)}
    text = render_template(body or "", contact, data, custom_values).strip()
    if not text or not contact.phone or contact.dnc:
        return "skipped"
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.org_id == tenant.org_id,
                Conversation.contact_id == contact.id,
                Conversation.channel == "sms",
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(org_id=tenant.org_id, contact_id=contact.id, channel="sms")
        db.add(conv)
        await db.flush()
    sms_from = tenant.sms_number or tenant.primary_number
    rid = await _receipt_open("sms", contact.phone)
    result = await send_sms(
        location_id=tenant.location_id, to=contact.phone, body=text, from_number=sms_from, db=db
    )
    if not result.get("provider_message_id"):
        await _receipt_stamp(rid, "failed", None)
        return "failed"
    await _receipt_stamp(rid, result.get("status"), result.get("provider_message_id"))
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id,
        kind="sms",
        direction="outbound",
        body=text,
        actor=ACTOR,
        conversation_id=conv.id,
        provider_message_id=result.get("provider_message_id"),
        meta={
            "status": result.get("status", "queued"),
            "from_number": sms_from,
            "to_number": contact.phone,
        },
    )
    conv.last_message_at = datetime.now(timezone.utc)
    conv.last_message_preview = text[:280]
    await db.flush()
    return str(result.get("status", "queued"))


async def act_send_email(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact,
    subject_template: str,
    body_template: str,
    data: dict | None = None,
    custom_values: dict | None = None,
) -> str:
    if not await messaging_allowed(db, tenant, contact, "email"):
        return "skipped"
    from src.integrations import google_mail

    if "{{trigger_link." in (subject_template or "") or "{{trigger_link." in (body_template or ""):
        from src.services.trigger_links import resolve_trigger_link_tokens

        data = {**(data or {}), **await resolve_trigger_link_tokens(db, tenant.org_id)}
    if not contact.email:
        logger.warning("automations.send_email.no_contact_email org=%s", tenant.org_id)
        return "skipped"
    from src.services.email_accounts import canonical_org_account

    acct = await canonical_org_account(db, tenant.org_id, require_scope="gmail.send")
    if acct is None:
        logger.warning("automations.send_email.no_mailbox org=%s", tenant.org_id)
        return "skipped"
    rid = await _receipt_open("email", contact.email)
    try:
        access_token = await fresh_access_token(db, acct)
    except Exception as exc:
        logger.warning("automations.send_email.token_failed %s", type(exc).__name__)
        await _receipt_stamp(rid, "failed", None)
        return "failed"
    subject = render_template(subject_template or "", contact, data, custom_values).strip()
    body = render_template(body_template or "", contact, data, custom_values)
    if not body.strip():
        await _receipt_stamp(rid, "skipped", None)
        return "skipped"
    result = await google_mail.send_email(
        from_email=acct.email,
        access_token=access_token,
        to=contact.email,
        subject=subject or "Message",
        body_text=body,
    )
    await _receipt_stamp(rid, result.get("status"), result.get("message_id"))
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.org_id == tenant.org_id,
                Conversation.contact_id == contact.id,
                Conversation.channel == "email",
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(org_id=tenant.org_id, contact_id=contact.id, channel="email")
        db.add(conv)
        await db.flush()
    await record(
        db,
        org_id=tenant.org_id,
        contact_id=contact.id,
        kind="email",
        direction="outbound",
        body=body,
        actor=ACTOR,
        conversation_id=conv.id,
        provider_message_id=result.get("message_id"),
        meta={
            "status": result.get("status", "failed"),
            "subject": subject,
            "from_email": acct.email,
            "to_email": contact.email,
            "thread_id": result.get("thread_id"),
        },
    )
    conv.last_message_at = datetime.now(timezone.utc)
    conv.last_message_preview = (f"{subject} - {body}" if subject else body)[:280]
    await db.flush()
    return str(result.get("status", "failed"))


async def execute_action(
    db: AsyncSession,
    *,
    tenant: Tenant,
    contact: Contact | None,
    action: dict,
    event: str = "",
    data: dict | None = None,
    rule_key: str | None = None,
    custom_values: dict | None = None,
) -> str:
    kind = action.get("type")
    if kind in _CONTACT_REQUIRED and contact is None:
        logger.warning("automations.no_contact_for %s", kind)
        return "skipped"
    if kind == "add_tag":
        assert contact is not None
        added = await act_add_tag(db, tenant=tenant, contact=contact, tag=action.get("tag", ""))
        return "added" if added else "noop"
    if kind == "send_sms":
        return await act_send_sms(
            db,
            tenant=tenant,
            contact=contact,
            body=action.get("body", ""),
            data=data,
            custom_values=custom_values,
        )
    if kind == "send_email":
        return await act_send_email(
            db,
            tenant=tenant,
            contact=contact,
            subject_template=action.get("subject_template", ""),
            body_template=action.get("body_template", ""),
            data=data,
            custom_values=custom_values,
        )
    if kind == "webhook":
        return await act_webhook(
            db,
            tenant=tenant,
            contact=contact,
            url=action.get("url", ""),
            payload_template=action.get("payload_template"),
            event=event,
            data=data,
            custom_values=custom_values,
        )
    if kind == "http_request":
        return await act_http_request(
            db,
            tenant=tenant,
            contact=contact,
            method=action.get("method", "GET"),
            url=action.get("url", ""),
            headers=action.get("headers"),
            body_template=action.get("body_template"),
            event=event,
            data=data,
            custom_values=custom_values,
        )
    if kind == "move_stage":
        assert contact is not None
        return await act_move_stage(
            db,
            tenant=tenant,
            contact=contact,
            stage_name=action.get("stage_name", ""),
            pipeline_name=action.get("pipeline_name"),
        )
    if kind == "update_contact_field":
        assert contact is not None
        return await act_update_contact_field(
            db,
            tenant=tenant,
            contact=contact,
            field_name=action.get("field", ""),
            value_template=action.get("value", ""),
            data=data,
            custom_values=custom_values,
        )
    if kind == "notify":
        _nums = action.get("numbers")
        return await act_notify(
            db,
            tenant=tenant,
            contact=contact,
            body_template=action.get("body_template", ""),
            title=action.get("title", ""),
            numbers=list(_nums) if isinstance(_nums, (list, tuple)) else None,
            data=data,
            custom_values=custom_values,
        )
    if kind == "schedule":
        return await act_schedule(
            db,
            tenant=tenant,
            contact=contact,
            action=action,
            event=event,
            data=data,
            rule_key=rule_key,
        )
    if kind == "cancel_scheduled":
        return await act_cancel_scheduled(
            db,
            tenant=tenant,
            contact=contact,
            dedupe_key=action.get("dedupe_key", ""),
            prefix=bool(action.get("prefix")),
            event=event,
            data=data,
        )
    logger.warning("automations.unknown_action %s", kind)
    return "skipped"


STOP_KEYWORDS = frozenset(
    {
        "stop",
        "stopall",
        "unsubscribe",
        "cancel",
        "end",
        "quit",
        "optout",
        "opt-out",
        "revoke",
        "remove",
    }
)


def _words(text: str) -> list[str]:
    out: list[str] = []
    for raw in (text or "").lower().split():
        word = raw.strip(".,!?;:\"'()[]{}")
        if word:
            out.append(word)
    return out


def _keyword_any_matches(data: dict, keywords: list) -> bool:
    words = _words(str(data.get("body") or ""))
    if not words:
        return False
    if STOP_KEYWORDS.intersection(words):
        return False
    wanted = {
        str(k).strip().lower()
        for k in keywords or []
        if str(k).strip() and str(k).strip().lower() not in STOP_KEYWORDS
    }
    if not wanted:
        return False
    return bool(wanted.intersection(words))


def _rule_matches(rule: dict, event: str, contact: Contact | None, data: dict) -> bool:
    if rule.get("enabled") is False:
        return False
    trigger = rule.get("trigger") or rule.get("event")
    if trigger != event:
        return False
    if event == "message_received" and str(data.get("direction") or "").lower() != "inbound":
        return False
    conditions = rule.get("conditions") or {}
    if not isinstance(conditions, dict):
        return False
    for key, expected in conditions.items():
        if key == "keyword_any":
            if not isinstance(expected, list) or not _keyword_any_matches(data, expected):
                return False
            continue
        actual = gate_lookup(key, contact, data)
        if str(actual or "").strip().lower() != str(expected or "").strip().lower():
            return False
    return True


async def run_rules_for_event(db: AsyncSession, *, tenant: Tenant, event: str, data: dict) -> dict:
    rules = ((tenant.agent_config or {}).get("automations") or {}).get("rules") or []
    executed = skipped = 0
    contact = await fetch_event_contact(db, tenant, data)
    from src.services.custom_values import resolve_custom_values

    custom_values = await resolve_custom_values(db, tenant.org_id)
    for rule in rules:
        if not _rule_matches(rule, event, contact, data):
            continue
        for action in rule.get("actions") or []:
            kind = action.get("type")
            try:
                status = await execute_action(
                    db,
                    tenant=tenant,
                    contact=contact,
                    action=action,
                    event=event,
                    data=data,
                    rule_key=rule.get("key"),
                    custom_values=custom_values,
                )
                if (
                    status == "skipped"
                    or status.startswith("suppressed")
                    or status.startswith("deferred")
                ):
                    skipped += 1
                else:
                    executed += 1
            except Exception as exc:
                logger.warning("automations.action_failed %s %s", kind, str(exc)[:200])
                skipped += 1
    return {"executed": executed, "skipped": skipped}
