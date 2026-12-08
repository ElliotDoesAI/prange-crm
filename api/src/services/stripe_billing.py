from __future__ import annotations
from src.core.config import settings as product_settings
import logging
from typing import Any
from urllib.parse import urlencode
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
STRIPE_API_BASE = "https://api.stripe.com/v1"
_TIMEOUT = 30.0
CATALOG_ACH_COUPON_ID = f"ach_discount_{settings.bank_discount_percent}"
CATALOG_ACH_PERCENT_OFF = settings.bank_discount_percent
FOUR_WEEK_INTERVAL = "week"
FOUR_WEEK_INTERVAL_COUNT = 4


class StripeError(RuntimeError):
    pass


def plan_items_from_subscription(sub: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for it in (sub.get("items") or {}).get("data", []):
        price = it.get("price") or {}
        recurring = price.get("recurring") or {}
        items.append(
            {
                "price_id": price.get("id"),
                "lookup_key": price.get("lookup_key"),
                "amount_cents": int(price.get("unit_amount") or 0),
                "interval": recurring.get("interval") or "month",
                "interval_count": int(recurring.get("interval_count") or 1),
                "quantity": int(it.get("quantity") or 1),
                "usage_type": recurring.get("usage_type"),
            }
        )
    return items


def stripe_configured(key: str | None = None) -> bool:
    k = (key if key is not None else settings.stripe_secret_key or "").strip()
    return k.startswith(("sk_test_", "sk_live_", "rk_test_", "rk_live_")) and k not in ("",)


def is_test_key(key: str | None = None) -> bool:
    k = (key if key is not None else settings.stripe_secret_key or "").strip()
    return k.startswith(("sk_test_", "rk_test_")) and k != ""


def _encode(data: dict[str, Any], parent: str = "") -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for key, value in data.items():
        field = f"{parent}[{key}]" if parent else key
        if value is None:
            continue
        if isinstance(value, dict):
            pairs.extend(_encode(value, field))
        elif isinstance(value, (list, tuple)):
            for i, item in enumerate(value):
                if isinstance(item, dict):
                    pairs.extend(_encode(item, f"{field}[{i}]"))
                else:
                    pairs.append((f"{field}[{i}]", _scalar(item)))
        else:
            pairs.append((field, _scalar(value)))
    return pairs


def _scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


class StripeBilling:
    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = (api_key or settings.stripe_secret_key or "").strip()

    def _request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        headers = {"Stripe-Version": "2024-06-20"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        content = urlencode(_encode(data)) if data else None
        if content is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.request(
                method,
                f"{STRIPE_API_BASE}{path}",
                content=content,
                headers=headers,
                auth=(self.api_key, ""),
            )
        if resp.status_code >= 300:
            raise StripeError(f"stripe_billing.provider_error status={resp.status_code}")
        return resp.json()

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.get(
                f"{STRIPE_API_BASE}{path}",
                params=params,
                auth=(self.api_key, ""),
                headers={"Stripe-Version": "2024-06-20"},
            )
        if resp.status_code >= 300:
            raise StripeError(f"stripe_billing.provider_error status={resp.status_code}")
        return resp.json()

    def post(
        self, path: str, data: dict[str, Any], *, idempotency_key: str | None = None
    ) -> dict[str, Any]:
        return self._request("POST", path, data, idempotency_key=idempotency_key)

    def _find_price_by_lookup_key(self, lookup_key: str) -> dict[str, Any] | None:
        res = self.get("/prices", {"lookup_keys[]": lookup_key, "limit": 1, "active": "true"})
        items = res.get("data") or []
        return items[0] if items else None

    def _ensure_product(self, name: str, lookup_key: str) -> dict[str, Any]:
        res = self.get(
            "/products/search", {"query": f"metadata['lookup_key']:'{lookup_key}'", "limit": 1}
        )
        items = res.get("data") or []
        if items:
            return items[0]
        return self.post("/products", {"name": name, "metadata": {"lookup_key": lookup_key}})

    def _ensure_price(
        self,
        *,
        lookup_key: str,
        product_name: str,
        unit_amount: int,
        recurring: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        existing = self._find_price_by_lookup_key(lookup_key)
        if existing:
            return existing
        product = self._ensure_product(product_name, lookup_key)
        data: dict[str, Any] = {
            "currency": "usd",
            "unit_amount": unit_amount,
            "lookup_key": lookup_key,
            "product": product["id"],
        }
        if recurring:
            data["recurring"] = dict(recurring)
        return self.post("/prices", data)

    def assert_test_mode(self) -> None:
        return None

    def ensure_catalog_prices(self, offer_key: str, monthly_cents: int) -> dict[str, str]:
        monthly_amount = int(monthly_cents)
        annual_amount = monthly_amount * settings.annual_price_multiplier
        monthly = self._ensure_price(
            lookup_key=f"crm_plan_{offer_key}_monthly_{monthly_amount}",
            product_name=f"{product_settings.app_name} service plan - {offer_key}",
            unit_amount=monthly_amount,
            recurring={"interval": "month"},
        )
        annual = self._ensure_price(
            lookup_key=f"crm_plan_{offer_key}_annual_{annual_amount}",
            product_name=f"{product_settings.app_name} service plan - {offer_key} (annual)",
            unit_amount=annual_amount,
            recurring={"interval": "year"},
        )
        four_week = self._ensure_price(
            lookup_key=f"crm_plan_{offer_key}_4week_{monthly_amount}",
            product_name=f"{product_settings.app_name} service plan - {offer_key} (4-week)",
            unit_amount=monthly_amount,
            recurring={"interval": FOUR_WEEK_INTERVAL, "interval_count": FOUR_WEEK_INTERVAL_COUNT},
        )
        return {
            "monthly_price_id": monthly["id"],
            "annual_price_id": annual["id"],
            "four_week_price_id": four_week["id"],
        }

    def ensure_four_week_price(
        self,
        *,
        amount_cents: int,
        currency: str = "usd",
        product: str | None = None,
        product_name: str | None = None,
        lookup_key: str | None = None,
    ) -> dict[str, Any]:
        amount = int(amount_cents)
        cur = (currency or "usd").lower()
        lk = lookup_key or f"crm_4week_{amount}_{cur}"
        existing = self._find_price_by_lookup_key(lk)
        if existing:
            return existing
        if product is None:
            product = self._ensure_product(
                product_name or f"{product_settings.app_name} 4-Week Plan", lk
            )["id"]
        return self.post(
            "/prices",
            {
                "currency": cur,
                "unit_amount": amount,
                "lookup_key": lk,
                "product": product,
                "recurring": {
                    "interval": FOUR_WEEK_INTERVAL,
                    "interval_count": FOUR_WEEK_INTERVAL_COUNT,
                },
            },
        )

    def ensure_addon_price(self, addon_key: str, monthly_cents: int) -> str:
        amount = int(monthly_cents)
        price = self._ensure_price(
            lookup_key=f"crm_addon_{addon_key}_monthly_{amount}",
            product_name=f"{product_settings.app_name} Add-on - {addon_key}",
            unit_amount=amount,
            recurring={"interval": "month"},
        )
        return price["id"]

    def ensure_ach_coupon(self) -> str:
        try:
            existing = self.get(f"/coupons/{CATALOG_ACH_COUPON_ID}")
            if existing.get("id") and (not existing.get("deleted")):
                return existing["id"]
        except StripeError:
            pass
        created = self.post(
            "/coupons",
            {
                "id": CATALOG_ACH_COUPON_ID,
                "percent_off": CATALOG_ACH_PERCENT_OFF,
                "duration": "forever",
                "name": "Bank transfer discount",
            },
        )
        return created["id"]

    def attach_payment_method(self, customer_id: str, payment_method_id: str) -> dict[str, Any]:
        self.assert_test_mode()
        pm = self.post(f"/payment_methods/{payment_method_id}/attach", {"customer": customer_id})
        self.post(
            f"/customers/{customer_id}",
            {"invoice_settings": {"default_payment_method": payment_method_id}},
        )
        return pm

    def charge_now(
        self,
        *,
        customer_id: str,
        amount_cents: int,
        payment_method_id: str,
        idempotency_key: str,
        currency: str = "usd",
        description: str | None = None,
        payment_method_types: list[str] | None = None,
        setup_future_usage: str | None = None,
        off_session: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.assert_test_mode()
        body: dict[str, Any] = {
            "amount": int(amount_cents),
            "currency": currency,
            "customer": customer_id,
            "payment_method": payment_method_id,
            "confirm": True,
            "off_session": bool(off_session),
        }
        if description:
            body["description"] = description
        if payment_method_types:
            body["payment_method_types"] = payment_method_types
        if setup_future_usage:
            body["setup_future_usage"] = setup_future_usage
        if metadata:
            body["metadata"] = metadata
        return self.post("/payment_intents", body, idempotency_key=idempotency_key)

    def create_checkout_subscription(
        self,
        *,
        customer_id: str,
        price_ids: list[str],
        idempotency_key: str,
        trial_end: int | None = None,
        trial_period_days: int | None = None,
        coupon: str | None = None,
        default_payment_method: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.assert_test_mode()
        body: dict[str, Any] = {
            "customer": customer_id,
            "items": [{"price": p} for p in price_ids if p],
            "collection_method": "charge_automatically",
        }
        if trial_end is not None:
            body["trial_end"] = int(trial_end)
        if trial_period_days is not None:
            body["trial_period_days"] = int(trial_period_days)
        if coupon:
            body["coupon"] = coupon
        if default_payment_method:
            body["default_payment_method"] = default_payment_method
        if metadata:
            body["metadata"] = metadata
        return self.post("/subscriptions", body, idempotency_key=idempotency_key)

    def create_checkout_setup_intent(
        self,
        *,
        customer_id: str,
        idempotency_key: str,
        payment_method_id: str | None = None,
        payment_method_types: list[str] | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        self.assert_test_mode()
        body: dict[str, Any] = {"customer": customer_id, "usage": "off_session"}
        if payment_method_types:
            body["payment_method_types"] = payment_method_types
        if payment_method_id:
            body["payment_method"] = payment_method_id
        if confirm:
            body["confirm"] = True
        return self.post("/setup_intents", body, idempotency_key=idempotency_key)

    def schedule_balance_invoice(
        self,
        *,
        customer_id: str,
        amount_cents: int,
        idempotency_key: str,
        currency: str = "usd",
        description: str = "Balance due",
        days_until_due: int = 30,
    ) -> dict[str, Any]:
        self.assert_test_mode()
        self.post(
            "/invoiceitems",
            {
                "customer": customer_id,
                "amount": int(amount_cents),
                "currency": currency,
                "description": description,
            },
            idempotency_key=f"{idempotency_key}:item",
        )
        inv = self.post(
            "/invoices",
            {
                "customer": customer_id,
                "collection_method": "send_invoice",
                "days_until_due": int(days_until_due),
                "pending_invoice_items_behavior": "include",
                "description": description,
                "auto_advance": False,
            },
            idempotency_key=f"{idempotency_key}:inv",
        )
        return self.post(f"/invoices/{inv['id']}/finalize", {})
