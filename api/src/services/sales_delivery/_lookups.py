from __future__ import annotations
import uuid
from sqlalchemy import func, select, text
from src.core.models.crm import Contact
from src.core.scope import Scope
from src.services._errors import NotFound


async def lock_number_kind(db, kind: str, org_id: uuid.UUID) -> None:
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"{kind}:{org_id}"}
    )


async def require_contact(scope: Scope, contact_id: uuid.UUID) -> Contact:
    contact = (
        await scope.db.execute(
            select(Contact).where(Contact.org_id == scope.organization_id, Contact.id == contact_id)
        )
    ).scalar_one_or_none()
    if contact is None:
        raise NotFound("contact not found")
    return contact


async def next_number(scope: Scope, model) -> int:
    await lock_number_kind(scope.db, model.__tablename__, scope.organization_id)
    current = (
        await scope.db.execute(
            select(func.coalesce(func.max(model.number), 0)).where(
                model.org_id == scope.organization_id
            )
        )
    ).scalar_one()
    return int(current) + 1
