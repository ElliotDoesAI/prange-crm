from __future__ import annotations
from datetime import date
from types import SimpleNamespace
from typing import Any
from src.services import checkout as checkout_svc
from src.services import offers as offer_catalog

DEAL_ALERTS_CHANNEL = "deal-alerts"


def dollars(cents: int) -> str:
    amount = int(cents or 0) / 100
    return f"${amount:,.0f}" if int(cents or 0) % 100 == 0 else f"${amount:,.2f}"


def _link_stub(billing_mode: str, custom_amount_cents: int | None) -> Any:
    return SimpleNamespace(
        billing_mode=billing_mode, custom_amount_cents=custom_amount_cents, meta={}
    )


def pricing_display(
    offer_row: Any, billing_mode: str, custom_amount_cents: int | None, pricing_summary: str | None
) -> str:
    if pricing_summary and pricing_summary.strip():
        return pricing_summary.strip()
    terms = checkout_svc._terms_copy(_link_stub(billing_mode, custom_amount_cents), offer_row)
    if terms:
        return terms
    return checkout_svc.pricing_display_for(offer_row, None)


def build_pricing_v2(
    *,
    offer_row: Any,
    billing_mode: str,
    addon_rows: list[Any],
    onetime_rows: list[Any],
    custom_amount_cents: int | None,
    pricing_summary: str | None,
    amount_due_now_cents: int,
) -> dict[str, Any]:
    return {
        "catalog": {
            "offer_id": str(offer_row.id),
            "offer_key": offer_row.key,
            "offer_name": offer_row.name,
            "monthly_cents": int(offer_row.monthly_cents or 0),
            "pricing_summary": pricing_summary,
        },
        "billing_mode": billing_mode,
        "addons": [
            {"key": a.key, "name": a.name, "monthly_cents": int(a.monthly_cents or 0)}
            for a in addon_rows
        ],
        "onetime_addons": [
            {
                "key": a.key,
                "name": a.name,
                "price_cents": offer_catalog.onetime_addon_price_cents(a, billing_mode),
                "prepay_applied": billing_mode in (a.prepay_modes or []),
            }
            for a in onetime_rows
        ],
        "custom_amount_cents": custom_amount_cents,
        "pricing_display": pricing_display(
            offer_row, billing_mode, custom_amount_cents, pricing_summary
        ),
        "amount_due_now_cents": amount_due_now_cents,
    }


def build_prefill_v2(
    *,
    prospect_name: str,
    company: str | None,
    offer_row: Any,
    billing_mode: str,
    addon_rows: list[Any],
    onetime_rows: list[Any],
    custom_amount_cents: int | None,
    pricing_summary: str | None,
    start_date: date | None,
    scope_text: str,
) -> dict[str, str]:
    lines = [f"- {offer_row.name} - {checkout_svc.pricing_display_for(offer_row, None)}"]
    for a in addon_rows:
        lines.append(f"- {a.name} - {dollars(int(a.monthly_cents or 0))}/mo")
    for a in onetime_rows:
        price = offer_catalog.onetime_addon_price_cents(a, billing_mode)
        lines.append(f"- {a.name} - {dollars(price)} one-time")
    if billing_mode == "partial" and custom_amount_cents:
        lines.append(
            f"- Down payment today - {dollars(custom_amount_cents)} (balance billed in 30 days)"
        )
    fields: dict[str, str] = {
        "Prospect Name": prospect_name,
        "Plan": offer_row.name,
        "Investment": pricing_display(
            offer_row, billing_mode, custom_amount_cents, pricing_summary
        ),
        "Line Items": "\n".join(lines),
        "Start Date": (start_date or date.today()).isoformat(),
        "Scope": scope_text or "",
    }
    if company:
        fields["Company"] = company
    return {k: v for k, v in fields.items() if v}
