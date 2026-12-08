from __future__ import annotations
import uuid
from typing import Any
from src.core.models.lean_fsm import PRICE_BOOK_KINDS, PriceBookItem
from src.core.scope import Scope
from src.services._errors import InvalidInput, NotFound


class PriceBookWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(self, active: bool | None = None) -> list[PriceBookItem]:
        statement = self.scope.select(PriceBookItem)
        if active is not None:
            statement = statement.where(PriceBookItem.active == active)
        return list((await self.db.execute(statement.order_by(PriceBookItem.name))).scalars().all())

    async def get(self, item_id: uuid.UUID) -> PriceBookItem:
        item = (
            await self.db.execute(
                self.scope.select(PriceBookItem).where(PriceBookItem.id == item_id)
            )
        ).scalar_one_or_none()
        if item is None:
            raise NotFound("price book item not found")
        return item

    async def create(self, data: dict[str, Any]) -> PriceBookItem:
        kind = data.get("kind", "service")
        if kind not in PRICE_BOOK_KINDS:
            raise InvalidInput("invalid kind")
        item = PriceBookItem(
            org_id=self.scope.organization_id,
            name=data["name"],
            description=data.get("description"),
            kind=kind,
            unit=data.get("unit", "each"),
            unit_price_cents=data.get("unit_price_cents", 0),
            currency=data.get("currency", "usd"),
            tax_rate_bp=data.get("tax_rate_bp", 0),
            active=data.get("active", True),
        )
        self.db.add(item)
        await self.db.flush()
        return item

    async def update(self, item_id: uuid.UUID, data: dict[str, Any]) -> PriceBookItem:
        item = await self.get(item_id)
        if "kind" in data and data["kind"] not in PRICE_BOOK_KINDS:
            raise InvalidInput("invalid kind")
        for key, value in data.items():
            setattr(item, key, value)
        await self.db.flush()
        return item

    async def delete(self, item_id: uuid.UUID) -> None:
        item = await self.get(item_id)
        await self.db.delete(item)
        await self.db.flush()
