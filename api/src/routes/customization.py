import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.crm import CustomField, CustomFieldFolder, CustomValue, Tag
from src.routes._http import bind_scope, http_errors
from src.services.customer_relationships import customization as customization_app

router = APIRouter(tags=["customization"])


class TagCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    color: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=2000)


class TagUpdate(BaseModel):
    color: str | None = Field(default=None, max_length=20)
    description: str | None = Field(default=None, max_length=2000)


class TagAdd(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class CustomFieldCreate(BaseModel):
    key: str = Field(min_length=1, max_length=100)
    label: str = Field(min_length=1, max_length=255)
    field_type: str = Field(default="TEXT", max_length=30)
    entity: str = Field(default="contact", max_length=20)
    options: list | None = None
    folder_id: uuid.UUID | None = None
    position: int = 0


class CustomFieldUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=255)
    options: list | None = None
    position: int | None = None
    folder_id: uuid.UUID | None = None
    key: str | None = None
    field_type: str | None = None


class CustomFieldFolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    entity: str = Field(default="contact", max_length=20)
    parent_id: uuid.UUID | None = None
    position: int = 0


class CustomFieldFolderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    parent_id: uuid.UUID | None = None
    position: int | None = None


class CustomFieldBulkDelete(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1)


class CustomValueUpsert(BaseModel):
    value: str = ""
    folder: str | None = Field(default=None, max_length=120)
    name: str | None = Field(default=None, max_length=160)


def _serialize_tag(tag: Tag, description: str | None) -> dict:
    return {
        "id": str(tag.id),
        "name": tag.name,
        "color": tag.color,
        "description": description,
        "created_at": tag.created_at.isoformat() if tag.created_at else None,
    }


@router.get("/tags")
async def list_tags(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    rows = await customization_app(bind_scope(db, org)).list_tags()
    return [_serialize_tag(tag, description) for tag, description in rows]


@router.get("/tags/inventory")
async def tags_inventory(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    return await customization_app(bind_scope(db, org)).tag_inventory()


@router.post("/tags", status_code=201)
async def create_tag(
    body: TagCreate, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        tag, description = await customization_app(bind_scope(db, org)).create_tag(
            name=body.name, color=body.color, description=body.description
        )
    return _serialize_tag(tag, description)


@router.put("/tags/{tag_id}")
async def update_tag(
    tag_id: uuid.UUID,
    body: TagUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        tag, description = await customization_app(bind_scope(db, org)).update_tag(
            tag_id=tag_id,
            color=body.color,
            description=body.description,
            fields_set=body.model_fields_set,
        )
    return _serialize_tag(tag, description)


@router.delete("/tags/{tag_id}", status_code=204)
async def delete_tag(
    tag_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await customization_app(bind_scope(db, org)).delete_tag(tag_id)


@router.post("/contacts/{contact_id}/tags")
async def add_contact_tag(
    contact_id: uuid.UUID,
    body: TagAdd,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        contact = await customization_app(bind_scope(db, org)).add_contact_tag(
            contact_id=contact_id, name=body.name
        )
    return {"id": str(contact.id), "tags": contact.tags or []}


@router.delete("/contacts/{contact_id}/tags/{name}")
async def remove_contact_tag(
    contact_id: uuid.UUID,
    name: str,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        contact = await customization_app(bind_scope(db, org)).remove_contact_tag(
            contact_id=contact_id, name=name
        )
    return {"id": str(contact.id), "tags": contact.tags or []}


def _serialize_folder(folder: CustomFieldFolder) -> dict:
    return {
        "id": str(folder.id),
        "name": folder.name,
        "entity": folder.entity,
        "parent_id": str(folder.parent_id) if folder.parent_id else None,
        "position": folder.position,
        "created_at": folder.created_at.isoformat() if folder.created_at else None,
    }


@router.get("/custom-field-folders")
async def list_custom_field_folders(
    entity: str | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    folders = await customization_app(bind_scope(db, org)).list_folders(entity)
    return [_serialize_folder(folder) for folder in folders]


@router.post("/custom-field-folders", status_code=201)
async def create_custom_field_folder(
    body: CustomFieldFolderCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        folder = await customization_app(bind_scope(db, org)).create_folder(body.model_dump())
    return _serialize_folder(folder)


@router.patch("/custom-field-folders/{folder_id}")
async def update_custom_field_folder(
    folder_id: uuid.UUID,
    body: CustomFieldFolderUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        folder = await customization_app(bind_scope(db, org)).update_folder(
            folder_id=folder_id, values=body.model_dump(), fields_set=body.model_fields_set
        )
    return _serialize_folder(folder)


@router.delete("/custom-field-folders/{folder_id}", status_code=204)
async def delete_custom_field_folder(
    folder_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await customization_app(bind_scope(db, org)).delete_folder(folder_id)


def _serialize_field(field: CustomField) -> dict:
    return {
        "id": str(field.id),
        "key": field.key,
        "label": field.label,
        "field_type": field.field_type,
        "entity": field.entity,
        "options": field.options,
        "folder_id": str(field.folder_id) if field.folder_id else None,
        "position": field.position,
        "created_at": field.created_at.isoformat() if field.created_at else None,
    }


@router.get("/custom-fields")
async def list_custom_fields(
    entity: str | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    fields = await customization_app(bind_scope(db, org)).list_fields(entity)
    return [_serialize_field(field) for field in fields]


@router.post("/custom-fields", status_code=201)
async def create_custom_field(
    body: CustomFieldCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        field = await customization_app(bind_scope(db, org)).create_field(body.model_dump())
    return _serialize_field(field)


@router.patch("/custom-fields/{field_id}")
async def update_custom_field(
    field_id: uuid.UUID,
    body: CustomFieldUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        field = await customization_app(bind_scope(db, org)).update_field(
            field_id=field_id, values=body.model_dump(), fields_set=body.model_fields_set
        )
    return _serialize_field(field)


@router.delete("/custom-fields/{field_id}", status_code=204)
async def delete_custom_field(
    field_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await customization_app(bind_scope(db, org)).delete_field(field_id)


@router.post("/custom-fields/bulk-delete")
async def bulk_delete_custom_fields(
    body: CustomFieldBulkDelete,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    deleted = await customization_app(bind_scope(db, org)).bulk_delete_fields(body.ids)
    return {"deleted": deleted}


@router.put("/contacts/{contact_id}/custom/{key}")
async def set_contact_custom_value(
    contact_id: uuid.UUID,
    key: str,
    body: dict,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        contact = await customization_app(bind_scope(db, org)).set_contact_custom_value(
            contact_id=contact_id, key=key, value=body.get("value")
        )
    return {"id": str(contact.id), "custom": contact.custom or {}}


def _serialize_cv(value: CustomValue) -> dict:
    return {
        "id": str(value.id),
        "key": value.key,
        "name": value.name or value.key,
        "value": value.value,
        "folder": value.folder,
        "token": "{{custom_values." + value.key + "}}",
        "created_at": value.created_at.isoformat() if value.created_at else None,
        "updated_at": value.updated_at.isoformat() if value.updated_at else None,
    }


@router.get("/custom-values")
async def list_custom_values(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[dict]:
    values = await customization_app(bind_scope(db, org)).list_custom_values()
    return [_serialize_cv(value) for value in values]


@router.put("/custom-values/{key}")
async def upsert_custom_value(
    key: str,
    body: CustomValueUpsert,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        value = await customization_app(bind_scope(db, org)).upsert_custom_value(
            key=key,
            value=body.value,
            folder=body.folder,
            name=body.name,
            fields_set=body.model_fields_set,
        )
    return _serialize_cv(value)


@router.delete("/custom-values/{key}", status_code=204)
async def delete_custom_value(
    key: str, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> None:
    with http_errors():
        await customization_app(bind_scope(db, org)).delete_custom_value(key)


from src.core.permissions import enforce_module

enforce_module(router, "settings")
