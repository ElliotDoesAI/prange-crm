from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Opportunity
from src.core.models.scheduling import Booking
from src.core.tenancy import AGENCY_ORG_ID

logger = logging.getLogger(__name__)
SHOWED_WINDOW_HOURS = 2
_SHOWABLE_STATUSES = ("confirmed", "rescheduled", "no_show")


async def _audit(
    db: AsyncSession,
    *,
    kind: str,
    org_id: uuid.UUID | None,
    target_table: str,
    target_id: uuid.UUID | None,
    field: str | None,
    before: Any,
    after: Any,
    signal: str | None = None,
    meta: dict | None = None,
) -> None:
    try:
        await db.execute(
            text(
                "\n                INSERT INTO crm.outcome_tracking_audit\n                    (kind, org_id, target_table, target_id, field,\n                     before_value, after_value, signal, meta)\n                VALUES (:kind, :org_id, :tbl, :tid, :field,\n                        :before, :after, :signal, CAST(:meta AS jsonb))\n                "
            ),
            {
                "kind": kind,
                "org_id": str(org_id) if org_id else None,
                "tbl": target_table,
                "tid": str(target_id) if target_id else None,
                "field": field,
                "before": None if before is None else str(before),
                "after": None if after is None else str(after),
                "signal": signal,
                "meta": __import__("json").dumps(meta) if meta else None,
            },
        )
    except Exception as exc:
        logger.warning("outcome_audit.failed kind=%s %s", kind, str(exc)[:160])


async def resolve_user_id_by_email(db: AsyncSession, email: str | None) -> uuid.UUID | None:
    if not email or "@" not in email:
        return None
    try:
        row = (
            await db.execute(
                text("SELECT id FROM auth.users WHERE lower(email)=lower(:e) LIMIT 1"),
                {"e": email.strip()},
            )
        ).first()
        return row[0] if row else None
    except Exception as exc:
        logger.debug("resolve_user_by_email.failed %s", type(exc).__name__)
        return None


async def resolve_org_sole_closer(db: AsyncSession, org_id: uuid.UUID) -> uuid.UUID | None:
    try:
        rows = (
            await db.execute(
                text("SELECT user_id FROM crm.org_members WHERE org_id=:o AND role <> 'owner'"),
                {"o": str(org_id)},
            )
        ).all()
    except Exception:
        return None
    ids = [r[0] for r in rows]
    return ids[0] if len(ids) == 1 else None


async def resolve_opp_owner(
    db: AsyncSession, *, org_id: uuid.UUID, opp: Opportunity, contact: Contact | None
) -> tuple[uuid.UUID | None, str]:
    """Resolve a won opp's true owner from the highest-confidence signal available."""
    contact_id = opp.contact_id
    if contact_id is not None:
        bk = (
            await db.execute(
                select(Booking.assigned_member_user_id)
                .where(
                    Booking.org_id == org_id,
                    Booking.contact_id == contact_id,
                    Booking.assigned_member_user_id.is_not(None),
                )
                .order_by(Booking.start_utc.desc())
                .limit(1)
            )
        ).first()
        if bk and bk[0]:
            return (bk[0], "booking_assigned_member")
    email = contact.email if contact else None
    if email:
        row = (
            await db.execute(
                text(
                    "SELECT created_by FROM crm.checkout_links WHERE org_id=:o AND status='paid' AND lower(prefill_email)=lower(:e) AND created_by LIKE 'user:%' ORDER BY updated_at DESC LIMIT 1"
                ),
                {"o": str(org_id), "e": email},
            )
        ).first()
        if row and row[0]:
            try:
                return (uuid.UUID(str(row[0]).split("user:", 1)[1]), "checkout_creator")
            except (ValueError, IndexError):
                pass
    if org_id == AGENCY_ORG_ID:
        closer = await resolve_org_sole_closer(db, org_id)
        if closer is not None:
            return (closer, "agency_sole_closer")
    return (None, "none")


async def _set_opp_owner(
    db: AsyncSession, *, opp: Opportunity, user_id: uuid.UUID, provenance: str, actor: str
) -> None:
    before = str(opp.assigned_to) if opp.assigned_to else None
    opp.assigned_to = user_id
    if hasattr(opp, "updated_by"):
        opp.updated_by = actor
    await db.flush()
    await _audit(
        db,
        kind="opp_owner_backfill",
        org_id=opp.org_id,
        target_table="opportunities",
        target_id=opp.id,
        field="assigned_to",
        before=before,
        after=str(user_id),
        signal=provenance,
    )


async def backfill_opp_owners(
    db: AsyncSession,
    *,
    org_id: uuid.UUID = AGENCY_ORG_ID,
    include_open: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    statuses = ["won", "open"] if include_open else ["won"]
    opps = (
        (
            await db.execute(
                select(Opportunity).where(
                    Opportunity.org_id == org_id,
                    Opportunity.status.in_(statuses),
                    Opportunity.assigned_to.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    examined = assigned = unresolved = 0
    by_provenance: dict[str, int] = {}
    samples: list[dict[str, Any]] = []
    for opp in opps:
        examined += 1
        contact = (
            (
                await db.execute(select(Contact).where(Contact.id == opp.contact_id))
            ).scalar_one_or_none()
            if opp.contact_id
            else None
        )
        uid, prov = await resolve_opp_owner(db, org_id=org_id, opp=opp, contact=contact)
        if uid is None:
            unresolved += 1
            continue
        by_provenance[prov] = by_provenance.get(prov, 0) + 1
        if len(samples) < 12:
            samples.append({"opp": str(opp.id), "title": opp.title, "owner": str(uid), "via": prov})
        if dry_run:
            assigned += 1
            continue
        await _set_opp_owner(
            db, opp=opp, user_id=uid, provenance=prov, actor="system:owner_backfill"
        )
        assigned += 1
    return {
        "org_id": str(org_id),
        "status": "ok",
        "dry_run": dry_run,
        "statuses": statuses,
        "examined": examined,
        "assigned": assigned,
        "unresolved": unresolved,
        "by_provenance": by_provenance,
        "samples": samples,
    }


async def assign_owner_on_booking(db: AsyncSession, *, booking: Booking) -> dict[str, Any]:
    result = {"assigned": False}
    try:
        member = booking.assigned_member_user_id
        if member is None or booking.contact_id is None:
            return result
        opp = (
            await db.execute(
                select(Opportunity)
                .where(
                    Opportunity.org_id == booking.org_id,
                    Opportunity.contact_id == booking.contact_id,
                    Opportunity.assigned_to.is_(None),
                )
                .order_by(Opportunity.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if opp is None:
            return result
        await _set_opp_owner(
            db,
            opp=opp,
            user_id=member,
            provenance="booking_assigned_member",
            actor="system:booking_owner",
        )
        result = {"assigned": True, "opportunity_id": str(opp.id), "owner": str(member)}
    except Exception as exc:
        logger.warning(
            "assign_owner_on_booking.failed bk=%s %s", getattr(booking, "id", None), str(exc)[:160]
        )
    return result
