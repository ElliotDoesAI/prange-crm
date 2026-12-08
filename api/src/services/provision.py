from __future__ import annotations
import logging
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import CustomField, Pipeline, Stage, Tag, Tenant

logger = logging.getLogger(__name__)
DEFAULT_STAGES = ["New", "Contacted", "Qualified", "Booked", "Won", "Lost"]
DEFAULT_TAGS: tuple[tuple[str, str], ...] = (
    ("new-lead", "#475569"),
    ("hot-lead", "#b45309"),
    ("customer", "#28A745"),
    ("follow-up", "#469EA6"),
)
DEFAULT_CUSTOM_FIELDS: tuple[tuple[str, str], ...] = (
    ("website", "Website"),
    ("google_url", "Google Business link"),
    ("place_id", "Google Place ID"),
)


def synthetic_location_id(org_id: uuid.UUID) -> str:
    return "crm" + org_id.hex[:17]


async def provision_org(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    primary_number: str | None = None,
    include_legacy_seeds: bool = False,
) -> Tenant:
    tenant = (await db.execute(select(Tenant).where(Tenant.org_id == org_id))).scalar_one_or_none()
    if tenant is None:
        tenant = Tenant(
            org_id=org_id, location_id=synthetic_location_id(org_id), primary_number=primary_number
        )
        db.add(tenant)
        await db.flush()
        logger.info("provision.tenant_created org=%s loc=%s", org_id, tenant.location_id)
    elif primary_number and (not tenant.primary_number):
        tenant.primary_number = primary_number
    has_pipeline = (
        await db.execute(select(Pipeline.id).where(Pipeline.org_id == org_id).limit(1))
    ).scalar_one_or_none()
    if has_pipeline is None:
        pipeline = Pipeline(org_id=org_id, name="Sales", is_default=True)
        db.add(pipeline)
        await db.flush()
        for i, name in enumerate(DEFAULT_STAGES):
            db.add(Stage(org_id=org_id, pipeline_id=pipeline.id, name=name, position=i))
        await db.flush()
        logger.info("provision.default_pipeline_created org=%s", org_id)
    from src.core.permissions import ensure_default_sets

    await ensure_default_sets(db, org_id)
    await _ensure_default_tags(db, org_id)
    if include_legacy_seeds:
        await _ensure_default_calendar(db, org_id)
        await _ensure_default_custom_fields(db, org_id)
    return tenant


async def _ensure_default_calendar(db: AsyncSession, org_id: uuid.UUID) -> None:
    from src.core.models.organization import OrgMember

    try:
        has_member = (
            await db.execute(select(OrgMember.id).where(OrgMember.org_id == org_id).limit(1))
        ).scalar_one_or_none()
        if has_member is None:
            logger.info("provision.calendar_skipped_no_members org=%s", org_id)
            return
        from src.services.calendar_onboard import provision_booking_ready

        async with db.begin_nested():
            result = await provision_booking_ready(db, org_id=org_id, tier="appointment")
        if result.get("created"):
            logger.info("provision.default_calendar_created org=%s", org_id)
    except Exception:
        logger.exception("provision.calendar_leg_failed org=%s", org_id)


async def _ensure_default_tags(db: AsyncSession, org_id: uuid.UUID) -> None:
    try:
        has_tag = (
            await db.execute(select(Tag.id).where(Tag.org_id == org_id).limit(1))
        ).scalar_one_or_none()
        if has_tag is not None:
            return
        async with db.begin_nested():
            for name, color in DEFAULT_TAGS:
                db.add(Tag(org_id=org_id, name=name, color=color))
            await db.flush()
        logger.info("provision.default_tags_seeded org=%s n=%d", org_id, len(DEFAULT_TAGS))
    except Exception:
        logger.exception("provision.tags_leg_failed org=%s", org_id)


async def _ensure_default_custom_fields(db: AsyncSession, org_id: uuid.UUID) -> None:
    try:
        has_field = (
            await db.execute(
                select(CustomField.id)
                .where(CustomField.org_id == org_id, CustomField.entity == "contact")
                .limit(1)
            )
        ).scalar_one_or_none()
        if has_field is not None:
            return
        async with db.begin_nested():
            for position, (key, label) in enumerate(DEFAULT_CUSTOM_FIELDS):
                db.add(
                    CustomField(
                        org_id=org_id,
                        key=key,
                        label=label,
                        field_type="text",
                        entity="contact",
                        position=position,
                    )
                )
            await db.flush()
        logger.info(
            "provision.default_custom_fields_seeded org=%s n=%d", org_id, len(DEFAULT_CUSTOM_FIELDS)
        )
    except Exception:
        logger.exception("provision.custom_fields_leg_failed org=%s", org_id)
