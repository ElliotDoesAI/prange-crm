from __future__ import annotations
from decimal import ROUND_HALF_UP, Decimal
from typing import Any


def _to_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default


def line_subtotal_cents(item: dict[str, Any]) -> int:
    qty = max(_to_int(item.get("qty"), 0), 0)
    unit = max(_to_int(item.get("unit_price_cents"), 0), 0)
    return qty * unit


def line_tax_cents(item: dict[str, Any]) -> int:
    bp = max(_to_int(item.get("tax_rate_bp"), 0), 0)
    if bp <= 0:
        return 0
    sub = line_subtotal_cents(item)
    tax = (Decimal(sub) * Decimal(bp) / Decimal(10000)).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )
    return int(tax)


def compute_totals(line_items: list[dict[str, Any]] | None) -> dict[str, int]:
    subtotal = 0
    tax = 0
    for item in line_items or []:
        if not isinstance(item, dict):
            continue
        subtotal += line_subtotal_cents(item)
        tax += line_tax_cents(item)
    return {"subtotal_cents": subtotal, "tax_cents": tax, "total_cents": subtotal + tax}


def normalize_line_items(line_items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Normalize incoming line items to the canonical stored shape."""
    out: list[dict[str, Any]] = []
    for item in line_items or []:
        if not isinstance(item, dict):
            continue
        norm: dict[str, Any] = {
            "name": str(item.get("name") or "").strip() or "Item",
            "qty": max(_to_int(item.get("qty"), 1), 0),
            "unit_price_cents": max(_to_int(item.get("unit_price_cents"), 0), 0),
            "tax_rate_bp": max(_to_int(item.get("tax_rate_bp"), 0), 0),
        }
        if item.get("price_book_item_id"):
            norm["price_book_item_id"] = str(item["price_book_item_id"])
        if item.get("description"):
            norm["description"] = str(item["description"])
        if item.get("unit"):
            norm["unit"] = str(item["unit"])
        norm["line_subtotal_cents"] = line_subtotal_cents(norm)
        norm["line_tax_cents"] = line_tax_cents(norm)
        out.append(norm)
    return out
