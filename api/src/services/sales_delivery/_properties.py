from __future__ import annotations
import uuid
from dataclasses import dataclass
from typing import Any
from sqlalchemy import select
from src.core.models.beachhead import MEASUREMENT_SOURCES, Property
from src.core.models.crm import Contact
from src.core.scope import Scope
from src.services import instant_quote as instant_quote_service
from src.services._errors import Conflict, InvalidInput, NotFound
from src.services.property_measure import measure_polygon


@dataclass(frozen=True, slots=True)
class PropertyMeasurement:
    property: Property
    measurement: dict[str, Any]


@dataclass(frozen=True, slots=True)
class InstantQuoteBundle:
    quote: Any
    options: list[Any]


class PropertyWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def list(self, contact_id: uuid.UUID | None = None) -> list[Property]:
        statement = self.scope.select(Property)
        if contact_id is not None:
            statement = statement.where(Property.contact_id == contact_id)
        return list(
            (await self.db.execute(statement.order_by(Property.created_at.desc()).limit(200)))
            .scalars()
            .all()
        )

    async def get(self, property_id: uuid.UUID) -> Property:
        prop = (
            await self.db.execute(self.scope.select(Property).where(Property.id == property_id))
        ).scalar_one_or_none()
        if prop is None:
            raise NotFound("property not found")
        return prop

    async def create(self, data: dict[str, Any]) -> Property:
        contact_id = data.get("contact_id")
        if contact_id is not None:
            await self._require_contact(contact_id)
        prop = Property(
            org_id=self.scope.organization_id,
            contact_id=contact_id,
            address_line1=data.get("address_line1"),
            city=data.get("city"),
            state=data.get("state"),
            postal_code=data.get("postal_code"),
            geo_lat=data.get("geo_lat"),
            geo_lng=data.get("geo_lng"),
            place_id=data.get("place_id"),
            access_notes=data.get("access_notes"),
            notes=data.get("notes"),
        )
        self.db.add(prop)
        await self.db.flush()
        await self.db.refresh(prop)
        return prop

    async def update(self, property_id: uuid.UUID, data: dict[str, Any]) -> Property:
        prop = await self.get(property_id)
        if data.get("contact_id") is not None:
            await self._require_contact(data["contact_id"])
        for key, value in data.items():
            setattr(prop, key, value)
        await self.db.flush()
        return prop

    async def measure(
        self, property_id: uuid.UUID, points: list[dict[str, float]], source: str
    ) -> PropertyMeasurement:
        prop = await self.get(property_id)
        result = measure_polygon(points)
        if result["vertices"] < 3 or result["sqft"] <= 0:
            raise InvalidInput("boundary must enclose a non-zero area (3+ distinct points)")
        prop.lot_area_sqft = result["sqft"]
        prop.measured_areas = result
        prop.polygon = {"type": "ring", "points": points}
        prop.measurement_source = source if source in MEASUREMENT_SOURCES else "draw"
        if prop.geo_lat is None or prop.geo_lng is None:
            prop.geo_lat = round(sum((point["lat"] for point in points)) / len(points), 7)
            prop.geo_lng = round(sum((point["lng"] for point in points)) / len(points), 7)
        await self.db.flush()
        return PropertyMeasurement(property=prop, measurement=result)

    async def create_quote(
        self,
        property_id: uuid.UUID,
        *,
        pricing: dict[str, Any] | None,
        opportunity_id: uuid.UUID | None,
    ) -> InstantQuoteBundle:
        prop = await self.get(property_id)
        if not prop.contact_id or not prop.lot_area_sqft:
            raise Conflict("property needs a contact + a measured area before quoting")
        quote = await instant_quote_service.create_instant_quote_for_property(
            self.db,
            org_id=self.scope.organization_id,
            property_id=property_id,
            pricing=pricing,
            opportunity_id=opportunity_id,
            actor=self.scope.actor,
        )
        if quote is None:
            raise Conflict("could not build quote")
        options = await instant_quote_service.options_for_quote(
            self.db, self.scope.organization_id, quote.id
        )
        return InstantQuoteBundle(quote=quote, options=options)

    async def get_quote(self, property_id: uuid.UUID) -> InstantQuoteBundle:
        prop = await self.get(property_id)
        quote = await instant_quote_service._existing_instant_quote(
            self.db, self.scope.organization_id, prop.id
        )
        if quote is None:
            raise NotFound("no instant quote yet")
        options = await instant_quote_service.options_for_quote(
            self.db, self.scope.organization_id, quote.id
        )
        return InstantQuoteBundle(quote=quote, options=options)

    async def _require_contact(self, contact_id: uuid.UUID) -> None:
        exists = (
            await self.db.execute(
                select(Contact.id).where(
                    Contact.org_id == self.scope.organization_id, Contact.id == contact_id
                )
            )
        ).scalar_one_or_none()
        if exists is None:
            raise NotFound("contact not found")
