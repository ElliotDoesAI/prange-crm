from __future__ import annotations
import uuid
from collections.abc import Awaitable, Callable
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.authority._policy import V1_CONNECTION

ConnectionPredicate = Callable[[AsyncSession, uuid.UUID, Any], Awaitable[bool]]


async def _telephony_location_present(
    session: AsyncSession, org_id: uuid.UUID, location_id: Any
) -> bool:
    if not location_id:
        return False
    row = (
        await session.execute(
            text("SELECT location_id FROM crm.tenants WHERE org_id = :org AND location_id = :loc"),
            {"org": org_id, "loc": str(location_id)},
        )
    ).scalar()
    return row is not None


REQUIRED_CONNECTIONS: dict[str, ConnectionPredicate] = {V1_CONNECTION: _telephony_location_present}
