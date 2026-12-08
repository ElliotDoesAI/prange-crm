import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import (
    CurrentUser,
    OrgContext,
    get_current_org,
    get_current_user,
    get_db_user_scoped,
)
from src.routes._http import bind_scope, http_errors
from src.services.administration import snapshot_apply as snapshot_apply_app
from src.services.administration import snapshots as snapshots_app

router = APIRouter(prefix="/snapshots", tags=["snapshots"])


class SnapshotCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class SnapshotOut(BaseModel):
    id: uuid.UUID
    org_id: uuid.UUID
    name: str
    created_at: datetime
    schema_version: int = 1
    counts: dict


class SnapshotApply(BaseModel):
    target_org_id: uuid.UUID
    strategies: dict[str, str] = Field(default_factory=dict)
    default_strategy: str = Field(default="skip", pattern="^(override|skip)$")


@router.post("", response_model=SnapshotOut, status_code=status.HTTP_201_CREATED)
async def create_snapshot(
    body: SnapshotCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> SnapshotOut:
    with http_errors():
        created = await snapshots_app(bind_scope(db, org)).create(body.name)
        return SnapshotOut.model_validate(created)


@router.get("", response_model=list[SnapshotOut])
async def list_snapshots(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[SnapshotOut]:
    with http_errors():
        rows = await snapshots_app(bind_scope(db, org)).list()
    return [SnapshotOut.model_validate(row) for row in rows]


@router.delete("/{snapshot_id}")
async def delete_snapshot(
    snapshot_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await snapshots_app(bind_scope(db, org)).delete(snapshot_id)


@router.post("/{snapshot_id}/apply")
async def apply_snapshot(
    snapshot_id: uuid.UUID,
    body: SnapshotApply,
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db_user_scoped),
) -> dict:
    with http_errors():
        return await snapshot_apply_app(db).apply(
            snapshot_id,
            user_id=user.user_id,
            target_org_id=body.target_org_id,
            strategies=body.strategies,
            default_strategy=body.default_strategy,
        )


from src.core.permissions import enforce_module

enforce_module(router, "snapshots")
