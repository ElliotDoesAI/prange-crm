from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.billing import BillingProfile

logger = logging.getLogger(__name__)
STATUS_NONE = "none"
STATUS_TRIALING = "trialing"
STATUS_ACTIVE = "active"
STATUS_PAST_DUE = "past_due"
STATUS_LAPSED = "lapsed"
STATUS_CANCELED = "canceled"


async def _get_profile(db: AsyncSession, org_id: uuid.UUID) -> BillingProfile | None:
    return (
        await db.execute(select(BillingProfile).where(BillingProfile.org_id == org_id))
    ).scalar_one_or_none()


async def _profile_for_customer(db: AsyncSession, customer_id: str) -> BillingProfile | None:
    return (
        await db.execute(
            select(BillingProfile).where(BillingProfile.stripe_customer_id == customer_id)
        )
    ).scalar_one_or_none()


async def apply_subscription_active(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    subscription_id: str | None = None,
    source: str = "stripe_webhook",
) -> bool:
    profile = await _get_profile(db, org_id)
    if profile is None:
        profile = BillingProfile(org_id=org_id, status=STATUS_ACTIVE)
        if subscription_id:
            profile.stripe_subscription_id = subscription_id
        db.add(profile)
        logger.info("billing.lifecycle.active_new org=%s source=%s", org_id, source)
        return True
    if profile.status == STATUS_ACTIVE:
        return False
    prev = profile.status
    profile.status = STATUS_ACTIVE
    if subscription_id and (not profile.stripe_subscription_id):
        profile.stripe_subscription_id = subscription_id
    plan = dict(profile.plan or {})
    plan.pop("trial_ending_flagged", None)
    profile.plan = plan
    logger.info("billing.lifecycle.active org=%s %s->active source=%s", org_id, prev, source)
    return True


async def apply_payment_failed(
    db: AsyncSession, *, org_id: uuid.UUID, source: str = "stripe_webhook"
) -> bool:
    profile = await _get_profile(db, org_id)
    if profile is None:
        return False
    if profile.status in (STATUS_PAST_DUE, STATUS_LAPSED, STATUS_CANCELED):
        return False
    prev = profile.status
    profile.status = STATUS_PAST_DUE
    logger.info("billing.lifecycle.past_due org=%s %s->past_due source=%s", org_id, prev, source)
    return True


async def apply_subscription_canceled(
    db: AsyncSession, *, org_id: uuid.UUID, source: str = "stripe_webhook"
) -> bool:
    profile = await _get_profile(db, org_id)
    if profile is None:
        return False
    if profile.status == STATUS_LAPSED:
        return False
    prev = profile.status
    profile.status = STATUS_LAPSED
    logger.info("billing.lifecycle.lapsed org=%s %s->lapsed source=%s", org_id, prev, source)
    return True
