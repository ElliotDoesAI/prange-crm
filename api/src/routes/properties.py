from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.beachhead import Property
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.sales_delivery import properties as property_app

router = APIRouter(prefix="/properties", tags=["properties"])


class PropertyIn(BaseModel):
    contact_id: uuid.UUID | None = None
    address_line1: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=200)
    state: str | None = Field(default=None, max_length=64)
    postal_code: str | None = Field(default=None, max_length=32)
    geo_lat: float | None = Field(default=None, ge=-90, le=90)
    geo_lng: float | None = Field(default=None, ge=-180, le=180)
    place_id: str | None = Field(default=None, max_length=500)
    access_notes: str | None = None
    notes: str | None = None


class PropertyUpdate(BaseModel):
    contact_id: uuid.UUID | None = None
    address_line1: str | None = Field(default=None, max_length=500)
    city: str | None = Field(default=None, max_length=200)
    state: str | None = Field(default=None, max_length=64)
    postal_code: str | None = Field(default=None, max_length=32)
    geo_lat: float | None = Field(default=None, ge=-90, le=90)
    geo_lng: float | None = Field(default=None, ge=-180, le=180)
    access_notes: str | None = None
    notes: str | None = None


class Vertex(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class MeasureIn(BaseModel):
    points: list[Vertex] = Field(min_length=3, max_length=2000)
    source: str = "draw"


class QuoteIn(BaseModel):
    pricing: dict | None = None
    opportunity_id: uuid.UUID | None = None


def _num(value) -> float | None:
    return float(value) if value is not None else None


def _property_out(p: Property) -> dict:
    return {
        "id": str(p.id),
        "contact_id": str(p.contact_id) if p.contact_id else None,
        "address_line1": p.address_line1,
        "city": p.city,
        "state": p.state,
        "postal_code": p.postal_code,
        "geo_lat": _num(p.geo_lat),
        "geo_lng": _num(p.geo_lng),
        "lot_area_sqft": p.lot_area_sqft,
        "measured_areas": p.measured_areas,
        "measurement_source": p.measurement_source,
        "polygon": p.polygon,
        "place_id": p.place_id,
        "access_notes": p.access_notes,
        "notes": p.notes,
        "created_at": p.created_at.isoformat() if p.created_at else None,
    }


def _option_out(o) -> dict:
    return {
        "id": str(o.id),
        "label": o.label,
        "name": (o.meta or {}).get("name"),
        "includes": (o.meta or {}).get("includes") or [],
        "line_items": o.line_items,
        "subtotal_cents": o.subtotal_cents,
        "tax_cents": o.tax_cents,
        "total_cents": o.total_cents,
        "is_recommended": o.is_recommended,
        "sort_order": o.sort_order,
    }


def _quote_summary(q) -> dict:
    return {
        "id": str(q.id),
        "number": q.number,
        "contact_id": str(q.contact_id),
        "title": q.title,
        "status": q.status,
        "total_cents": q.total_cents,
        "currency": q.currency,
        "meta": q.meta,
    }


def _quote_out(bundle) -> dict:
    return {
        "quote": _quote_summary(bundle.quote),
        "options": [_option_out(option) for option in bundle.options],
    }


@router.get("")
async def list_properties(
    contact_id: uuid.UUID | None = None,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await property_app(bind_scope(db, ctx)).list(contact_id)
    return {"items": [_property_out(p) for p in rows]}


@router.post("", status_code=201)
async def create_property(
    body: PropertyIn, ctx: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        prop = await property_app(bind_scope(db, ctx)).create(body.model_dump())
    return _property_out(prop)


@router.get("/{property_id}")
async def get_property(
    property_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        prop = await property_app(bind_scope(db, ctx)).get(property_id)
    return _property_out(prop)


@router.patch("/{property_id}")
async def update_property(
    property_id: uuid.UUID,
    body: PropertyUpdate,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        prop = await property_app(bind_scope(db, ctx)).update(
            property_id, body.model_dump(exclude_unset=True)
        )
    return _property_out(prop)


@router.post("/{property_id}/measure")
async def measure_property(
    property_id: uuid.UUID,
    body: MeasureIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    points = [{"lat": v.lat, "lng": v.lng} for v in body.points]
    with http_errors():
        measured = await property_app(bind_scope(db, ctx)).measure(property_id, points, body.source)
    return {"property": _property_out(measured.property), "measurement": measured.measurement}


@router.post("/{property_id}/quote", status_code=201)
async def create_property_quote(
    property_id: uuid.UUID,
    body: QuoteIn,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        bundle = await property_app(bind_scope(db, ctx)).create_quote(
            property_id, pricing=body.pricing, opportunity_id=body.opportunity_id
        )
    return _quote_out(bundle)


@router.get("/{property_id}/quote")
async def get_property_quote(
    property_id: uuid.UUID,
    ctx: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        bundle = await property_app(bind_scope(db, ctx)).get_quote(property_id)
    return _quote_out(bundle)


enforce_module(router, "opportunities")
