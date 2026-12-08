from __future__ import annotations
import uuid
from sqlalchemy import not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.team import TeamChannel, TeamMember


def channel_is_gated(channel) -> bool:
    return bool(channel.is_private) or channel.kind == "dm"


def member_exists_clause(channel_id_col, principal: str, org_id: uuid.UUID):
    return (
        select(TeamMember.id)
        .where(
            TeamMember.channel_id == channel_id_col,
            TeamMember.principal == principal,
            TeamMember.org_id == org_id,
        )
        .exists()
    )


def visible_channel_clause(principal: str, org_id: uuid.UUID):
    gated = or_(TeamChannel.is_private.is_(True), TeamChannel.kind == "dm")
    return or_(not_(gated), member_exists_clause(TeamChannel.id, principal, org_id))


async def channel_member_principals(
    db: AsyncSession, channel_id: uuid.UUID, org_id: uuid.UUID
) -> list[str]:
    rows = (
        (
            await db.execute(
                select(TeamMember.principal).where(
                    TeamMember.channel_id == channel_id, TeamMember.org_id == org_id
                )
            )
        )
        .scalars()
        .all()
    )
    return [str(principal) for principal in rows]
