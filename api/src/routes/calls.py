from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.permissions import enforce_module
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.activity import Activity

router = APIRouter(prefix="/calls", tags=["calls"])


@router.get("")
async def list_calls(
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    limit: int = Query(50, ge=1, le=100),
):
    rows = (
        await db.execute(
            select(Activity.id, Activity.direction, Activity.created_at)
            .where(Activity.org_id == org.org.id, Activity.kind == "call")
            .order_by(Activity.created_at.desc())
            .limit(limit)
        )
    ).mappings()
    return [dict(row) for row in rows]


enforce_module(router, "conversations")
