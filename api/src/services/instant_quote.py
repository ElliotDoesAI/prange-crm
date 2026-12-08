from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.beachhead import Property, QuoteOption
from src.core.models.lean_fsm import Quote
from src.core.models.organization import Organization
from src.services.lean_billing import compute_totals, normalize_line_items
from src.services.sales_delivery._lookups import lock_number_kind

DEFAULT_SERVICE_PRICING = {"currency": "usd", "tax_rate_bp": 0, "tiers": []}
_VALID_LABELS = ("Good", "Better", "Best")


def _int(value: Any, default: int = 0) -> int:
    if value is None or isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def resolve_pricing(org_settings: dict | None) -> dict[str, Any]:
    settings = org_settings or {}
    override = settings.get("field_service_pricing", settings.get("lawn_pricing"))
    if not isinstance(override, dict):
        return DEFAULT_SERVICE_PRICING
    tiers = override.get("tiers")
    if not isinstance(tiers, list) or not tiers:
        merged = dict(DEFAULT_SERVICE_PRICING)
        if override.get("currency"):
            merged["currency"] = str(override["currency"])
        if override.get("tax_rate_bp") is not None:
            merged["tax_rate_bp"] = _int(override["tax_rate_bp"])
        return merged
    return {
        "currency": str(override.get("currency") or DEFAULT_SERVICE_PRICING["currency"]),
        "tax_rate_bp": _int(override.get("tax_rate_bp"), DEFAULT_SERVICE_PRICING["tax_rate_bp"]),
        "tiers": tiers,
    }


def build_tiers(area_sqft: int, pricing: dict | None = None) -> list[dict[str, Any]]:
    pricing = pricing or DEFAULT_SERVICE_PRICING
    area = max(_int(area_sqft), 0)
    tax_bp = _int(pricing.get("tax_rate_bp"), 0)
    out: list[dict[str, Any]] = []
    for idx, tier in enumerate(pricing.get("tiers") or DEFAULT_SERVICE_PRICING["tiers"]):
        base = max(_int(tier.get("base_cents")), 0)
        per_k = max(_int(tier.get("per_1000_sqft_cents")), 0)
        area_charge = int(round(per_k * area / 1000.0))
        name = str(tier.get("name") or tier.get("label") or "Service")
        raw_items = [
            {
                "name": f"{name} - service base",
                "qty": 1,
                "unit_price_cents": base,
                "tax_rate_bp": tax_bp,
            },
            {
                "name": f"Service area: {area:,} sq ft",
                "qty": 1,
                "unit_price_cents": area_charge,
                "tax_rate_bp": tax_bp,
            },
        ]
        items = normalize_line_items(raw_items)
        totals = compute_totals(items)
        out.append(
            {
                "label": str(tier.get("label") or _VALID_LABELS[min(idx, 2)]),
                "name": name,
                "includes": list(tier.get("includes") or []),
                "line_items": items,
                "is_recommended": bool(tier.get("recommended")),
                "sort_order": idx,
                **totals,
            }
        )
    if out and (not any((t["is_recommended"] for t in out))):
        out[min(1, len(out) - 1)]["is_recommended"] = True
    return out


async def _next_quote_number(db: AsyncSession, org_id: uuid.UUID) -> int:
    await lock_number_kind(db, Quote.__tablename__, org_id)
    current = (
        await db.execute(
            select(func.coalesce(func.max(Quote.number), 0)).where(Quote.org_id == org_id)
        )
    ).scalar_one()
    return int(current) + 1


async def _existing_instant_quote(
    db: AsyncSession, org_id: uuid.UUID, property_id: uuid.UUID
) -> Quote | None:
    return (
        await db.execute(
            select(Quote)
            .where(
                Quote.org_id == org_id,
                Quote.status.in_(("draft", "sent")),
                Quote.meta["instant_quote"].astext == "true",
                Quote.meta["property_id"].astext == str(property_id),
            )
            .order_by(Quote.number.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def create_instant_quote_for_property(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    property_id: uuid.UUID,
    pricing: dict | None = None,
    opportunity_id: uuid.UUID | None = None,
    actor: str | None = None,
) -> Quote | None:
    prop = (
        await db.execute(
            select(Property).where(Property.org_id == org_id, Property.id == property_id)
        )
    ).scalar_one_or_none()
    if prop is None or not prop.contact_id or (not prop.lot_area_sqft):
        return None
    existing = await _existing_instant_quote(db, org_id, property_id)
    if existing is not None:
        return existing
    if pricing is not None:
        resolved = pricing
    else:
        org_row = (
            await db.execute(select(Organization).where(Organization.id == org_id))
        ).scalar_one_or_none()
        resolved = resolve_pricing(org_row.settings if org_row else None)
    area = int(prop.lot_area_sqft)
    tiers = build_tiers(area, resolved)
    recommended = next(
        (t for t in tiers if t["is_recommended"]), tiers[1] if len(tiers) > 1 else tiers[0]
    )
    number = await _next_quote_number(db, org_id)
    quote = Quote(
        org_id=org_id,
        contact_id=prop.contact_id,
        opportunity_id=opportunity_id,
        number=number,
        title=f"Instant Service Quote - {area:,} sq ft",
        status="draft",
        line_items=recommended["line_items"],
        subtotal_cents=recommended["subtotal_cents"],
        tax_cents=recommended["tax_cents"],
        total_cents=recommended["total_cents"],
        currency=str(resolved.get("currency") or "usd"),
        meta={
            "instant_quote": True,
            "property_id": str(property_id),
            "area_sqft": area,
            "measurement_source": prop.measurement_source or "draw",
            "recommended_label": recommended["label"],
            "created_by": actor or "system",
        },
    )
    db.add(quote)
    await db.flush()
    for tier in tiers:
        db.add(
            QuoteOption(
                org_id=org_id,
                quote_id=quote.id,
                label=tier["label"],
                line_items=tier["line_items"],
                subtotal_cents=tier["subtotal_cents"],
                tax_cents=tier["tax_cents"],
                total_cents=tier["total_cents"],
                is_recommended=tier["is_recommended"],
                sort_order=tier["sort_order"],
                meta={"name": tier["name"], "includes": tier["includes"]},
            )
        )
    await db.flush()
    return quote


async def options_for_quote(
    db: AsyncSession, org_id: uuid.UUID, quote_id: uuid.UUID
) -> list[QuoteOption]:
    return list(
        (
            await db.execute(
                select(QuoteOption)
                .where(QuoteOption.org_id == org_id, QuoteOption.quote_id == quote_id)
                .order_by(QuoteOption.sort_order)
            )
        )
        .scalars()
        .all()
    )


async def maybe_create_instant_quote(
    db: AsyncSession, *, org_id: uuid.UUID, contact_id: uuid.UUID, actor: str | None = None
) -> dict[str, Any] | None:
    prop = (
        await db.execute(
            select(Property)
            .where(
                Property.org_id == org_id,
                Property.contact_id == contact_id,
                Property.lot_area_sqft.isnot(None),
            )
            .order_by(Property.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if prop is None:
        return None
    quote = await create_instant_quote_for_property(
        db, org_id=org_id, property_id=prop.id, actor=actor
    )
    if quote is None:
        return None
    opts = await options_for_quote(db, org_id, quote.id)
    totals = sorted((o.total_cents for o in opts))
    return {
        "quote_id": str(quote.id),
        "number": quote.number,
        "property_id": str(prop.id),
        "area_sqft": int(prop.lot_area_sqft or 0),
        "tiers": len(opts),
        "low_total_cents": totals[0] if totals else 0,
        "high_total_cents": totals[-1] if totals else 0,
    }
