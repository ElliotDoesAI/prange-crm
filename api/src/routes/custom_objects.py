import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.crm import CustomObject, CustomObjectRecord
from src.routes._http import bind_scope, http_errors
from src.services.customer_relationships import custom_objects as custom_object_app

router = APIRouter(prefix="/custom-objects", tags=["custom-objects"])


class ObjectField(BaseModel):
    key: str = Field(min_length=1, max_length=60)
    label: str = Field(min_length=1, max_length=120)
    field_type: str = "TEXT"
    required: bool = False
    unique: bool = False
    options: list | None = None
    position: int = 0


class CustomObjectCreate(BaseModel):
    key: str = Field(min_length=1, max_length=60)
    name: str = Field(min_length=1, max_length=120)
    plural_name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=60)
    primary_field: str | None = None
    fields: list[ObjectField] = Field(default_factory=list)


class CustomObjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    plural_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    icon: str | None = Field(default=None, max_length=60)
    primary_field: str | None = None
    fields: list[ObjectField] | None = None


class RecordCreate(BaseModel):
    data: dict = Field(default_factory=dict)
    contact_id: uuid.UUID | None = None


class RecordUpdate(BaseModel):
    data: dict | None = None
    contact_id: uuid.UUID | None = None


def _serialize_object(custom_object: CustomObject) -> dict:
    return {
        "id": str(custom_object.id),
        "key": custom_object.key,
        "name": custom_object.name,
        "plural_name": custom_object.plural_name,
        "description": custom_object.description,
        "icon": custom_object.icon,
        "primary_field": custom_object.primary_field,
        "fields": custom_object.fields or [],
        "created_at": custom_object.created_at.isoformat() if custom_object.created_at else None,
        "updated_at": custom_object.updated_at.isoformat() if custom_object.updated_at else None,
    }


def _serialize_record(record: CustomObjectRecord) -> dict:
    return {
        "id": str(record.id),
        "object_id": str(record.object_id),
        "contact_id": str(record.contact_id) if record.contact_id else None,
        "data": record.data or {},
        "created_at": record.created_at.isoformat() if record.created_at else None,
        "updated_at": record.updated_at.isoformat() if record.updated_at else None,
    }


@router.get("")
async def list_custom_objects(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    objects = await custom_object_app(bind_scope(db, org)).list_objects()
    return [_serialize_object(custom_object) for custom_object in objects]


@router.post("", status_code=201)
async def create_custom_object(
    body: CustomObjectCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    values = body.model_dump()
    values["fields"] = [field.model_dump() for field in body.fields]
    with http_errors():
        custom_object = await custom_object_app(bind_scope(db, org)).create_object(values)
    return _serialize_object(custom_object)


@router.patch("/{object_id}")
async def update_custom_object(
    object_id: uuid.UUID,
    body: CustomObjectUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    values = body.model_dump()
    if body.fields is not None:
        values["fields"] = [field.model_dump() for field in body.fields]
    with http_errors():
        custom_object = await custom_object_app(bind_scope(db, org)).update_object(
            object_id=object_id, values=values, fields_set=body.model_fields_set
        )
    return _serialize_object(custom_object)


@router.delete("/{object_id}", status_code=204)
async def delete_custom_object(
    object_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await custom_object_app(bind_scope(db, org)).delete_object(object_id)


@router.get("/{object_id}/records")
async def list_records(
    object_id: uuid.UUID,
    contact_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None, description="free-text over record data values"),
    filters: str | None = Query(
        default=None,
        description='JSON list of {field,op,value} over the data JSONB, e.g. [{"field":"plate","op":"eq","value":"ABC"}]',
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    with http_errors():
        records = await custom_object_app(bind_scope(db, org)).list_records(
            object_id=object_id,
            contact_id=contact_id,
            q=q,
            filters=filters,
            limit=limit,
            offset=offset,
        )
    return [_serialize_record(record) for record in records]


@router.post("/{object_id}/records", status_code=201)
async def create_record(
    object_id: uuid.UUID,
    body: RecordCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        record = await custom_object_app(bind_scope(db, org)).create_record(
            object_id=object_id, data=body.data, contact_id=body.contact_id
        )
    return _serialize_record(record)


@router.patch("/{object_id}/records/{record_id}")
async def update_record(
    object_id: uuid.UUID,
    record_id: uuid.UUID,
    body: RecordUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        record = await custom_object_app(bind_scope(db, org)).update_record(
            object_id=object_id,
            record_id=record_id,
            values=body.model_dump(),
            fields_set=body.model_fields_set,
        )
    return _serialize_record(record)


@router.delete("/{object_id}/records/{record_id}", status_code=204)
async def delete_record(
    object_id: uuid.UUID,
    record_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await custom_object_app(bind_scope(db, org)).delete_record(
            object_id=object_id, record_id=record_id
        )


from src.core.permissions import enforce_client_wall, enforce_module

enforce_module(router, "settings")
enforce_client_wall(router)
