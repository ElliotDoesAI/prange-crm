from __future__ import annotations
import re
import uuid
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from src.core.models.crm import Contact, CustomField, CustomFieldFolder, CustomValue, Tag
from src.core.permissions import audit
from src.core.scope import Scope
from src.services import tag_inventory
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.customer_relationships._tags import ensure_tag
from src.services.timeline import record

CUSTOM_FIELD_TYPES: frozenset[str] = frozenset(
    {
        "TEXT",
        "LARGE_TEXT",
        "SINGLE_OPTIONS",
        "MULTIPLE_OPTIONS",
        "RADIO",
        "DATE",
        "MONETARY",
        "NUMERICAL",
        "PHONE",
        "CHECKBOX",
        "FILE_UPLOAD",
        "text",
        "number",
        "date",
        "select",
        "boolean",
    }
)
_KEY_RE = re.compile("^[a-z][a-z0-9_]{0,99}$")


class CustomizationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    def _validate_key(self, key: str) -> None:
        if not _KEY_RE.match(key):
            raise InvalidInput("key must be lowercase snake_case matching ^[a-z][a-z0-9_]{0,99}$")

    async def _contact(self, contact_id: uuid.UUID) -> Contact:
        contact = (
            await self.db.execute(self.scope.select(Contact).where(Contact.id == contact_id))
        ).scalar_one_or_none()
        if contact is None:
            raise NotFound("Contact not found")
        return contact

    async def _folder(self, folder_id: uuid.UUID) -> CustomFieldFolder:
        folder = (
            await self.db.execute(
                select(CustomFieldFolder).where(
                    CustomFieldFolder.id == folder_id,
                    CustomFieldFolder.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if folder is None:
            raise NotFound("Custom field folder not found")
        return folder

    async def list_tags(self) -> list[tuple[Tag, str | None]]:
        tags = list(
            (
                await self.db.execute(
                    select(Tag).where(Tag.org_id == self.scope.organization_id).order_by(Tag.name)
                )
            )
            .scalars()
            .all()
        )
        descriptions = await tag_inventory.saved_descriptions(self.db, self.scope.organization_id)
        return [(tag, descriptions.get(tag.name)) for tag in tags]

    async def tag_inventory(self) -> dict:
        return await tag_inventory.build_inventory(self.db, self.scope.organization_id)

    async def create_tag(
        self, *, name: str, color: str | None, description: str | None
    ) -> tuple[Tag, str | None]:
        tag = Tag(org_id=self.scope.organization_id, name=name, color=color)
        self.db.add(tag)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("Tag already exists") from exc
        saved_description = None
        if description is not None:
            saved_description = description.strip() or None
            await self.db.execute(
                text("UPDATE crm.tags SET description = :d WHERE id = :id AND org_id = :org"),
                {"d": saved_description, "id": str(tag.id), "org": str(self.scope.organization_id)},
            )
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="tag_created",
            impersonated=self.scope.impersonating,
            target_type="tag",
            target_id=str(tag.id),
            meta={"name": tag.name},
        )
        return (tag, saved_description)

    async def update_tag(
        self, *, tag_id: uuid.UUID, color: str | None, description: str | None, fields_set: set[str]
    ) -> tuple[Tag, str | None]:
        tag = (
            await self.db.execute(
                select(Tag).where(Tag.id == tag_id, Tag.org_id == self.scope.organization_id)
            )
        ).scalar_one_or_none()
        if tag is None:
            raise NotFound("Tag not found")
        if "color" in fields_set:
            tag.color = color
        saved_description = None
        if "description" in fields_set:
            saved_description = (description or "").strip() or None
            await self.db.execute(
                text("UPDATE crm.tags SET description = :d WHERE id = :id AND org_id = :org"),
                {"d": saved_description, "id": str(tag.id), "org": str(self.scope.organization_id)},
            )
        else:
            saved_description = (
                await self.db.execute(
                    text("SELECT description FROM crm.tags WHERE id = :id AND org_id = :org"),
                    {"id": str(tag.id), "org": str(self.scope.organization_id)},
                )
            ).scalar_one_or_none()
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="tag_updated",
            impersonated=self.scope.impersonating,
            target_type="tag",
            target_id=str(tag.id),
            meta={"name": tag.name},
        )
        return (tag, saved_description)

    async def delete_tag(self, tag_id: uuid.UUID) -> None:
        tag = (
            await self.db.execute(
                select(Tag).where(Tag.id == tag_id, Tag.org_id == self.scope.organization_id)
            )
        ).scalar_one_or_none()
        if tag is None:
            raise NotFound("Tag not found")
        tag_name = tag.name
        await self.db.delete(tag)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="tag_deleted",
            impersonated=self.scope.impersonating,
            target_type="tag",
            target_id=str(tag_id),
            meta={"name": tag_name},
        )

    async def add_contact_tag(self, *, contact_id: uuid.UUID, name: str) -> Contact:
        contact = await self._contact(contact_id)
        await ensure_tag(self.scope, name)
        existing = contact.tags or []
        if name not in existing:
            contact.tags = [*existing, name]
            await self.db.flush()
            await record(
                self.db,
                org_id=self.scope.organization_id,
                contact_id=contact.id,
                kind="tag_added",
                body=name,
                actor=self.scope.actor,
                meta={"tag": name},
            )
        return contact

    async def remove_contact_tag(self, *, contact_id: uuid.UUID, name: str) -> Contact:
        contact = await self._contact(contact_id)
        existing = contact.tags or []
        if name in existing:
            contact.tags = [tag for tag in existing if tag != name]
            await self.db.flush()
            await record(
                self.db,
                org_id=self.scope.organization_id,
                contact_id=contact.id,
                kind="tag_removed",
                body=name,
                actor=self.scope.actor,
                meta={"tag": name},
            )
        return contact

    async def list_folders(self, entity: str | None) -> list[CustomFieldFolder]:
        statement = select(CustomFieldFolder).where(
            CustomFieldFolder.org_id == self.scope.organization_id
        )
        if entity is not None:
            statement = statement.where(CustomFieldFolder.entity == entity)
        statement = statement.order_by(CustomFieldFolder.position, CustomFieldFolder.name)
        return list((await self.db.execute(statement)).scalars().all())

    async def create_folder(self, values: dict[str, Any]) -> CustomFieldFolder:
        parent_id = values.get("parent_id")
        if parent_id is not None:
            await self._folder(parent_id)
        folder = CustomFieldFolder(org_id=self.scope.organization_id, **values)
        self.db.add(folder)
        await self.db.flush()
        return folder

    async def update_folder(
        self, *, folder_id: uuid.UUID, values: dict[str, Any], fields_set: set[str]
    ) -> CustomFieldFolder:
        folder = await self._folder(folder_id)
        if "name" in fields_set and values.get("name") is not None:
            folder.name = values["name"]
        if "parent_id" in fields_set:
            parent_id = values.get("parent_id")
            if parent_id is not None:
                if parent_id == folder_id:
                    raise InvalidInput("folder cannot parent itself")
                await self._folder(parent_id)
            folder.parent_id = parent_id
        if "position" in fields_set and values.get("position") is not None:
            folder.position = values["position"]
        await self.db.flush()
        return folder

    async def delete_folder(self, folder_id: uuid.UUID) -> None:
        folder = await self._folder(folder_id)
        await self.db.delete(folder)
        await self.db.flush()

    async def list_fields(self, entity: str | None) -> list[CustomField]:
        statement = select(CustomField).where(CustomField.org_id == self.scope.organization_id)
        if entity is not None:
            statement = statement.where(CustomField.entity == entity)
        statement = statement.order_by(CustomField.position, CustomField.key)
        return list((await self.db.execute(statement)).scalars().all())

    async def create_field(self, values: dict[str, Any]) -> CustomField:
        self._validate_key(values["key"])
        if values["field_type"] not in CUSTOM_FIELD_TYPES:
            raise InvalidInput(f"unknown field_type: {values['field_type']}")
        if values.get("folder_id") is not None:
            await self._folder(values["folder_id"])
        field = CustomField(org_id=self.scope.organization_id, **values)
        self.db.add(field)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("Custom field key already exists") from exc
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_field_created",
            impersonated=self.scope.impersonating,
            target_type="custom_field",
            target_id=str(field.id),
            meta={"key": field.key, "field_type": field.field_type},
        )
        return field

    async def update_field(
        self, *, field_id: uuid.UUID, values: dict[str, Any], fields_set: set[str]
    ) -> CustomField:
        if values.get("key") is not None or values.get("field_type") is not None:
            raise InvalidInput("key and field_type are immutable")
        field = (
            await self.db.execute(
                select(CustomField).where(
                    CustomField.id == field_id, CustomField.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if field is None:
            raise NotFound("Custom field not found")
        if "label" in fields_set and values.get("label") is not None:
            field.label = values["label"]
        if "options" in fields_set:
            field.options = values.get("options")
        if "position" in fields_set and values.get("position") is not None:
            field.position = values["position"]
        if "folder_id" in fields_set:
            folder_id = values.get("folder_id")
            if folder_id is not None:
                await self._folder(folder_id)
            field.folder_id = folder_id
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_field_updated",
            impersonated=self.scope.impersonating,
            target_type="custom_field",
            target_id=str(field.id),
            meta={"key": field.key},
        )
        return field

    async def delete_field(self, field_id: uuid.UUID) -> None:
        field = (
            await self.db.execute(
                select(CustomField).where(
                    CustomField.id == field_id, CustomField.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if field is None:
            raise NotFound("Custom field not found")
        field_key = field.key
        await self.db.delete(field)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_field_deleted",
            impersonated=self.scope.impersonating,
            target_type="custom_field",
            target_id=str(field_id),
            meta={"key": field_key},
        )

    async def bulk_delete_fields(self, ids: list[uuid.UUID]) -> int:
        fields = list(
            (
                await self.db.execute(
                    select(CustomField).where(
                        CustomField.id.in_(ids), CustomField.org_id == self.scope.organization_id
                    )
                )
            )
            .scalars()
            .all()
        )
        deleted_ids = [str(field.id) for field in fields]
        for field in fields:
            await self.db.delete(field)
        await self.db.flush()
        if deleted_ids:
            await audit(
                self.db,
                org_id=self.scope.organization_id,
                actor_user_id=self.scope.user_id,
                action="custom_field_deleted",
                impersonated=self.scope.impersonating,
                target_type="custom_field",
                meta={"count": len(deleted_ids), "ids": deleted_ids[:50]},
            )
        return len(fields)

    async def set_contact_custom_value(
        self, *, contact_id: uuid.UUID, key: str, value: Any
    ) -> Contact:
        contact = await self._contact(contact_id)
        field = (
            await self.db.execute(
                select(CustomField).where(
                    CustomField.org_id == self.scope.organization_id, CustomField.key == key
                )
            )
        ).scalar_one_or_none()
        if field is None:
            raise NotFound("Custom field not found")
        existing = contact.custom or {}
        is_new = key not in existing
        old_value = existing.get(key)
        contact.custom = {**existing, key: value}
        await self.db.flush()
        await record(
            self.db,
            org_id=self.scope.organization_id,
            contact_id=contact.id,
            kind="field_changed",
            body=key,
            actor=self.scope.actor,
            meta={"field_key": key, "old_value": old_value, "new_value": value},
        )
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_value_created" if is_new else "custom_value_updated",
            impersonated=self.scope.impersonating,
            target_type="contact",
            target_id=str(contact.id),
            meta={"key": key},
        )
        return contact

    async def list_custom_values(self) -> list[CustomValue]:
        return list(
            (
                await self.db.execute(
                    select(CustomValue)
                    .where(CustomValue.org_id == self.scope.organization_id)
                    .order_by(CustomValue.folder.nulls_first(), CustomValue.key)
                )
            )
            .scalars()
            .all()
        )

    async def upsert_custom_value(
        self, *, key: str, value: str, folder: str | None, name: str | None, fields_set: set[str]
    ) -> CustomValue:
        self._validate_key(key)
        custom_value = (
            await self.db.execute(
                select(CustomValue).where(
                    CustomValue.org_id == self.scope.organization_id, CustomValue.key == key
                )
            )
        ).scalar_one_or_none()
        is_new = custom_value is None
        if custom_value is None:
            custom_value = CustomValue(
                org_id=self.scope.organization_id, key=key, value=value, folder=folder, name=name
            )
            self.db.add(custom_value)
        else:
            custom_value.value = value
            if "folder" in fields_set:
                custom_value.folder = folder
            if "name" in fields_set:
                custom_value.name = name
        await self.db.flush()
        await self.db.refresh(custom_value)
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_value_created" if is_new else "custom_value_updated",
            impersonated=self.scope.impersonating,
            target_type="custom_value",
            target_id=str(custom_value.id),
            meta={"key": custom_value.key},
        )
        return custom_value

    async def delete_custom_value(self, key: str) -> None:
        custom_value = (
            await self.db.execute(
                select(CustomValue).where(
                    CustomValue.org_id == self.scope.organization_id, CustomValue.key == key
                )
            )
        ).scalar_one_or_none()
        if custom_value is None:
            raise NotFound("Custom value not found")
        custom_value_id = custom_value.id
        await self.db.delete(custom_value)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="custom_value_deleted",
            impersonated=self.scope.impersonating,
            target_type="custom_value",
            target_id=str(custom_value_id),
            meta={"key": key},
        )
