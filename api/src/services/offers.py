from __future__ import annotations
from dataclasses import dataclass

STANDARD_PREFILL_FIELDS: tuple[str, ...] = (
    "Prospect Name",
    "Company",
    "Plan",
    "Investment",
    "Line Items",
    "Start Date",
)
INTERACTIVE_FIELDS: tuple[str, ...] = ("Signature", "Date")
CATALOG_BILLING_MODES: tuple[str, ...] = (
    "monthly",
    "quarterly",
    "trial",
    "ach",
    "annual",
    "partial",
)
DEFAULT_BILLING_MODE = "monthly"


def default_billing_mode(supported_modes: list[str] | tuple[str, ...] | None) -> str:
    ordered = list(supported_modes or ())
    if DEFAULT_BILLING_MODE in ordered:
        return DEFAULT_BILLING_MODE
    return ordered[0] if ordered else DEFAULT_BILLING_MODE


@dataclass(frozen=True)
class CatalogValueItem:
    label: str
    detail: str = ""


@dataclass(frozen=True)
class CatalogOffer:
    key: str
    name: str
    summary: str
    monthly_cents: int
    funnel_key: str
    guarantee: str
    value_stack: tuple[CatalogValueItem, ...] = ()
    billing_modes: tuple[str, ...] = CATALOG_BILLING_MODES
    currency: str = "usd"
    active: bool = True


DEFAULT_GUARANTEE = ""
CATALOG_OFFERS: tuple[CatalogOffer, ...] = ()
_CATALOG_BY_KEY: dict[str, CatalogOffer] = {o.key: o for o in CATALOG_OFFERS}


def get_catalog_offer(key: str) -> CatalogOffer | None:
    return _CATALOG_BY_KEY.get(key)


def all_catalog_offers() -> tuple[CatalogOffer, ...]:
    return CATALOG_OFFERS


ADDON_ALLOWED_MODES: tuple[str, ...] = ("monthly", "quarterly", "ach")


@dataclass(frozen=True)
class CatalogAddon:
    key: str
    name: str
    summary: str
    monthly_cents: int
    onboarding_steps: tuple[str, ...] = ()
    allowed_modes: tuple[str, ...] = ADDON_ALLOWED_MODES
    currency: str = "usd"


CATALOG_ADDONS: tuple[CatalogAddon, ...] = ()
_ADDON_BY_KEY: dict[str, CatalogAddon] = {a.key: a for a in CATALOG_ADDONS}


def get_addon(key: str) -> CatalogAddon | None:
    return _ADDON_BY_KEY.get(key)


def all_addons() -> tuple[CatalogAddon, ...]:
    return CATALOG_ADDONS


def addon_to_dict(addon: CatalogAddon) -> dict:
    return {
        "key": addon.key,
        "name": addon.name,
        "summary": addon.summary,
        "monthly_cents": addon.monthly_cents,
        "currency": addon.currency,
        "allowed_modes": list(addon.allowed_modes),
        "onboarding_steps": list(addon.onboarding_steps),
    }


ONETIME_PREPAY_MODES: tuple[str, ...] = ("quarterly", "annual")


@dataclass(frozen=True)
class CatalogOneTimeAddon:
    key: str
    name: str
    summary: str
    amount_cents: int
    prepay_amount_cents: int
    assumed_close: str
    onboarding_steps: tuple[str, ...] = ()
    prepay_modes: tuple[str, ...] = ONETIME_PREPAY_MODES
    currency: str = "usd"


CATALOG_ONETIME_ADDONS: tuple[CatalogOneTimeAddon, ...] = ()
_ONETIME_BY_KEY: dict[str, CatalogOneTimeAddon] = {a.key: a for a in CATALOG_ONETIME_ADDONS}


def get_onetime_addon(key: str) -> CatalogOneTimeAddon | None:
    return _ONETIME_BY_KEY.get(key)


def all_onetime_addons() -> tuple[CatalogOneTimeAddon, ...]:
    return CATALOG_ONETIME_ADDONS


def onetime_addon_price_cents(addon: CatalogOneTimeAddon, billing_mode: str) -> int:
    if billing_mode in addon.prepay_modes:
        return addon.prepay_amount_cents
    return addon.amount_cents


def onetime_addon_to_dict(addon: CatalogOneTimeAddon, billing_mode: str | None = None) -> dict:
    price = onetime_addon_price_cents(addon, billing_mode) if billing_mode else addon.amount_cents
    return {
        "key": addon.key,
        "name": addon.name,
        "summary": addon.summary,
        "amount_cents": addon.amount_cents,
        "prepay_amount_cents": addon.prepay_amount_cents,
        "price_cents": price,
        "prepay_applies": bool(billing_mode and billing_mode in addon.prepay_modes),
        "prepay_modes": list(addon.prepay_modes),
        "assumed_close": addon.assumed_close,
        "currency": addon.currency,
        "onetime": True,
        "onboarding_steps": list(addon.onboarding_steps),
    }


def catalog_addon_seed(addon: CatalogAddon) -> dict:
    return {
        "key": addon.key,
        "name": addon.name,
        "summary": addon.summary,
        "monthly_cents": addon.monthly_cents,
        "currency": addon.currency,
        "allowed_modes": list(addon.allowed_modes),
        "onboarding_steps": list(addon.onboarding_steps),
        "active": True,
    }


def catalog_onetime_seed(addon: CatalogOneTimeAddon) -> dict:
    return {
        "key": addon.key,
        "name": addon.name,
        "summary": addon.summary,
        "amount_cents": addon.amount_cents,
        "prepay_amount_cents": addon.prepay_amount_cents,
        "currency": addon.currency,
        "prepay_modes": list(addon.prepay_modes),
        "assumed_close": addon.assumed_close,
        "onboarding_steps": list(addon.onboarding_steps),
        "active": True,
    }


def catalog_offer_seed(offer: CatalogOffer) -> dict:
    return {
        "key": offer.key,
        "name": offer.name,
        "summary": offer.summary,
        "monthly_cents": offer.monthly_cents,
        "currency": offer.currency,
        "billing_modes": list(offer.billing_modes),
        "funnel_key": offer.funnel_key,
        "guarantee": offer.guarantee,
        "active": offer.active,
        "value_stack": [{"label": v.label, "detail": v.detail} for v in offer.value_stack],
    }
