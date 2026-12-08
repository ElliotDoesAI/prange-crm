from __future__ import annotations
import uuid
from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from src.core.models.crm import ObjectAssociation
from src.core.scope import Scope
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.customer_relationships._references import (
    is_visible,
    pair_reachable,
    require_visible,
)

_KEY_MAX = 60


def _both_ends_reachable(scope: Scope) -> ColumnElement:
    return and_(
        pair_reachable(scope, ObjectAssociation.object_key_a, ObjectAssociation.record_a),
        pair_reachable(scope, ObjectAssociation.object_key_b, ObjectAssociation.record_b),
    )


class AssociationWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def record(
        self,
        *,
        object_key_a: str,
        record_a: uuid.UUID,
        object_key_b: str,
        record_b: uuid.UUID,
        association_type: str = "related",
    ) -> ObjectAssociation:
        existing = (
            await self.db.execute(
                select(ObjectAssociation).where(
                    ObjectAssociation.org_id == self.scope.organization_id,
                    ObjectAssociation.object_key_a == object_key_a,
                    ObjectAssociation.record_a == record_a,
                    ObjectAssociation.object_key_b == object_key_b,
                    ObjectAssociation.record_b == record_b,
                    ObjectAssociation.association_type == association_type,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        association = ObjectAssociation(
            org_id=self.scope.organization_id,
            object_key_a=object_key_a[:_KEY_MAX],
            record_a=record_a,
            object_key_b=object_key_b[:_KEY_MAX],
            record_b=record_b,
            association_type=(association_type or "related")[:_KEY_MAX],
        )
        self.db.add(association)
        await self.db.flush()
        return association

    async def create(
        self,
        *,
        object_key_a: str,
        record_a: uuid.UUID,
        object_key_b: str,
        record_b: uuid.UUID,
        association_type: str,
    ) -> ObjectAssociation:
        if record_a == record_b and object_key_a == object_key_b:
            raise InvalidInput("cannot associate a record with itself")
        await require_visible(self.scope, object_key_a, record_a)
        await require_visible(self.scope, object_key_b, record_b)
        try:
            return await self.record(
                object_key_a=object_key_a,
                record_a=record_a,
                object_key_b=object_key_b,
                record_b=record_b,
                association_type=association_type,
            )
        except IntegrityError as exc:
            raise Conflict("association already exists") from exc

    async def list(
        self, *, object_key: str, record_id: uuid.UUID, association_type: str | None
    ) -> list[ObjectAssociation]:
        if not await is_visible(self.scope, object_key, record_id):
            return []
        side_a = (ObjectAssociation.object_key_a == object_key) & (
            ObjectAssociation.record_a == record_id
        )
        side_b = (ObjectAssociation.object_key_b == object_key) & (
            ObjectAssociation.record_b == record_id
        )
        statement = select(ObjectAssociation).where(
            ObjectAssociation.org_id == self.scope.organization_id,
            or_(side_a, side_b),
            _both_ends_reachable(self.scope),
        )
        if association_type:
            statement = statement.where(ObjectAssociation.association_type == association_type)
        statement = statement.order_by(ObjectAssociation.created_at.desc())
        return list((await self.db.execute(statement)).scalars().all())

    async def rollup(self, key: str) -> list[tuple[str, int]]:
        counts: dict[str, int] = {}
        for key_column in (ObjectAssociation.object_key_a, ObjectAssociation.object_key_b):
            rows = (
                await self.db.execute(
                    select(ObjectAssociation.association_type, func.count())
                    .where(
                        ObjectAssociation.org_id == self.scope.organization_id,
                        key_column == key,
                        _both_ends_reachable(self.scope),
                    )
                    .group_by(ObjectAssociation.association_type)
                )
            ).all()
            for association_type, count in rows:
                counts[association_type] = counts.get(association_type, 0) + int(count)
        return sorted(counts.items())

    async def delete(self, association_id: uuid.UUID) -> None:
        association = (
            await self.db.execute(
                select(ObjectAssociation).where(
                    ObjectAssociation.id == association_id,
                    ObjectAssociation.org_id == self.scope.organization_id,
                )
            )
        ).scalar_one_or_none()
        if association is None:
            raise NotFound("association not found")
        for object_key, record_id in (
            (association.object_key_a, association.record_a),
            (association.object_key_b, association.record_b),
        ):
            if not await is_visible(self.scope, object_key, record_id):
                raise NotFound("association not found")
        await self.db.delete(association)
        await self.db.flush()
