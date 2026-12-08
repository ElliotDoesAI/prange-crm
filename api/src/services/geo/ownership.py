from __future__ import annotations
import uuid
from datetime import UTC, datetime
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.geo import GbpLocationOwnership
from src.services.geo.gbp_seed import canonical_location_resource_name


class GbpLocationBoundError(Exception):
    pass


async def lookup_verified(
    db: AsyncSession, *, org_id: uuid.UUID, location_resource_name: str
) -> GbpLocationOwnership | None:
    name = canonical_location_resource_name(location_resource_name)
    return (
        await db.execute(
            select(GbpLocationOwnership).where(
                GbpLocationOwnership.org_id == org_id,
                GbpLocationOwnership.location_resource_name == name,
                GbpLocationOwnership.status == "verified",
            )
        )
    ).scalar_one_or_none()


async def bind_verified(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    location_resource_name: str,
    actor: str,
    place_id: str | None = None,
    verification_method: str = "operator",
) -> GbpLocationOwnership:
    name = canonical_location_resource_name(location_resource_name)
    existing = await lookup_verified(db, org_id=org_id, location_resource_name=name)
    if existing is not None:
        return existing
    row = GbpLocationOwnership(
        org_id=org_id,
        location_resource_name=name,
        place_id=place_id or None,
        status="verified",
        verification_method=verification_method,
        verified_at=datetime.now(UTC),
        created_by=actor,
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError as exc:
        raced = await lookup_verified(db, org_id=org_id, location_resource_name=name)
        if raced is not None:
            return raced
        raise GbpLocationBoundError("location_resource_name already bound") from exc
    await db.refresh(row)
    return row
