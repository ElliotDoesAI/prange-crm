from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity


async def record(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    contact_id: uuid.UUID | None,
    kind: str,
    body: str = "",
    direction: str | None = None,
    actor: str = "system",
    conversation_id: uuid.UUID | None = None,
    provider_message_id: str | None = None,
    meta: dict[str, Any] | None = None,
) -> Activity:
    activity = Activity(
        org_id=org_id,
        contact_id=contact_id,
        conversation_id=conversation_id,
        kind=kind,
        direction=direction,
        body=body or "",
        meta=meta,
        actor=actor,
        provider_message_id=provider_message_id,
    )
    db.add(activity)
    await db.flush()
    return activity


def actor_for_user(user_id: uuid.UUID) -> str:
    return f"user:{user_id}"
