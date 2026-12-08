import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.crm import ObjectAssociation
from src.routes._http import bind_scope, http_errors
from src.services.customer_relationships import associations as association_app

router = APIRouter(prefix="/associations", tags=["associations"])
_KEY_MAX = 60


def _serialize(association: ObjectAssociation) -> dict:
    return {
        "id": str(association.id),
        "object_key_a": association.object_key_a,
        "record_a": str(association.record_a),
        "object_key_b": association.object_key_b,
        "record_b": str(association.record_b),
        "association_type": association.association_type,
        "created_at": association.created_at.isoformat() if association.created_at else None,
    }


class AssociationCreate(BaseModel):
    object_key_a: str = Field(min_length=1, max_length=_KEY_MAX)
    record_a: uuid.UUID
    object_key_b: str = Field(min_length=1, max_length=_KEY_MAX)
    record_b: uuid.UUID
    association_type: str = Field(default="related", min_length=1, max_length=_KEY_MAX)


@router.post("", status_code=201)
async def create_association(
    body: AssociationCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        association = await association_app(bind_scope(db, org)).create(
            object_key_a=body.object_key_a,
            record_a=body.record_a,
            object_key_b=body.object_key_b,
            record_b=body.record_b,
            association_type=body.association_type,
        )
    return _serialize(association)


@router.get("")
async def list_associations(
    object_key: str = Query(..., min_length=1, max_length=_KEY_MAX),
    record_id: uuid.UUID = Query(...),
    association_type: str | None = Query(default=None, max_length=_KEY_MAX),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    rows = await association_app(bind_scope(db, org)).list(
        object_key=object_key, record_id=record_id, association_type=association_type
    )
    return [_serialize(row) for row in rows]


@router.get("/objectKey/{key}")
async def associations_for_object_key(
    key: str, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    rows = await association_app(bind_scope(db, org)).rollup(key)
    return {
        "object_key": key,
        "association_types": [
            {"association_type": association_type, "count": count}
            for association_type, count in rows
        ],
    }


@router.delete("/{association_id}", status_code=204)
async def delete_association(
    association_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await association_app(bind_scope(db, org)).delete(association_id)


from src.core.permissions import enforce_module

enforce_module(router, "contacts")
