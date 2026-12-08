from __future__ import annotations
import logging
from typing import Any
from urllib.parse import urlencode
import httpx
from src.core.config import settings
from src.services.stripe_billing import STRIPE_API_BASE, StripeError, _encode

logger = logging.getLogger(__name__)
_TIMEOUT = 30.0
_STRIPE_VERSION = "2024-06-20"
_SANDBOX_PREFIXES = ("sk_test_", "rk_test_")
_LIVE_PREFIXES = ("sk_live_", "rk_live_")


def sandbox_key() -> str:
    return (settings.stripe_sandbox_secret_key or "").strip()


def live_enabled() -> bool:
    return bool(settings.stripe_connect_live)


def live_key() -> str:
    return (settings.stripe_connect_live_secret_key or "").strip()


def platform_key() -> str:
    return (settings.stripe_secret_key or "").strip()


def platform_configured() -> bool:
    k = platform_key()
    return k.startswith(("sk_", "rk_")) and k not in ("",)


def active_key() -> str:
    return live_key() if live_enabled() else sandbox_key()


def is_configured() -> bool:
    if live_enabled():
        return live_key().startswith(_LIVE_PREFIXES)
    k = sandbox_key()
    return k.startswith(_SANDBOX_PREFIXES) and k not in ("",)


def assert_sandbox(key: str | None = None) -> str:
    k = (key if key is not None else sandbox_key()).strip()
    if k.startswith(_LIVE_PREFIXES):
        raise StripeError(
            "live Stripe key refused for connected charges (client-collect is sandbox-only until go-live is flipped)."
        )
    if not k.startswith(_SANDBOX_PREFIXES) or k in ("",):
        raise StripeError("Stripe Connect not configured (sandbox key required).")
    return k


def assert_usable(key: str | None = None) -> str:
    if not live_enabled():
        return assert_sandbox(key)
    k = (key if key is not None else live_key()).strip()
    if not k.startswith(_LIVE_PREFIXES):
        raise StripeError(
            "Stripe Connect LIVE mode is enabled but no live key is configured (set STRIPE_CONNECT_LIVE_SECRET_KEY=CHANGE_ME)."
        )
    return k


class StripeConnect:
    def __init__(self, connected_account_id: str | None = None, *, platform: bool = False) -> None:
        self.platform = platform
        if platform:
            if connected_account_id:
                raise StripeError("platform client takes no connected account")
            if not platform_configured():
                raise StripeError("platform Stripe key not configured")
            self.api_key = platform_key()
        else:
            self.api_key = assert_usable()
        self.connected_account_id = connected_account_id

    @classmethod
    def for_platform(cls) -> StripeConnect:
        return cls(platform=True)

    @property
    def account_label(self) -> str:
        return self.connected_account_id or "platform"

    def _headers(self, *, on_behalf_of: bool) -> dict[str, str]:
        headers = {"Stripe-Version": _STRIPE_VERSION}
        if on_behalf_of and (not self.platform):
            if not self.connected_account_id:
                raise StripeError("connected_account_id required for this operation")
            headers["Stripe-Account"] = self.connected_account_id
        return headers

    def _request(
        self,
        method: str,
        path: str,
        data: dict[str, Any] | None = None,
        *,
        on_behalf_of: bool = True,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if self.platform:
            if not platform_configured() or self.api_key != platform_key():
                raise StripeError("platform Stripe key not configured")
        else:
            assert_usable(self.api_key)
        headers = self._headers(on_behalf_of=on_behalf_of)
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        content = urlencode(_encode(data)) if data and method != "GET" else None
        if content is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        with httpx.Client(timeout=_TIMEOUT) as client:
            resp = client.request(
                method,
                f"{STRIPE_API_BASE}{path}",
                content=content,
                params=data if method == "GET" and data else None,
                headers=headers,
                auth=(self.api_key, ""),
            )
        if resp.status_code >= 300:
            raise StripeError(f"stripe_connect.provider_error status={resp.status_code}")
        return resp.json()

    def post(
        self,
        path: str,
        data: dict[str, Any],
        *,
        on_behalf_of: bool = True,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST", path, data, on_behalf_of=on_behalf_of, idempotency_key=idempotency_key
        )

    def get(self, path: str, *, on_behalf_of: bool = True) -> dict[str, Any]:
        return self._request("GET", path, None, on_behalf_of=on_behalf_of)

    def create_express_account(self, *, email: str | None, org_id: str) -> dict[str, Any]:
        if self.platform:
            raise StripeError("platform client does not onboard connected accounts")
        data: dict[str, Any] = {
            "type": "express",
            "metadata": {"org_id": org_id},
            "capabilities": {
                "card_payments": {"requested": True},
                "transfers": {"requested": True},
            },
        }
        if email:
            data["email"] = email
        return self.post("/accounts", data, on_behalf_of=False)

    def create_account_link(
        self, *, account_id: str, refresh_url: str, return_url: str
    ) -> dict[str, Any]:
        return self.post(
            "/account_links",
            {
                "account": account_id,
                "refresh_url": refresh_url,
                "return_url": return_url,
                "type": "account_onboarding",
            },
            on_behalf_of=False,
        )

    def ensure_customer(
        self, *, name: str | None, email: str | None, contact_id: str
    ) -> dict[str, Any]:
        return self.post(
            "/customers",
            {"name": name, "email": email, "metadata": {"contact_id": contact_id}},
            idempotency_key=f"cust:{self.account_label}:{contact_id}",
        )

    def create_and_send_invoice(
        self,
        *,
        customer_id: str,
        line_items: list[dict[str, Any]],
        currency: str,
        application_fee_cents: int | None,
        org_id: str,
        invoice_ref: str,
        days_until_due: int = 14,
    ) -> dict[str, Any]:
        for idx, li in enumerate(line_items):
            self.post(
                "/invoiceitems",
                {
                    "customer": customer_id,
                    "currency": currency,
                    "amount": int(li["amount_cents"]),
                    "description": li.get("description") or li.get("name") or "Item",
                    "metadata": {"org_id": org_id, "invoice_ref": invoice_ref},
                },
                idempotency_key=f"ii:{self.account_label}:{invoice_ref}:{idx}",
            )
        inv_data: dict[str, Any] = {
            "customer": customer_id,
            "collection_method": "send_invoice",
            "days_until_due": days_until_due,
            "auto_advance": True,
            "pending_invoice_items_behavior": "include",
            "metadata": {"org_id": org_id, "invoice_ref": invoice_ref},
        }
        if application_fee_cents and application_fee_cents > 0 and (not self.platform):
            inv_data["application_fee_amount"] = int(application_fee_cents)
        invoice = self.post(
            "/invoices", inv_data, idempotency_key=f"inv:{self.account_label}:{invoice_ref}"
        )
        finalized = self.post(f"/invoices/{invoice['id']}/finalize", {"auto_advance": True})
        return finalized

    def void_invoice(self, stripe_invoice_id: str) -> dict[str, Any]:
        return self.post(f"/invoices/{stripe_invoice_id}/void", {})


def build_stripe_line_items(line_items: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    from src.services.lean_billing import line_subtotal_cents, line_tax_cents

    out: list[dict[str, Any]] = []
    for li in line_items or []:
        if not isinstance(li, dict):
            continue
        amount = line_subtotal_cents(li) + line_tax_cents(li)
        out.append(
            {
                "name": li.get("name") or "Item",
                "description": li.get("description") or li.get("name") or "Item",
                "amount_cents": amount,
            }
        )
    return out
