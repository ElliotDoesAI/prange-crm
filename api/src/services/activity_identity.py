from __future__ import annotations
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity


class ActivityIdentityCollision(RuntimeError):
    pass


async def find_scoped_provider_activity(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    kind: str,
    direction: str | None,
    provider_message_id: str,
) -> Activity | None:
    scoped = (
        await db.execute(
            select(Activity).where(
                Activity.org_id == org_id,
                Activity.kind == kind,
                Activity.direction == direction,
                Activity.provider_message_id == provider_message_id,
            )
        )
    ).scalar_one_or_none()
    if scoped is not None:
        return scoped
    collision = (
        await db.execute(
            select(Activity.id).where(Activity.provider_message_id == provider_message_id)
        )
    ).scalar_one_or_none()
    if collision is not None:
        raise ActivityIdentityCollision("provider_message_id belongs to another org/kind/direction")
    return None
