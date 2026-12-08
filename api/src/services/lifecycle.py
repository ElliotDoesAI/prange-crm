from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact, Opportunity, Stage
from src.services.automations import emit_event
from src.services.timeline import record

logger = logging.getLogger(__name__)
ACTOR = "system"


async def _find_contact_by_email(db: AsyncSession, org_id: uuid.UUID, email: str) -> Contact | None:
    email = (email or "").strip().lower()
    if not email:
        return None
    return (
        await db.execute(
            select(Contact).where(Contact.org_id == org_id, func.lower(Contact.email) == email)
        )
    ).scalar_one_or_none()


async def _won_stage_for_pipeline(
    db: AsyncSession, org_id: uuid.UUID, pipeline_id: uuid.UUID
) -> Stage | None:
    return (
        await db.execute(
            select(Stage).where(
                Stage.org_id == org_id,
                Stage.pipeline_id == pipeline_id,
                func.lower(Stage.name) == "won",
            )
        )
    ).scalar_one_or_none()


async def _open_opportunity_for_contact(
    db: AsyncSession, org_id: uuid.UUID, contact_id: uuid.UUID
) -> Opportunity | None:
    return (
        await db.execute(
            select(Opportunity)
            .where(
                Opportunity.org_id == org_id,
                Opportunity.contact_id == contact_id,
                Opportunity.status == "open",
            )
            .order_by(Opportunity.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def advance_opportunity_to_won(
    db: AsyncSession,
    *,
    opp: Opportunity,
    source: str,
    amount_cents: int | None = None,
    set_owner: bool = True,
) -> dict[str, Any]:
    result: dict[str, Any] = {"won": False, "opportunity_id": str(opp.id)}
    try:
        org_id = opp.org_id
        if opp.status == "won":
            result["won"] = True
            result["already_won"] = True
            if set_owner and opp.assigned_to is None:
                await _stamp_owner(db, opp)
            return result
        old_stage_id = opp.stage_id
        won_stage = await _won_stage_for_pipeline(db, org_id, opp.pipeline_id)
        if won_stage is not None:
            opp.stage_id = won_stage.id
        opp.status = "won"
        if (opp.value is None or float(opp.value) == 0.0) and amount_cents:
            opp.value = round(amount_cents / 100, 2)
        if set_owner and opp.assigned_to is None:
            await _stamp_owner(db, opp)
        await db.flush()
        old_stage = (
            await db.execute(select(Stage).where(Stage.id == old_stage_id))
        ).scalar_one_or_none()
        await record(
            db,
            org_id=org_id,
            contact_id=opp.contact_id,
            kind="stage_changed",
            body=won_stage.name if won_stage else "Won",
            actor=ACTOR,
            meta={
                "opportunity_id": str(opp.id),
                "old_stage": old_stage.name if old_stage else None,
                "new_stage": won_stage.name if won_stage else None,
                "won": True,
                "via": source,
            },
        )
        await emit_event(
            db,
            org_id=org_id,
            event="opportunity_won",
            data={
                "contact_id": str(opp.contact_id) if opp.contact_id else None,
                "opportunity_id": str(opp.id),
                "stage": won_stage.name if won_stage else None,
                "value": float(opp.value) if opp.value is not None else None,
                "via": source,
            },
        )
        result["won"] = True
        result["new_stage"] = won_stage.name if won_stage else None
        logger.info(
            "lifecycle.opportunity_won org=%s opp=%s contact=%s source=%s",
            org_id,
            opp.id,
            opp.contact_id,
            source,
        )
    except Exception as exc:
        logger.warning("lifecycle.advance_won_failed opp=%s %s", opp.id, type(exc).__name__)
    return result


async def _stamp_owner(db: AsyncSession, opp: Opportunity) -> None:
    try:
        from src.services.outcome_tracking import _set_opp_owner, resolve_opp_owner

        contact = (
            (
                await db.execute(select(Contact).where(Contact.id == opp.contact_id))
            ).scalar_one_or_none()
            if opp.contact_id
            else None
        )
        uid, prov = await resolve_opp_owner(db, org_id=opp.org_id, opp=opp, contact=contact)
        if uid is not None:
            await _set_opp_owner(
                db, opp=opp, user_id=uid, provenance=prov, actor="system:won_bridge"
            )
    except Exception as exc:
        logger.warning("lifecycle.stamp_owner_failed opp=%s %s", opp.id, type(exc).__name__)


async def mark_paid_opportunity_won(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    customer_email: str | None,
    source: str,
    amount_cents: int | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"matched": False, "won": False}
    try:
        contact = await _find_contact_by_email(db, org_id, customer_email or "")
        if contact is None:
            logger.info('lifecycle.no_contact org=%s source=%s', org_id, source)
            return result
        result["contact_id"] = str(contact.id)
        opp = await _open_opportunity_for_contact(db, org_id, contact.id)
        if opp is None:
            logger.info(
                "lifecycle.no_open_opp org=%s contact=%s source=%s", org_id, contact.id, source
            )
            return result
        result["matched"] = True
        advanced = await advance_opportunity_to_won(
            db, opp=opp, source=f"payment:{source}", amount_cents=amount_cents
        )
        result.update(advanced)
    except Exception as exc:
        logger.warning("lifecycle.mark_won_failed org=%s %s", org_id, type(exc).__name__)
    return result


async def mark_agency_opp_won_by_email(
    db: AsyncSession, *, customer_email: str | None, source: str, amount_cents: int | None = None
) -> dict[str, Any]:
    from src.services.outcome_tracking import AGENCY_ORG_ID

    result: dict[str, Any] = {"agency_matched": False, "agency_won": False}
    try:
        contact = await _find_contact_by_email(db, AGENCY_ORG_ID, customer_email or "")
        if contact is None:
            return result
        opp = await _open_opportunity_for_contact(db, AGENCY_ORG_ID, contact.id)
        if opp is None:
            return result
        result["agency_matched"] = True
        advanced = await advance_opportunity_to_won(
            db, opp=opp, source=f"agency:{source}", amount_cents=amount_cents
        )
        result["agency_won"] = advanced.get("won", False)
        result["agency_opportunity_id"] = str(opp.id)
    except Exception as exc:
        logger.warning("lifecycle.agency_won_failed %s", type(exc).__name__)
    return result
