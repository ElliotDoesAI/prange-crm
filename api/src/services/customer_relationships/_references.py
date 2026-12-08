from __future__ import annotations
import uuid
from sqlalchemy import ColumnElement, Select, and_, literal, or_, select
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from src.core.models.crm import Contact, CustomObject, CustomObjectRecord, Opportunity
from src.core.scope import Scope
from src.services._errors import InvalidInput

_BUILT_IN = {"contact": Contact, "opportunity": Opportunity}


def _reachable(scope: Scope, object_key: str, record: ColumnElement) -> ColumnElement:
    legs = [_custom_record_exists(scope, object_key, record)]
    model = _BUILT_IN.get(object_key)
    if model is not None:
        legs.insert(0, _visible_record_exists(scope, model, record))
    return or_(*legs)


def pair_reachable(
    scope: Scope, key_column: ColumnElement, record_column: ColumnElement
) -> ColumnElement:
    legs = [
        and_(key_column == key, _visible_record_exists(scope, model, record_column))
        for key, model in _BUILT_IN.items()
    ]
    legs.append(_custom_record_exists(scope, key_column, record_column))
    return or_(*legs)


async def is_visible(scope: Scope, object_key: str, record_id: uuid.UUID) -> bool:
    """Return whether this viewer may reach one record under one object key."""
    identifier = literal(record_id, type_=PG_UUID(as_uuid=True))
    found = (
        await scope.db.execute(select(literal(1)).where(_reachable(scope, object_key, identifier)))
    ).scalar_one_or_none()
    return found is not None


async def require_visible(scope: Scope, object_key: str, record_id: uuid.UUID) -> None:
    if not await is_visible(scope, object_key, record_id):
        raise InvalidInput("unknown record reference")


def visible_records(scope: Scope, model) -> Select:
    return scope.restrict(select(model.id).where(model.org_id == scope.organization_id), model)


def linked_contact_visible(scope: Scope) -> ColumnElement:
    return or_(
        CustomObjectRecord.contact_id.is_(None),
        _visible_record_exists(scope, Contact, CustomObjectRecord.contact_id),
    )


def _visible_record_exists(scope: Scope, model, record: ColumnElement) -> ColumnElement:
    return (
        scope.restrict(
            select(literal(1)).where(model.id == record, model.org_id == scope.organization_id),
            model,
        )
        .exists()
        .correlate_except(model)
    )


def _custom_record_exists(
    scope: Scope, object_key: str | ColumnElement, record: ColumnElement
) -> ColumnElement:
    return (
        select(literal(1))
        .select_from(CustomObjectRecord)
        .join(CustomObject, CustomObject.id == CustomObjectRecord.object_id)
        .where(
            CustomObjectRecord.id == record,
            CustomObjectRecord.org_id == scope.organization_id,
            CustomObject.org_id == scope.organization_id,
            CustomObject.key == object_key,
            linked_contact_visible(scope),
        )
        .exists()
        .correlate_except(CustomObjectRecord, CustomObject)
    )
