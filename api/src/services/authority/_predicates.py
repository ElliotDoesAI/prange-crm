from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import bind_named_system
from src.services.authority._policy import ADMIN_MEMBER_ROLES


async def client_owner(db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID) -> bool:
    role = (
        await db.execute(
            text("SELECT role FROM crm.org_members WHERE org_id = :org AND user_id = :actor"),
            {"org": org_id, "actor": actor_id},
        )
    ).scalar()
    return role == "owner"


async def platform_owner(db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID) -> bool:
    org_type = (
        await db.execute(
            text("SELECT org_type FROM crm.organizations WHERE id = :org"), {"org": org_id}
        )
    ).scalar()
    if org_type != "platform":
        return False
    role = (
        await db.execute(
            text("SELECT role FROM crm.org_members WHERE org_id = :org AND user_id = :actor"),
            {"org": org_id, "actor": actor_id},
        )
    ).scalar()
    return role == "owner"


async def platform_admin(sessionmaker: Any, actor_id: uuid.UUID) -> bool:
    async with sessionmaker() as session:
        await bind_named_system(session, "authority.platform_admin")
        role = (
            await session.execute(
                text(
                    "\n                    SELECT m.role\n                    FROM crm.org_members m\n                    JOIN crm.organizations o ON o.id = m.org_id\n                    WHERE m.user_id = :actor\n                      AND o.org_type = 'platform'\n                      AND m.role IN ('owner', 'admin')\n                    LIMIT 1\n                    "
                ),
                {"actor": actor_id},
            )
        ).scalar()
        await session.commit()
    return role in ADMIN_MEMBER_ROLES
