from __future__ import annotations
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from src.core.models.crm import Tag
from src.core.scope import Scope


async def ensure_tag(scope: Scope, name: str) -> Tag:
    existing = await _find(scope, name)
    if existing is not None:
        return existing
    tag = Tag(org_id=scope.organization_id, name=name)
    try:
        async with scope.db.begin_nested():
            scope.db.add(tag)
            await scope.db.flush()
    except IntegrityError:
        won = await _find(scope, name)
        if won is None:
            raise
        return won
    return tag


async def _find(scope: Scope, name: str) -> Tag | None:
    return (
        await scope.db.execute(
            select(Tag).where(Tag.org_id == scope.organization_id, Tag.name == name)
        )
    ).scalar_one_or_none()
