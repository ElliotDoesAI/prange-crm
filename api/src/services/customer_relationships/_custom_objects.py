from __future__ import annotations
import json
import re
import uuid
from typing import Any
from sqlalchemy import Numeric, Text, and_, select
from sqlalchemy.exc import IntegrityError
from src.core.models.crm import Contact, CustomObject, CustomObjectRecord
from src.core.scope import Scope
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.customer_relationships._references import linked_contact_visible, visible_records

_KEY_RE = re.compile("^[a-z][a-z0-9_]{0,59}$")
_OBJECT_FIELD_TYPES = frozenset(
    {"TEXT", "LARGE_TEXT", "NUMBER", "PHONE", "DATE", "MONETARY", "SINGLE_OPTIONS"}
)
_RECORD_FILTER_OPS = frozenset(
    {"eq", "neq", "contains", "not_contains", "exists", "not_exists", "gt", "lt", "gte", "lte"}
)
_NUM_RE = re.compile("^-?\\d+(\\.\\d+)?$")


def _validate_fields(fields: list[dict]) -> list[dict]:
    seen: set[str] = set()
    validated: list[dict] = []
    for field in fields:
        key = field["key"]
        if not _KEY_RE.match(key):
            raise InvalidInput(f"field key {key!r} must be snake_case ^[a-z][a-z0-9_]*$")
        if key in seen:
            raise InvalidInput(f"duplicate field key: {key}")
        seen.add(key)
        if field["field_type"] not in _OBJECT_FIELD_TYPES:
            raise InvalidInput(f"unknown field_type: {field['field_type']}")
        validated.append(
            {
                "key": key,
                "label": field["label"],
                "field_type": field["field_type"],
                "required": field.get("required", False),
                "unique": field.get("unique", False),
                "options": field.get("options"),
                "position": field.get("position", 0),
            }
        )
    return validated


def _record_filter_clause(field: str, operator: str, value: object):
    key = (field or "").strip()
    if not key or operator not in _RECORD_FILTER_OPS:
        return None
    column = CustomObjectRecord.data
    as_text = column[key].astext
    if operator == "exists":
        return column.has_key(key)
    if operator == "not_exists":
        return ~column.has_key(key)
    wanted = "" if value is None else str(value)
    if operator == "eq":
        return as_text == wanted
    if operator == "neq":
        return as_text.is_distinct_from(wanted)
    if operator == "contains":
        return as_text.ilike(f"%{wanted}%")
    if operator == "not_contains":
        return ~as_text.ilike(f"%{wanted}%")
    if operator in ("gt", "lt", "gte", "lte"):
        if not _NUM_RE.match(wanted):
            return None
        numeric = as_text.cast(Numeric)
        return {
            "gt": numeric > float(wanted),
            "lt": numeric < float(wanted),
            "gte": numeric >= float(wanted),
            "lte": numeric <= float(wanted),
        }[operator]
    return None


def _parse_record_filters(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError) as exc:
        raise InvalidInput("filters must be valid JSON") from exc
    if not isinstance(parsed, list):
        raise InvalidInput("filters must be a JSON list")
    clauses = []
    for item in parsed:
        if not isinstance(item, dict):
            continue
        clause = _record_filter_clause(
            item.get("field", ""), str(item.get("op", "")), item.get("value")
        )
        if clause is not None:
            clauses.append(clause)
    return clauses


class CustomObjectWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def _object(self, object_id: uuid.UUID) -> CustomObject:
        custom_object = (
            await self.db.execute(
                select(CustomObject).where(
                    CustomObject.id == object_id, CustomObject.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if custom_object is None:
            raise NotFound("custom object not found")
        return custom_object

    async def _record(self, *, object_id: uuid.UUID, record_id: uuid.UUID) -> CustomObjectRecord:
        custom_record = (
            await self.db.execute(
                select(CustomObjectRecord).where(
                    CustomObjectRecord.id == record_id,
                    CustomObjectRecord.object_id == object_id,
                    CustomObjectRecord.org_id == self.scope.organization_id,
                    linked_contact_visible(self.scope),
                )
            )
        ).scalar_one_or_none()
        if custom_record is None:
            raise NotFound("record not found")
        return custom_record

    async def _validate_contact(self, contact_id: uuid.UUID) -> None:
        contact = (
            await self.db.execute(
                visible_records(self.scope, Contact).where(Contact.id == contact_id)
            )
        ).scalar_one_or_none()
        if contact is None:
            raise NotFound("contact not found")

    def _check_required(self, custom_object: CustomObject, data: dict) -> None:
        for field in custom_object.fields or []:
            if field.get("required") and (not data.get(field["key"])):
                raise InvalidInput(f"missing required field: {field['key']}")

    async def list_objects(self) -> list[CustomObject]:
        return list(
            (
                await self.db.execute(
                    select(CustomObject)
                    .where(CustomObject.org_id == self.scope.organization_id)
                    .order_by(CustomObject.name)
                )
            )
            .scalars()
            .all()
        )

    async def create_object(self, values: dict[str, Any]) -> CustomObject:
        if not _KEY_RE.match(values["key"]):
            raise InvalidInput("key must be snake_case ^[a-z][a-z0-9_]{0,59}$")
        fields = _validate_fields(values.get("fields") or [])
        field_keys = {field["key"] for field in fields}
        primary_field = values.get("primary_field")
        if primary_field is not None and primary_field not in field_keys:
            raise InvalidInput("primary_field must be one of the field keys")
        custom_object = CustomObject(
            org_id=self.scope.organization_id,
            key=values["key"],
            name=values["name"],
            plural_name=values["plural_name"],
            description=values.get("description"),
            icon=values.get("icon"),
            primary_field=primary_field,
            fields=fields,
        )
        self.db.add(custom_object)
        try:
            await self.db.flush()
        except IntegrityError as exc:
            raise Conflict("custom object key already exists") from exc
        return custom_object

    async def update_object(
        self, *, object_id: uuid.UUID, values: dict[str, Any], fields_set: set[str]
    ) -> CustomObject:
        custom_object = await self._object(object_id)
        if "name" in fields_set and values.get("name") is not None:
            custom_object.name = values["name"]
        if "plural_name" in fields_set and values.get("plural_name") is not None:
            custom_object.plural_name = values["plural_name"]
        if "description" in fields_set:
            custom_object.description = values.get("description")
        if "icon" in fields_set:
            custom_object.icon = values.get("icon")
        if "fields" in fields_set and values.get("fields") is not None:
            custom_object.fields = _validate_fields(values["fields"])
        if "primary_field" in fields_set:
            primary_field = values.get("primary_field")
            if primary_field is not None:
                field_keys = {field["key"] for field in custom_object.fields or []}
                if primary_field not in field_keys:
                    raise InvalidInput("primary_field must be one of the field keys")
            custom_object.primary_field = primary_field
        await self.db.flush()
        await self.db.refresh(custom_object)
        return custom_object

    async def delete_object(self, object_id: uuid.UUID) -> None:
        custom_object = await self._object(object_id)
        await self.db.delete(custom_object)
        await self.db.flush()

    async def list_records(
        self,
        *,
        object_id: uuid.UUID,
        contact_id: uuid.UUID | None,
        q: str | None,
        filters: str | None,
        limit: int,
        offset: int,
    ) -> list[CustomObjectRecord]:
        await self._object(object_id)
        statement = select(CustomObjectRecord).where(
            CustomObjectRecord.org_id == self.scope.organization_id,
            CustomObjectRecord.object_id == object_id,
            linked_contact_visible(self.scope),
        )
        if contact_id is not None:
            statement = statement.where(CustomObjectRecord.contact_id == contact_id)
        if q:
            statement = statement.where(CustomObjectRecord.data.cast(Text).ilike(f"%{q}%"))
        clauses = _parse_record_filters(filters)
        if clauses:
            statement = statement.where(and_(*clauses))
        statement = (
            statement.order_by(CustomObjectRecord.created_at.desc()).limit(limit).offset(offset)
        )
        return list((await self.db.execute(statement)).scalars().all())

    async def create_record(
        self, *, object_id: uuid.UUID, data: dict, contact_id: uuid.UUID | None
    ) -> CustomObjectRecord:
        custom_object = await self._object(object_id)
        values = data or {}
        self._check_required(custom_object, values)
        if contact_id is not None:
            await self._validate_contact(contact_id)
        custom_record = CustomObjectRecord(
            org_id=self.scope.organization_id,
            object_id=object_id,
            contact_id=contact_id,
            data=values,
        )
        self.db.add(custom_record)
        await self.db.flush()
        return custom_record

    async def update_record(
        self,
        *,
        object_id: uuid.UUID,
        record_id: uuid.UUID,
        values: dict[str, Any],
        fields_set: set[str],
    ) -> CustomObjectRecord:
        custom_object = await self._object(object_id)
        custom_record = await self._record(object_id=object_id, record_id=record_id)
        if "data" in fields_set and values.get("data") is not None:
            merged = {**(custom_record.data or {}), **values["data"]}
            self._check_required(custom_object, merged)
            custom_record.data = merged
        if "contact_id" in fields_set:
            contact_id = values.get("contact_id")
            if contact_id is not None:
                await self._validate_contact(contact_id)
            custom_record.contact_id = contact_id
        await self.db.flush()
        await self.db.refresh(custom_record)
        return custom_record

    async def delete_record(self, *, object_id: uuid.UUID, record_id: uuid.UUID) -> None:
        custom_record = await self._record(object_id=object_id, record_id=record_id)
        await self.db.delete(custom_record)
        await self.db.flush()
