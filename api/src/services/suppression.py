from __future__ import annotations
import uuid
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact
from src.core.models.suppression import (
    CONSENT_CHANNELS,
    CONSENT_STATUSES,
    SUPPRESSION_KINDS,
    ConsentRecord,
    SuppressionEvent,
)


class SuppressionError(Exception):
    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)


class InvalidSuppressionValue(SuppressionError):
    pass


class ContactNotFound(SuppressionError):
    pass


class NoActiveSuppression(SuppressionError):
    pass


_RESOLVE_SQL = text("SELECT store, matched FROM crm.suppression_hits(:org, :phone, :email)")
_EVIDENCE_SQL = text(
    "\n    SELECT c.id AS contact_id,\n           COALESCE((\n               SELECT json_agg(json_build_object('store', h.store, 'matched', h.matched))\n               FROM crm.suppression_hits(:org, c.phone, c.email) h\n           ), '[]'::json) AS suppressions,\n           COALESCE((\n               SELECT json_agg(json_build_object(\n                   'id', k.id, 'channel', k.channel, 'status', k.status,\n                   'source', k.source, 'note', k.note, 'actor', k.actor, 'evidence', k.meta,\n                   'created_at', k.created_at) ORDER BY k.created_at)\n               FROM crm.consent_record k\n              WHERE k.org_id = :org AND k.contact_id = c.id\n           ), '[]'::json) AS consents\n      FROM crm.contacts c\n     WHERE c.id = :cid AND c.org_id = :org\n    "
)
_DNC_INSERT_SQL = text(
    "\n    INSERT INTO crm.dnc (org_id, phone, reason, source)\n    VALUES (:org, :phone, :reason, :source)\n    ON CONFLICT (org_id, phone) DO NOTHING\n    "
)
_DNC_DELETE_SQL = text(
    "DELETE FROM crm.dnc WHERE org_id = :org AND right(regexp_replace(phone, '[^0-9]', '', 'g'), 10) =     right(regexp_replace(:phone, '[^0-9]', '', 'g'), 10)"
)
_EMAIL_APPEND_SQL = text(
    "UPDATE crm.organizations SET settings = jsonb_set(COALESCE(settings, '{}'::jsonb), '{email_suppression}', COALESCE(settings->'email_suppression', '[]'::jsonb) || to_jsonb(CAST(:email AS text))) WHERE id = :org AND NOT (COALESCE(settings->'email_suppression', '[]'::jsonb) ? CAST(:email AS text))"
)
_EMAIL_REMOVE_SQL = text(
    "UPDATE crm.organizations SET settings = jsonb_set(COALESCE(settings, '{}'::jsonb), '{email_suppression}', (SELECT COALESCE(jsonb_agg(e), '[]'::jsonb) FROM jsonb_array_elements_text(COALESCE(settings->'email_suppression', '[]'::jsonb)) t(e) WHERE lower(e) <> lower(:email))) WHERE id = :org"
)
_EMAIL_PRESENT_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM jsonb_array_elements_text(COALESCE(o.settings->'email_suppression', '[]'::jsonb)) e(value) WHERE lower(e.value) = lower(:email)) FROM crm.organizations o WHERE o.id = :org"
)


def normalize_phone(value: str) -> str:
    return (value or "").strip()


def normalize_email(value: str) -> str:
    return (value or "").strip().lower()


async def resolve_hits(
    db: AsyncSession, *, org_id: uuid.UUID, phone: str | None = None, email: str | None = None
) -> list[dict]:
    result = await db.execute(
        _RESOLVE_SQL, {"org": org_id, "phone": phone or "", "email": email or ""}
    )
    return [{"store": row.store, "matched": row.matched} for row in result]


async def _audit(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    action: str,
    kind: str,
    value: str,
    reason: str | None,
    actor: str,
    contact_id: uuid.UUID | None,
) -> None:
    db.add(
        SuppressionEvent(
            org_id=org_id,
            action=action,
            kind=kind,
            value=value,
            reason=reason,
            actor=actor,
            contact_id=contact_id,
        )
    )


async def add_suppression(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    kind: str,
    value: str,
    reason: str | None = None,
    actor: str,
    contact_id: uuid.UUID | None = None,
) -> dict:
    if kind not in SUPPRESSION_KINDS:
        raise InvalidSuppressionValue(f"kind must be one of {list(SUPPRESSION_KINDS)}")
    changed = False
    if kind == "phone":
        normalized = normalize_phone(value)
        if not normalized:
            raise InvalidSuppressionValue("a phone number is required")
        result = await db.execute(
            _DNC_INSERT_SQL,
            {"org": org_id, "phone": normalized, "reason": reason, "source": "manual"},
        )
        changed = result.rowcount > 0
    else:
        normalized = normalize_email(value)
        if "@" not in normalized:
            raise InvalidSuppressionValue("an email address is required")
        result = await db.execute(_EMAIL_APPEND_SQL, {"org": org_id, "email": normalized})
        changed = result.rowcount > 0
    if changed:
        await _audit(
            db,
            org_id=org_id,
            action="add",
            kind=kind,
            value=normalized,
            reason=reason,
            actor=actor,
            contact_id=contact_id,
        )
    return {
        "ok": True,
        "status": "added" if changed else "already",
        "kind": kind,
        "value": normalized,
    }


async def lift_suppression(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    kind: str,
    value: str,
    reason: str | None = None,
    actor: str,
    contact_id: uuid.UUID | None = None,
) -> dict:
    if kind not in SUPPRESSION_KINDS:
        raise InvalidSuppressionValue(f"kind must be one of {list(SUPPRESSION_KINDS)}")
    if kind == "phone":
        normalized = normalize_phone(value)
        if not normalized:
            raise InvalidSuppressionValue("a phone number is required")
        result = await db.execute(_DNC_DELETE_SQL, {"org": org_id, "phone": normalized})
        changed = result.rowcount > 0
    else:
        normalized = normalize_email(value)
        present = (
            await db.execute(_EMAIL_PRESENT_SQL, {"org": org_id, "email": normalized})
        ).scalar()
        if not present:
            raise NoActiveSuppression("no active email suppression matches this address")
        await db.execute(_EMAIL_REMOVE_SQL, {"org": org_id, "email": normalized})
        changed = True
    if not changed:
        raise NoActiveSuppression("no active suppression matches this value")
    await _audit(
        db,
        org_id=org_id,
        action="lift",
        kind=kind,
        value=normalized,
        reason=reason,
        actor=actor,
        contact_id=contact_id,
    )
    return {"ok": True, "status": "lifted", "kind": kind, "value": normalized}


async def record_consent(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    contact_id: uuid.UUID,
    channel: str,
    status: str,
    source: str | None = None,
    expected_destination: str | None = None,
    note: str | None = None,
    actor: str,
) -> dict:
    if channel not in CONSENT_CHANNELS:
        raise InvalidSuppressionValue(f"channel must be one of {list(CONSENT_CHANNELS)}")
    if status not in CONSENT_STATUSES:
        raise InvalidSuppressionValue(f"status must be one of {list(CONSENT_STATUSES)}")
    contact = await db.scalar(
        select(Contact).where(Contact.id == contact_id, Contact.org_id == org_id)
    )
    if contact is None:
        raise ContactNotFound("contact not found")
    method = (source or "").strip()
    if status == "granted" and (not method or not actor.startswith("user:")):
        raise InvalidSuppressionValue(
            "A staff grant requires the staff identity and how consent was obtained."
        )
    destination = contact.email if channel == "email" else contact.phone
    if expected_destination is not None and expected_destination != destination:
        raise InvalidSuppressionValue("The destination has changed. Check the contact details.")
    if status == "granted" and not destination:
        raise InvalidSuppressionValue("Add the contact destination before recording consent.")
    row = ConsentRecord(
        org_id=org_id,
        contact_id=contact_id,
        channel=channel,
        status=status,
        source="staff",
        note=note,
        actor=actor,
        meta={"method": method, "destination": destination},
    )
    db.add(row)
    await db.flush()
    return {
        "id": str(row.id),
        "contact_id": str(contact_id),
        "channel": channel,
        "status": status,
        "source": row.source,
    }


async def contactability_evidence(
    db: AsyncSession, *, org_id: uuid.UUID, contact_id: uuid.UUID
) -> dict:
    row = (await db.execute(_EVIDENCE_SQL, {"org": org_id, "cid": contact_id})).first()
    if row is None:
        raise ContactNotFound("contact not found")
    suppressions = row.suppressions or []
    hits = [dict(s) for s in suppressions]
    reasons = sorted({str(h["store"]) for h in hits})
    decision_contactable = not hits
    return {
        "contact_id": str(row.contact_id),
        "suppressions": hits,
        "consents": [dict(c) for c in row.consents or []],
        "decision": {
            "rule": "suppressed anywhere = suppressed everywhere",
            "contactable": decision_contactable,
            "reasons": reasons,
        },
    }


async def messaging_allowed(db, tenant, contact, channel: str, *, webchat_thread=None, booking_id=None) -> bool:
    if not contact or contact.org_id != tenant.org_id or contact.dnc:
        return False
    if channel not in {"sms", "email"} or not (
        contact.phone if channel == "sms" else contact.email
    ):
        return False
    destination = contact.phone if channel == "sms" else contact.email
    evidence = (
        select(ConsentRecord)
        .where(
            ConsentRecord.contact_id == contact.id,
            ConsentRecord.org_id == tenant.org_id,
            ConsentRecord.channel == channel,
        )
        .order_by(ConsentRecord.created_at.desc(), ConsentRecord.id.desc())
        .limit(1)
    )
    general = await db.scalar(
        evidence.where(
            ConsentRecord.source.is_distinct_from("public_booking"),
            or_(
                ConsentRecord.source.is_distinct_from("chat_widget"),
                ConsentRecord.meta["thread"].astext.is_(None),
            )
        )
    )
    if booking_id is not None:
        if channel != "sms" or (general and general.status != "granted"):
            return False
        grant = await db.scalar(evidence.where(
            ConsentRecord.source == "public_booking", ConsentRecord.meta["booking_id"].astext == str(booking_id)
        ))
        if not grant or not grant.created_at or grant.status != "granted":
            return False
        proof = grant.meta or {}
        if proof.get("destination") != destination or not proof.get("wording") or proof.get("booking_id") != str(booking_id):
            return False
    elif webchat_thread is None:
        if not general or general.status != "granted" or not general.created_at:
            return False
        proof = general.meta or {}
        if proof.get("destination") != destination:
            return False
        if general.source == "staff":
            if not (general.actor or "").startswith("user:") or not proof.get("method"):
                return False
        elif general.source == "form":
            if not proof.get("submission_id") or not proof.get("wording"):
                return False
        else:
            return False
    else:
        if channel != "sms" or (general and general.status != "granted"):
            return False
        widget = await db.scalar(
            evidence.where(
                ConsentRecord.source == "chat_widget",
                ConsentRecord.meta["thread"].astext == str(webchat_thread),
            )
        )
        if not widget or widget.status != "granted" or not widget.created_at:
            return False
        proof = widget.meta or {}
        if (
            proof.get("destination") != destination
            or not proof.get("activity_id")
            or not proof.get("wording")
        ):
            return False
    return not await resolve_hits(
        db, org_id=tenant.org_id, phone=contact.phone, email=contact.email
    )
