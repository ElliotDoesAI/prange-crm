from __future__ import annotations
from src.core.config import settings as product_settings
import logging
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Any
import httpx
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.activity import Activity
from src.core.models.billing import BillingProfile
from src.core.models.checkout import (
    BILLING_MODES,
    CheckoutLink,
    Offer,
    OfferAddon,
    OfferOnetimeAddon,
)
from src.core.models.crm import Contact, Opportunity
from src.core.models.onboarding import OnboardingIntake
from src.core.models.organization import Organization, OrgMember
from src.core.models.permissions import PermissionSet
from src.integrations import supabase_admin
from src.services import offers as offer_catalog
from src.services.provision import provision_org
from src.services.stripe_billing import StripeBilling, StripeError, plan_items_from_subscription

logger = logging.getLogger(__name__)
UTC = timezone.utc
_BANK_MODES = {"ach"}
_QUARTERLY_TRIAL_DAYS = 90 + settings.prepayment_extension_days
_DEFAULT_TRIAL_DAYS = 30
_TRIAL_DAYS_MIN = 1
_TRIAL_DAYS_MAX = 365
_BALANCE_DUE_DAYS = 30


def _resolve_trial_days(link: CheckoutLink) -> int:
    raw = (link.meta or {}).get("trial_days")
    if isinstance(raw, int) and (not isinstance(raw, bool)):
        return max(_TRIAL_DAYS_MIN, min(_TRIAL_DAYS_MAX, raw))
    return _DEFAULT_TRIAL_DAYS


_ADDON_FIRST_MONTH_DAYS = 30


class CheckoutError(RuntimeError):
    pass


async def pricing_summary_map(db: AsyncSession, agency_org_id: uuid.UUID) -> dict[str, str]:
    rows = (
        await db.execute(
            text(
                "SELECT id, pricing_summary FROM crm.offers WHERE org_id = :org AND pricing_summary IS NOT NULL"
            ),
            {"org": str(agency_org_id)},
        )
    ).all()
    return {str(r[0]): r[1] for r in rows}


async def set_pricing_summary(
    db: AsyncSession, offer_id: uuid.UUID, agency_org_id: uuid.UUID, value: str | None
) -> None:
    cleaned = value.strip() if isinstance(value, str) else None
    await db.execute(
        text("UPDATE crm.offers SET pricing_summary = :val WHERE id = :id AND org_id = :org"),
        {"val": cleaned or None, "id": str(offer_id), "org": str(agency_org_id)},
    )


def pricing_display_for(offer: Any, pricing_summary: str | None) -> str:
    if pricing_summary and pricing_summary.strip():
        return pricing_summary.strip()
    cents = int(getattr(offer, "monthly_cents", 0) or 0)
    dollars = cents / 100
    amount = f"${dollars:,.0f}" if cents % 100 == 0 else f"${dollars:,.2f}"
    modes = set(offer.billing_modes or [])
    if modes and modes <= {"one_time", "partial"}:
        return f"{amount} one-time"
    return f"{amount}/mo"


async def resolve_addon_catalog(db: AsyncSession, agency_org_id: uuid.UUID) -> dict[str, Any]:
    rows = (
        (
            await db.execute(
                select(OfferAddon).where(
                    OfferAddon.org_id == agency_org_id, OfferAddon.active.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    if rows:
        return {r.key: r for r in rows}
    return {a.key: a for a in offer_catalog.all_addons()}


async def resolve_onetime_catalog(db: AsyncSession, agency_org_id: uuid.UUID) -> dict[str, Any]:
    rows = (
        (
            await db.execute(
                select(OfferOnetimeAddon).where(
                    OfferOnetimeAddon.org_id == agency_org_id, OfferOnetimeAddon.active.is_(True)
                )
            )
        )
        .scalars()
        .all()
    )
    if rows:
        return {r.key: r for r in rows}
    return {a.key: a for a in offer_catalog.all_onetime_addons()}


def _addon_map(catalog: dict[str, Any] | None) -> dict[str, Any]:
    if catalog is not None:
        return catalog
    return {a.key: a for a in offer_catalog.all_addons()}


def _onetime_map(catalog: dict[str, Any] | None) -> dict[str, Any]:
    if catalog is not None:
        return catalog
    return {a.key: a for a in offer_catalog.all_onetime_addons()}


_SEEDED_FLAG = "checkout_offers_seeded"


async def _mark_seeded(db: AsyncSession, agency_org_id: uuid.UUID) -> None:
    org = (
        await db.execute(select(Organization).where(Organization.id == agency_org_id))
    ).scalar_one_or_none()
    if org is None:
        return
    s = dict(org.settings or {})
    if s.get(_SEEDED_FLAG) is True:
        return
    s[_SEEDED_FLAG] = True
    org.settings = s
    await db.flush()


async def _has_seeded_before(db: AsyncSession, agency_org_id: uuid.UUID) -> bool:
    val = (
        await db.execute(select(Organization.settings).where(Organization.id == agency_org_id))
    ).scalar_one_or_none()
    return bool((val or {}).get(_SEEDED_FLAG))


async def _seed_addon_tables(db: AsyncSession, agency_org_id: uuid.UUID) -> None:
    have = set(
        (await db.execute(select(OfferAddon.key).where(OfferAddon.org_id == agency_org_id)))
        .scalars()
        .all()
    )
    for addon in offer_catalog.all_addons():
        if addon.key in have:
            continue
        db.add(
            OfferAddon(
                org_id=agency_org_id, created_by="system", **offer_catalog.catalog_addon_seed(addon)
            )
        )
    have_ot = set(
        (
            await db.execute(
                select(OfferOnetimeAddon.key).where(OfferOnetimeAddon.org_id == agency_org_id)
            )
        )
        .scalars()
        .all()
    )
    for ot in offer_catalog.all_onetime_addons():
        if ot.key in have_ot:
            continue
        db.add(
            OfferOnetimeAddon(
                org_id=agency_org_id, created_by="system", **offer_catalog.catalog_onetime_seed(ot)
            )
        )
    await db.flush()


async def seed_offers(db: AsyncSession, agency_org_id: uuid.UUID) -> list[Offer]:
    existing = (
        (await db.execute(select(Offer).where(Offer.org_id == agency_org_id))).scalars().all()
    )
    by_key = {o.key: o for o in existing}
    for entry in offer_catalog.all_catalog_offers():
        if entry.key in by_key:
            continue
        seed = offer_catalog.catalog_offer_seed(entry)
        row = Offer(org_id=agency_org_id, created_by="system", **seed)
        db.add(row)
        by_key[entry.key] = row
    await db.flush()
    await _seed_addon_tables(db, agency_org_id)
    await _mark_seeded(db, agency_org_id)
    return list(by_key.values())


async def list_offers(db: AsyncSession, agency_org_id: uuid.UUID) -> list[Offer]:
    rows = (
        (
            await db.execute(
                select(Offer)
                .where(Offer.org_id == agency_org_id)
                .order_by(Offer.monthly_cents.desc())
            )
        )
        .scalars()
        .all()
    )
    if not rows and (not await _has_seeded_before(db, agency_org_id)):
        rows = await seed_offers(db, agency_org_id)
        rows = sorted(rows, key=lambda o: o.monthly_cents, reverse=True)
    return list(rows)


async def get_offer(
    db: AsyncSession, offer_id: uuid.UUID, agency_org_id: uuid.UUID
) -> Offer | None:
    return (
        await db.execute(select(Offer).where(Offer.id == offer_id, Offer.org_id == agency_org_id))
    ).scalar_one_or_none()


def offer_to_dict(offer: Offer) -> dict[str, Any]:
    return {
        "id": str(offer.id),
        "key": offer.key,
        "name": offer.name,
        "summary": offer.summary,
        "monthly_cents": offer.monthly_cents,
        "currency": offer.currency,
        "billing_modes": list(offer.billing_modes or []),
        "default_billing_mode": offer_catalog.default_billing_mode(offer.billing_modes or []),
        "funnel_key": offer.funnel_key,
        "guarantee": offer.guarantee,
        "value_stack": list(offer.value_stack or []),
        "active": offer.active,
    }


def _slug_key(name: str, fallback: str = "offer") -> str:
    slug = re.sub("[^a-z0-9]+", "_", (name or "").lower().strip()).strip("_")
    return slug or fallback


async def create_offer(
    db: AsyncSession,
    *,
    agency_org_id: uuid.UUID,
    name: str,
    key: str | None = None,
    summary: str | None = None,
    monthly_cents: int = 0,
    currency: str = "usd",
    billing_modes: list[str] | None = None,
    value_stack: list | None = None,
    guarantee: str | None = None,
    funnel_key: str | None = None,
    created_by: str | None = None,
) -> Offer:
    if not (name or "").strip():
        raise CheckoutError("offer name is required")
    resolved_key = _slug_key(key or name, "offer")
    dupe = (
        await db.execute(
            select(Offer).where(Offer.org_id == agency_org_id, Offer.key == resolved_key)
        )
    ).scalar_one_or_none()
    if dupe is not None:
        raise CheckoutError(f"an offer with key '{resolved_key}' already exists")
    modes = [m for m in billing_modes or [] if m in BILLING_MODES]
    row = Offer(
        org_id=agency_org_id,
        key=resolved_key,
        name=name.strip(),
        summary=summary,
        monthly_cents=int(monthly_cents or 0),
        currency=(currency or "usd").lower(),
        billing_modes=modes,
        value_stack=value_stack or [],
        guarantee=guarantee,
        funnel_key=funnel_key,
        active=True,
        created_by=created_by,
    )
    db.add(row)
    await db.flush()
    await _mark_seeded(db, agency_org_id)
    return row


async def update_offer(
    db: AsyncSession, offer_id: uuid.UUID, agency_org_id: uuid.UUID, *, fields: dict[str, Any]
) -> Offer | None:
    offer = await get_offer(db, offer_id, agency_org_id)
    if offer is None:
        return None
    if "name" in fields and fields["name"] is not None:
        if not str(fields["name"]).strip():
            raise CheckoutError("offer name cannot be blank")
        offer.name = str(fields["name"]).strip()
    if "summary" in fields:
        offer.summary = fields["summary"]
    if "monthly_cents" in fields and fields["monthly_cents"] is not None:
        mc = int(fields["monthly_cents"])
        if mc < 0:
            raise CheckoutError("monthly_cents must be >= 0")
        offer.monthly_cents = mc
    if "billing_modes" in fields and fields["billing_modes"] is not None:
        offer.billing_modes = [m for m in fields["billing_modes"] if m in BILLING_MODES]
    if "value_stack" in fields and fields["value_stack"] is not None:
        offer.value_stack = fields["value_stack"]
    if "guarantee" in fields:
        offer.guarantee = fields["guarantee"]
    if "funnel_key" in fields:
        offer.funnel_key = fields["funnel_key"]
    if "active" in fields and fields["active"] is not None:
        offer.active = bool(fields["active"])
    await db.flush()
    return offer


def addon_row_to_dict(addon: Any) -> dict[str, Any]:
    out = offer_catalog.addon_to_dict(addon)
    out["id"] = str(addon.id) if getattr(addon, "id", None) else None
    out["active"] = bool(getattr(addon, "active", True))
    return out


def onetime_row_to_dict(addon: Any, billing_mode: str | None = None) -> dict[str, Any]:
    out = offer_catalog.onetime_addon_to_dict(addon, billing_mode)
    out["id"] = str(addon.id) if getattr(addon, "id", None) else None
    out["active"] = bool(getattr(addon, "active", True))
    return out


async def list_addons(db: AsyncSession, agency_org_id: uuid.UUID) -> list[Any]:
    cat = await resolve_addon_catalog(db, agency_org_id)
    return list(cat.values())


async def list_onetime_addons(db: AsyncSession, agency_org_id: uuid.UUID) -> list[Any]:
    cat = await resolve_onetime_catalog(db, agency_org_id)
    return list(cat.values())


async def create_addon(
    db: AsyncSession,
    *,
    agency_org_id: uuid.UUID,
    name: str,
    key: str | None = None,
    summary: str | None = None,
    monthly_cents: int = 0,
    allowed_modes: list[str] | None = None,
    onboarding_steps: list[str] | None = None,
    currency: str = "usd",
    created_by: str | None = None,
) -> OfferAddon:
    if not (name or "").strip():
        raise CheckoutError("add-on name is required")
    resolved_key = _slug_key(key or name, "addon")
    dupe = (
        await db.execute(
            select(OfferAddon).where(
                OfferAddon.org_id == agency_org_id, OfferAddon.key == resolved_key
            )
        )
    ).scalar_one_or_none()
    if dupe is not None:
        raise CheckoutError(f"an add-on with key '{resolved_key}' already exists")
    modes = allowed_modes if allowed_modes is not None else list(offer_catalog.ADDON_ALLOWED_MODES)
    row = OfferAddon(
        org_id=agency_org_id,
        key=resolved_key,
        name=name.strip(),
        summary=summary,
        monthly_cents=int(monthly_cents or 0),
        currency=(currency or "usd").lower(),
        allowed_modes=list(modes),
        onboarding_steps=list(onboarding_steps or []),
        active=True,
        created_by=created_by,
    )
    db.add(row)
    await db.flush()
    return row


async def update_addon(
    db: AsyncSession, addon_id: uuid.UUID, agency_org_id: uuid.UUID, *, fields: dict[str, Any]
) -> OfferAddon | None:
    row = (
        await db.execute(
            select(OfferAddon).where(OfferAddon.id == addon_id, OfferAddon.org_id == agency_org_id)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if "name" in fields and fields["name"] is not None:
        if not str(fields["name"]).strip():
            raise CheckoutError("add-on name cannot be blank")
        row.name = str(fields["name"]).strip()
    if "summary" in fields:
        row.summary = fields["summary"]
    if "monthly_cents" in fields and fields["monthly_cents"] is not None:
        mc = int(fields["monthly_cents"])
        if mc < 0:
            raise CheckoutError("monthly_cents must be >= 0")
        row.monthly_cents = mc
    if "allowed_modes" in fields and fields["allowed_modes"] is not None:
        row.allowed_modes = list(fields["allowed_modes"])
    if "onboarding_steps" in fields and fields["onboarding_steps"] is not None:
        row.onboarding_steps = list(fields["onboarding_steps"])
    if "active" in fields and fields["active"] is not None:
        row.active = bool(fields["active"])
    await db.flush()
    return row


async def delete_addon(db: AsyncSession, addon_id: uuid.UUID, agency_org_id: uuid.UUID) -> bool:
    row = (
        await db.execute(
            select(OfferAddon).where(OfferAddon.id == addon_id, OfferAddon.org_id == agency_org_id)
        )
    ).scalar_one_or_none()
    if row is None:
        return False
    await db.delete(row)
    await db.flush()
    return True


async def create_onetime_addon(
    db: AsyncSession,
    *,
    agency_org_id: uuid.UUID,
    name: str,
    key: str | None = None,
    summary: str | None = None,
    amount_cents: int = 0,
    prepay_amount_cents: int = 0,
    prepay_modes: list[str] | None = None,
    assumed_close: str | None = None,
    onboarding_steps: list[str] | None = None,
    currency: str = "usd",
    created_by: str | None = None,
) -> OfferOnetimeAddon:
    if not (name or "").strip():
        raise CheckoutError("upsell name is required")
    resolved_key = _slug_key(key or name, "upsell")
    dupe = (
        await db.execute(
            select(OfferOnetimeAddon).where(
                OfferOnetimeAddon.org_id == agency_org_id, OfferOnetimeAddon.key == resolved_key
            )
        )
    ).scalar_one_or_none()
    if dupe is not None:
        raise CheckoutError(f"an upsell with key '{resolved_key}' already exists")
    modes = prepay_modes if prepay_modes is not None else list(offer_catalog.ONETIME_PREPAY_MODES)
    row = OfferOnetimeAddon(
        org_id=agency_org_id,
        key=resolved_key,
        name=name.strip(),
        summary=summary,
        amount_cents=int(amount_cents or 0),
        prepay_amount_cents=int(prepay_amount_cents or 0),
        currency=(currency or "usd").lower(),
        prepay_modes=list(modes),
        assumed_close=assumed_close,
        onboarding_steps=list(onboarding_steps or []),
        active=True,
        created_by=created_by,
    )
    db.add(row)
    await db.flush()
    return row


async def update_onetime_addon(
    db: AsyncSession, addon_id: uuid.UUID, agency_org_id: uuid.UUID, *, fields: dict[str, Any]
) -> OfferOnetimeAddon | None:
    row = (
        await db.execute(
            select(OfferOnetimeAddon).where(
                OfferOnetimeAddon.id == addon_id, OfferOnetimeAddon.org_id == agency_org_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if "name" in fields and fields["name"] is not None:
        if not str(fields["name"]).strip():
            raise CheckoutError("upsell name cannot be blank")
        row.name = str(fields["name"]).strip()
    if "summary" in fields:
        row.summary = fields["summary"]
    if "amount_cents" in fields and fields["amount_cents"] is not None:
        av = int(fields["amount_cents"])
        if av < 0:
            raise CheckoutError("amount_cents must be >= 0")
        row.amount_cents = av
    if "prepay_amount_cents" in fields and fields["prepay_amount_cents"] is not None:
        pv = int(fields["prepay_amount_cents"])
        if pv < 0:
            raise CheckoutError("prepay_amount_cents must be >= 0")
        row.prepay_amount_cents = pv
    if "prepay_modes" in fields and fields["prepay_modes"] is not None:
        row.prepay_modes = list(fields["prepay_modes"])
    if "assumed_close" in fields:
        row.assumed_close = fields["assumed_close"]
    if "onboarding_steps" in fields and fields["onboarding_steps"] is not None:
        row.onboarding_steps = list(fields["onboarding_steps"])
    if "active" in fields and fields["active"] is not None:
        row.active = bool(fields["active"])
    await db.flush()
    return row


async def delete_onetime_addon(
    db: AsyncSession, addon_id: uuid.UUID, agency_org_id: uuid.UUID
) -> bool:
    row = (
        await db.execute(
            select(OfferOnetimeAddon).where(
                OfferOnetimeAddon.id == addon_id, OfferOnetimeAddon.org_id == agency_org_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return False
    await db.delete(row)
    await db.flush()
    return True


def _mint_token() -> str:
    return secrets.token_urlsafe(32)


async def resolve_contact_for_link(
    db: AsyncSession,
    *,
    agency_org_id: uuid.UUID,
    contact_id: uuid.UUID | None = None,
    opportunity_id: uuid.UUID | None = None,
) -> Contact | None:
    if contact_id is None and opportunity_id is not None:
        opp = (
            await db.execute(
                select(Opportunity).where(
                    Opportunity.id == opportunity_id, Opportunity.org_id == agency_org_id
                )
            )
        ).scalar_one_or_none()
        if opp is None:
            return None
        contact_id = opp.contact_id
    if contact_id is None:
        return None
    return (
        await db.execute(
            select(Contact).where(Contact.id == contact_id, Contact.org_id == agency_org_id)
        )
    ).scalar_one_or_none()


async def create_link(
    db: AsyncSession,
    *,
    agency_org_id: uuid.UUID,
    offer_id: uuid.UUID,
    billing_mode: str | None = None,
    custom_amount_cents: int | None = None,
    addons: list[str] | None = None,
    onetime_addons: list[str] | None = None,
    client_ref: str | None = None,
    prefill_email: str | None = None,
    contact_id: uuid.UUID | None = None,
    created_by: str | None = None,
    expires_at: datetime | None = None,
    onboarding: dict[str, Any] | None = None,
) -> CheckoutLink:
    offer = await get_offer(db, offer_id, agency_org_id)
    if offer is None:
        raise CheckoutError("offer not found")
    if not offer.active:
        raise CheckoutError(f"offer '{offer.key}' is retired and not sellable")
    if not billing_mode:
        billing_mode = offer_catalog.default_billing_mode(offer.billing_modes or [])
    if billing_mode not in BILLING_MODES:
        raise CheckoutError(f"unknown billing_mode '{billing_mode}'")
    if billing_mode not in (offer.billing_modes or []):
        raise CheckoutError(f"offer '{offer.key}' does not support mode '{billing_mode}'")
    if billing_mode == "partial":
        if not custom_amount_cents or custom_amount_cents <= 0:
            raise CheckoutError(
                "partial mode requires a positive custom_amount_cents (the down payment)"
            )
        if custom_amount_cents >= offer.monthly_cents and offer.monthly_cents > 0:
            raise CheckoutError("partial down payment must be less than the offer total")
    addon_catalog = await resolve_addon_catalog(db, agency_org_id)
    clean_addons: list[str] = []
    for ak in addons or []:
        addon = addon_catalog.get(ak)
        if addon is None:
            raise CheckoutError(f"unknown add-on '{ak}'")
        allowed = list(addon.allowed_modes or [])
        if billing_mode not in allowed:
            raise CheckoutError(
                f"add-on '{ak}' is not available on billing mode '{billing_mode}' (supported: {', '.join(allowed)})"
            )
        if ak not in clean_addons:
            clean_addons.append(ak)
    onetime_catalog = await resolve_onetime_catalog(db, agency_org_id)
    clean_onetime: list[str] = []
    for ak in onetime_addons or []:
        if ak not in onetime_catalog:
            raise CheckoutError(f"unknown one-time upsell '{ak}'")
        if ak not in clean_onetime:
            clean_onetime.append(ak)
    clean_onboarding: dict[str, Any] = {}
    if onboarding:
        skip = onboarding.get("skip")
        if isinstance(skip, list):
            clean_onboarding["skip"] = [str(s) for s in skip if isinstance(s, str)]
        prefill = onboarding.get("prefill")
        if isinstance(prefill, dict):
            clean_onboarding["prefill"] = prefill
        ft = onboarding.get("firstTouch") or onboarding.get("first_touch")
        if isinstance(ft, str) and ft.strip():
            clean_onboarding["firstTouch"] = ft.strip()[:500]
    meta: dict[str, Any] = {}
    if clean_onboarding:
        meta["onboarding"] = clean_onboarding
    if contact_id is not None:
        contact = await resolve_contact_for_link(
            db, agency_org_id=agency_org_id, contact_id=contact_id
        )
        if contact is None:
            raise CheckoutError("contact not found")
        meta["contact_id"] = str(contact.id)
        if not (client_ref or "").strip():
            client_ref = (contact.company or contact.full_name or "").strip() or None
        if not (prefill_email or "").strip():
            prefill_email = (contact.email or "").strip() or None
    link = CheckoutLink(
        org_id=agency_org_id,
        token=_mint_token(),
        offer_id=offer.id,
        billing_mode=billing_mode,
        custom_amount_cents=custom_amount_cents,
        client_ref=client_ref or None,
        prefill_email=prefill_email or None,
        created_by=created_by,
        expires_at=expires_at,
        status="active",
        meta=meta,
    )
    if clean_addons:
        link.meta = {**link.meta, "addons": clean_addons}
    if clean_onetime:
        link.meta = {**link.meta, "onetime_addons": clean_onetime}
    db.add(link)
    await db.flush()
    return link


async def list_links(
    db: AsyncSession, agency_org_id: uuid.UUID, *, status: str | None = None
) -> list[tuple[CheckoutLink, Offer]]:
    q = (
        select(CheckoutLink, Offer)
        .join(Offer, Offer.id == CheckoutLink.offer_id)
        .where(CheckoutLink.org_id == agency_org_id)
        .order_by(CheckoutLink.created_at.desc())
    )
    if status:
        q = q.where(CheckoutLink.status == status)
    return [(r[0], r[1]) for r in (await db.execute(q)).all()]


async def list_links_for_client(
    db: AsyncSession, agency_org_id: uuid.UUID, client_org_id: uuid.UUID
) -> list[tuple[CheckoutLink, Offer]]:
    q = (
        select(CheckoutLink, Offer)
        .join(Offer, Offer.id == CheckoutLink.offer_id)
        .where(
            CheckoutLink.org_id == agency_org_id, CheckoutLink.provisioned_org_id == client_org_id
        )
        .order_by(CheckoutLink.created_at.desc())
    )
    return [(r[0], r[1]) for r in (await db.execute(q)).all()]


async def void_link(
    db: AsyncSession, link_id: uuid.UUID, agency_org_id: uuid.UUID
) -> CheckoutLink | None:
    link = (
        await db.execute(
            select(CheckoutLink).where(
                CheckoutLink.id == link_id, CheckoutLink.org_id == agency_org_id
            )
        )
    ).scalar_one_or_none()
    if link is None:
        return None
    if link.status in ("active", "opened", "expired"):
        link.status = "void"
        await db.flush()
    return link


def _is_expired(link: CheckoutLink) -> bool:
    if link.expires_at is None:
        return False
    exp = link.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=UTC)
    return datetime.now(UTC) >= exp


async def resolve_link(db: AsyncSession, token: str, *, lock: bool = False) -> CheckoutLink | None:
    if not token or len(token) < 16:
        return None
    stmt = select(CheckoutLink).where(CheckoutLink.token == token)
    if lock:
        stmt = stmt.with_for_update()
    link = (await db.execute(stmt)).scalar_one_or_none()
    if link is None:
        return None
    if link.status in ("active", "opened") and _is_expired(link):
        link.status = "expired"
        await db.flush()
    return link


async def mark_opened(db: AsyncSession, link: CheckoutLink) -> None:
    if link.status == "active":
        link.status = "opened"
        await db.flush()


async def link_display(db: AsyncSession, link: CheckoutLink) -> dict[str, Any]:
    offer = (await db.execute(select(Offer).where(Offer.id == link.offer_id))).scalar_one_or_none()
    catalog = await resolve_addon_catalog(db, link.org_id)
    onetime_catalog = await resolve_onetime_catalog(db, link.org_id)
    amount_cents = _charge_preview_cents(link, offer, catalog, onetime_catalog)
    attached = _link_addons(link, catalog)
    attached_keys = {a.key for a in attached}
    available = [
        a
        for a in catalog.values()
        if link.billing_mode in (a.allowed_modes or []) and a.key not in attached_keys
    ]
    ot_attached = _link_onetime_addons(link, onetime_catalog)
    ot_attached_keys = {a.key for a in ot_attached}
    ot_available = [a for a in onetime_catalog.values() if a.key not in ot_attached_keys]
    terms = _terms_copy(link, offer, catalog)
    onetime_clause = _onetime_terms_clause(link, onetime_catalog)
    if onetime_clause:
        terms = f"{terms} {onetime_clause}".strip()
    return {
        "status": link.status,
        "billing_mode": link.billing_mode,
        "client_ref": link.client_ref,
        "prefill_email": link.prefill_email,
        "amount_due_now_cents": amount_cents,
        "onetime_charge_cents": _onetime_charge_cents(link, onetime_catalog),
        "payment_method_kind": "us_bank_account" if link.billing_mode in _BANK_MODES else "card",
        "offer": offer_to_dict(offer) if offer else None,
        "addons": [offer_catalog.addon_to_dict(a) for a in attached],
        "available_addons": [offer_catalog.addon_to_dict(a) for a in available],
        "onetime_addons": [
            offer_catalog.onetime_addon_to_dict(a, link.billing_mode) for a in ot_attached
        ],
        "available_onetime_addons": [
            offer_catalog.onetime_addon_to_dict(a, link.billing_mode) for a in ot_available
        ],
        "terms": terms,
    }


def _onetime_terms_clause(link: CheckoutLink, onetime_catalog: dict[str, Any] | None = None) -> str:
    ot = _link_onetime_addons(link, onetime_catalog)
    if not ot:
        return ""
    parts = []
    for a in ot:
        cents = offer_catalog.onetime_addon_price_cents(a, link.billing_mode)
        parts.append(f"${cents / 100:,.0f} one-time for {a.name}")
    return "Plus " + ", ".join(parts) + ", charged today."


def _link_addons(link: CheckoutLink, catalog: dict[str, Any] | None = None) -> list:
    m = _addon_map(catalog)
    keys = (link.meta or {}).get("addons") or []
    return [m[k] for k in keys if k in m]


def _addons_monthly_cents(link: CheckoutLink, catalog: dict[str, Any] | None = None) -> int:
    return sum((a.monthly_cents for a in _link_addons(link, catalog)))


def _merge_client_addons(
    link: CheckoutLink, client_addon_keys: list[str] | None, catalog: dict[str, Any] | None = None
) -> None:
    if not client_addon_keys:
        return
    m = _addon_map(catalog)
    current = list((link.meta or {}).get("addons") or [])
    for ak in client_addon_keys:
        addon = m.get(ak)
        if addon is None:
            raise CheckoutError(f"unknown add-on '{ak}'")
        allowed = list(addon.allowed_modes or [])
        if link.billing_mode not in allowed:
            raise CheckoutError(
                f"add-on '{ak}' is not available on billing mode '{link.billing_mode}' (supported: {', '.join(allowed)})"
            )
        if ak not in current:
            current.append(ak)
    link.meta = {**(link.meta or {}), "addons": current}


def _link_onetime_addons(link: CheckoutLink, catalog: dict[str, Any] | None = None) -> list:
    m = _onetime_map(catalog)
    keys = (link.meta or {}).get("onetime_addons") or []
    return [m[k] for k in keys if k in m]


def _onetime_charge_cents(link: CheckoutLink, catalog: dict[str, Any] | None = None) -> int:
    return sum(
        (
            offer_catalog.onetime_addon_price_cents(a, link.billing_mode)
            for a in _link_onetime_addons(link, catalog)
        )
    )


def _merge_client_onetime_addons(
    link: CheckoutLink, client_keys: list[str] | None, catalog: dict[str, Any] | None = None
) -> None:
    if not client_keys:
        return
    m = _onetime_map(catalog)
    current = list((link.meta or {}).get("onetime_addons") or [])
    for ak in client_keys:
        if ak not in m:
            raise CheckoutError(f"unknown one-time upsell '{ak}'")
        if ak not in current:
            current.append(ak)
    link.meta = {**(link.meta or {}), "onetime_addons": current}


def _charge_preview_cents(
    link: CheckoutLink,
    offer: Offer | None,
    catalog: dict[str, Any] | None = None,
    onetime_catalog: dict[str, Any] | None = None,
) -> int:
    if offer is None:
        return 0
    monthly = offer.monthly_cents
    mode = link.billing_mode
    addon_monthly = _addons_monthly_cents(link, catalog)
    onetime = _onetime_charge_cents(link, onetime_catalog)
    if mode == "monthly":
        core = monthly + addon_monthly
    elif mode == "every_four_weeks":
        core = monthly
    elif mode == "quarterly":
        core = monthly * 3 + addon_monthly
    elif mode == "trial":
        core = 0
    elif mode == "ach":
        core = round((monthly + addon_monthly) * (100 - settings.bank_discount_percent) / 100)
    elif mode == "annual":
        core = monthly * settings.annual_price_multiplier
    elif mode == "partial":
        core = int(link.custom_amount_cents or 0)
    elif mode == "one_time":
        core = monthly
    else:
        core = monthly + addon_monthly
    return core + onetime


def _terms_copy(
    link: CheckoutLink, offer: Offer | None, catalog: dict[str, Any] | None = None
) -> str:
    if offer is None:
        return ""
    m = offer.monthly_cents / 100
    mode = link.billing_mode
    addons = _link_addons(link, catalog)
    addon_mo = sum((a.monthly_cents for a in addons)) / 100
    addon_label = " + ".join((a.name for a in addons))
    if mode == "monthly":
        if addons:
            return f"${m + addon_mo:,.0f}/mo (${m:,.0f} core + ${addon_mo:,.0f} {addon_label}), billed today and monthly."
        return f"${m:,.0f}/mo, billed today and monthly."
    if mode == "every_four_weeks":
        return f"${m:,.0f} every 4 weeks (13 payments a year), billed today and every 4 weeks."
    if mode == "quarterly":
        return f"${m * 3 + addon_mo:,.0f} today. Core monthly billing of ${m:,.0f} starts in {_QUARTERLY_TRIAL_DAYS} days. Monthly add-ons total ${addon_mo:,.0f}."
    if mode == "trial":
        return f"$0 today - {_resolve_trial_days(link)}-day free trial, then ${m:,.0f}/mo."
    if mode == "ach":
        total = (m + addon_mo) * (100 - settings.bank_discount_percent) / 100
        return f"${total:,.0f} by bank transfer, billed monthly."
    if mode == "annual":
        return f"${m * settings.annual_price_multiplier:,.0f} for one year."
    if mode == "partial":
        down = (link.custom_amount_cents or 0) / 100
        bal = max(0.0, m - down)
        return f"${down:,.0f} down today, ${bal:,.0f} balance billed in 30 days."
    if mode == "one_time":
        return f"${m:,.0f} today (one-time). Your payment method will be saved."
    return ""


async def _lookup_user_id_by_email(db: AsyncSession, email: str) -> uuid.UUID | None:
    row = (
        await db.execute(
            text("SELECT id FROM auth.users WHERE lower(email) = lower(:e) LIMIT 1"), {"e": email}
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    return row if isinstance(row, uuid.UUID) else uuid.UUID(str(row))


async def _password_grant(*, email: str, password: str) -> dict[str, Any]:
    base = (getattr(settings, "supabase_url", None) or "").rstrip("/")
    key = getattr(settings, "supabase_anon_key", None) or ""
    if not base or not key:
        raise CheckoutError("cannot verify existing account (grant not configured)")
    url = f"{base}/auth/v1/token?grant_type=password"
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(
                url,
                headers={"apikey": key, "Content-Type": "application/json"},
                json={"email": email, "password": password},
            )
    except httpx.HTTPError as exc:
        raise CheckoutError("could not verify existing account") from exc
    if resp.status_code != 200:
        raise CheckoutError("could not verify existing account")
    data = resp.json() if resp.content else {}
    return data if isinstance(data, dict) else {}


async def ensure_account(
    db: AsyncSession, *, email: str, password: str | None = None
) -> dict[str, Any]:
    if not supabase_admin.is_configured():
        raise CheckoutError("supabase admin not configured (cannot create account)")
    email = email.strip().lower()
    result: dict[str, Any] = {}
    try:
        result = await supabase_admin.create_user(email, password=password)
    except Exception:
        result = {}
    if result.get("id"):
        return {"user_id": str(result["id"]), "created": True, "exists": False}
    if not password:
        raise CheckoutError("existing account requires a password")
    granted = await _password_grant(email=email, password=password)
    user = granted.get("user") if isinstance(granted.get("user"), dict) else {}
    uid = user.get("id") if isinstance(user, dict) else None
    if not uid:
        looked = await _lookup_user_id_by_email(db, email)
        uid = str(looked) if looked else None
    if not uid:
        raise CheckoutError("account exists but could not be resolved")
    return {"user_id": str(uid), "created": False, "exists": True}


def _slugify(name: str) -> str:
    slug = re.sub("[^a-z0-9\\s-]", "", (name or "").lower().strip())
    slug = re.sub("[\\s-]+", "-", slug)
    return slug.strip("-") or "client"


async def _ensure_client_org(
    db: AsyncSession,
    *,
    link: CheckoutLink,
    user_id: uuid.UUID,
    display_name: str,
    agency_org_id: uuid.UUID,
) -> Organization:
    if link.provisioned_org_id:
        existing = (
            await db.execute(select(Organization).where(Organization.id == link.provisioned_org_id))
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    slug = _slugify(display_name) + "-" + uuid.uuid4().hex[:6]
    org = Organization(name=display_name, slug=slug, parent_org_id=agency_org_id)
    db.add(org)
    await db.flush()
    await provision_org(db, org_id=org.id)
    client_set_id = await _client_permission_set_id(db, org.id)
    member = OrgMember(
        org_id=org.id,
        user_id=user_id,
        role="member",
        is_client=True,
        permission_set_id=client_set_id,
    )
    db.add(member)
    await db.flush()
    await _add_agency_owner_members(db, client_org_id=org.id, agency_org_id=agency_org_id)
    await provision_org(db, org_id=org.id)
    link.provisioned_org_id = org.id
    await db.flush()
    return org


async def _client_permission_set_id(db: AsyncSession, org_id: uuid.UUID) -> uuid.UUID | None:
    return (
        await db.execute(
            select(PermissionSet.id).where(
                PermissionSet.org_id == org_id, PermissionSet.name == "Client"
            )
        )
    ).scalar_one_or_none()


async def _add_agency_owner_members(
    db: AsyncSession, *, client_org_id: uuid.UUID, agency_org_id: uuid.UUID
) -> None:
    agency_owner_ids = (
        (
            await db.execute(
                select(OrgMember.user_id).where(
                    OrgMember.org_id == agency_org_id,
                    OrgMember.role == "owner",
                    OrgMember.is_client.is_(False),
                )
            )
        )
        .scalars()
        .all()
    )
    if not agency_owner_ids:
        logger.warning(
            "checkout.no_workspace_owner manager=%s workspace=%s (operator lacks owner access until added)",
            agency_org_id,
            client_org_id,
        )
        return
    existing = set(
        (await db.execute(select(OrgMember.user_id).where(OrgMember.org_id == client_org_id)))
        .scalars()
        .all()
    )
    added = 0
    for uid in agency_owner_ids:
        if uid in existing:
            continue
        db.add(OrgMember(org_id=client_org_id, user_id=uid, role="owner", is_client=False))
        existing.add(uid)
        added += 1
    if added:
        await db.flush()


async def _ensure_customer(sb: StripeBilling, org: Organization, link: CheckoutLink) -> str:
    cust = org.stripe_customer_id or link.meta.get("stripe_customer_id")
    if cust:
        org.stripe_customer_id = cust
        return cust
    created = sb.post(
        "/customers",
        {
            "name": org.name,
            "email": link.meta.get("email"),
            "metadata": {"org_id": str(org.id), "slug": org.slug, "checkout_token": link.token},
        },
        idempotency_key=f"chk:{link.token}:customer",
    )
    org.stripe_customer_id = created["id"]
    return created["id"]


def _run_billing_mode(
    sb: StripeBilling,
    *,
    link: CheckoutLink,
    offer: Offer,
    customer_id: str,
    payment_method_id: str,
    addon_catalog: dict[str, Any] | None = None,
    onetime_catalog: dict[str, Any] | None = None,
) -> dict[str, Any]:
    token = link.token
    mode = link.billing_mode
    monthly = offer.monthly_cents
    if mode == "one_time":
        sb.attach_payment_method(customer_id, payment_method_id)
        pi = sb.charge_now(
            customer_id=customer_id,
            amount_cents=monthly,
            payment_method_id=payment_method_id,
            idempotency_key=f"chk:{token}:charge",
            description=f"{product_settings.app_name} - {offer.name} (one-time activation)",
            payment_method_types=["card"],
            setup_future_usage="off_session",
            off_session=False,
            metadata={"checkout_token": token, "org_id": str(link.provisioned_org_id)},
        )
        return {
            "mode": mode,
            "payment_intent_id": pi.get("id"),
            "payment_intent_status": pi.get("status"),
            "amount_cents": monthly,
            "card_vaulted": True,
            "card_on_file": payment_method_id,
        }
    prices = sb.ensure_catalog_prices(offer.key, monthly)
    monthly_price = prices["monthly_price_id"]
    annual_price = prices["annual_price_id"]
    four_week_price = prices["four_week_price_id"]
    addons = _link_addons(link, addon_catalog)
    addon_price_ids = [sb.ensure_addon_price(a.key, a.monthly_cents) for a in addons]
    addon_monthly_total = sum((a.monthly_cents for a in addons))
    sb.attach_payment_method(customer_id, payment_method_id)
    out: dict[str, Any] = {"mode": mode}
    if mode == "monthly":
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[monthly_price, *addon_price_ids],
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token, "org_id": str(link.provisioned_org_id)},
        )
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
    elif mode == "every_four_weeks":
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[four_week_price],
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token, "org_id": str(link.provisioned_org_id)},
        )
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
        out["every_four_weeks"] = True
    elif mode == "quarterly":
        upfront = monthly * 3 + addon_monthly_total
        desc = f"{product_settings.app_name} - {offer.name}: 3 months upfront"
        if addons:
            desc += " + " + ", ".join((a.name for a in addons)) + " (first month)"
        pi = sb.charge_now(
            customer_id=customer_id,
            amount_cents=upfront,
            payment_method_id=payment_method_id,
            idempotency_key=f"chk:{token}:charge",
            description=desc,
            metadata={"checkout_token": token},
        )
        trial_end = int(time.time()) + _QUARTERLY_TRIAL_DAYS * 86400
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[monthly_price],
            trial_end=trial_end,
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token},
        )
        out["payment_intent_id"] = pi.get("id")
        out["payment_intent_status"] = pi.get("status")
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
        out["first_bill_at"] = trial_end
        if addon_price_ids:
            addon_trial_end = int(time.time()) + _ADDON_FIRST_MONTH_DAYS * 86400
            addon_sub = sb.create_checkout_subscription(
                customer_id=customer_id,
                price_ids=addon_price_ids,
                trial_end=addon_trial_end,
                default_payment_method=payment_method_id,
                idempotency_key=f"chk:{token}:addonsub",
                metadata={"checkout_token": token, "kind": "addon"},
            )
            out["addon_subscription_id"] = addon_sub.get("id")
            out["addon_subscription_status"] = addon_sub.get("status")
            out["addon_first_bill_at"] = addon_trial_end
    elif mode == "trial":
        si = sb.create_checkout_setup_intent(
            customer_id=customer_id,
            payment_method_id=payment_method_id,
            payment_method_types=["card"],
            confirm=True,
            idempotency_key=f"chk:{token}:setup",
        )
        trial_days = _resolve_trial_days(link)
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[monthly_price],
            trial_period_days=trial_days,
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token},
        )
        out["setup_intent_id"] = si.get("id")
        out["setup_intent_status"] = si.get("status")
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
        out["trial_days"] = trial_days
        out["first_bill_at"] = int(time.time()) + trial_days * 86400
    elif mode == "ach":
        coupon = sb.ensure_ach_coupon() if settings.bank_discount_percent else None
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[monthly_price, *addon_price_ids],
            coupon=coupon,
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token},
        )
        out["coupon"] = coupon
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
    elif mode == "annual":
        sub = sb.create_checkout_subscription(
            customer_id=customer_id,
            price_ids=[annual_price],
            default_payment_method=payment_method_id,
            idempotency_key=f"chk:{token}:sub",
            metadata={"checkout_token": token},
        )
        out["subscription_id"] = sub.get("id")
        out["subscription_status"] = sub.get("status")
        out["annual"] = True
    elif mode == "partial":
        down = int(link.custom_amount_cents or 0)
        pi = sb.charge_now(
            customer_id=customer_id,
            amount_cents=down,
            payment_method_id=payment_method_id,
            idempotency_key=f"chk:{token}:charge",
            description=f"{product_settings.app_name} - {offer.name}: down payment",
            metadata={"checkout_token": token},
        )
        out["payment_intent_id"] = pi.get("id")
        out["payment_intent_status"] = pi.get("status")
        balance = max(0, monthly - down)
        if balance > 0:
            inv = sb.schedule_balance_invoice(
                customer_id=customer_id,
                amount_cents=balance,
                idempotency_key=f"chk:{token}:balance",
                description=f"{product_settings.app_name} - {offer.name}: balance due",
                days_until_due=_BALANCE_DUE_DAYS,
            )
            out["balance_invoice_id"] = inv.get("id")
            out["balance_invoice_status"] = inv.get("status")
            out["balance_cents"] = balance
    else:
        raise CheckoutError(f"unsupported billing_mode '{mode}'")
    onetime_cents = _onetime_charge_cents(link, onetime_catalog)
    if onetime_cents > 0:
        names = (
            ", ".join((a.name for a in _link_onetime_addons(link, onetime_catalog)))
            or "one-time upsell"
        )
        opi = sb.charge_now(
            customer_id=customer_id,
            amount_cents=onetime_cents,
            payment_method_id=payment_method_id,
            idempotency_key=f"chk:{token}:onetime",
            description=f"{product_settings.app_name} - {names} (one-time)",
            metadata={"checkout_token": token, "kind": "onetime_upsell"},
        )
        out["onetime_payment_intent_id"] = opi.get("id")
        out["onetime_payment_intent_status"] = opi.get("status")
        out["onetime_cents"] = onetime_cents
    return out


async def _upsert_billing_profile(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    customer_id: str | None,
    billing: dict[str, Any],
    sb: StripeBilling,
) -> None:
    subscription_id = billing.get("subscription_id")
    plan_items: list[dict[str, Any]] = []
    if subscription_id:
        try:
            sub = sb.get(f"/subscriptions/{subscription_id}")
            plan_items = plan_items_from_subscription(sub)
        except StripeError as exc:
            logger.warning(
                "checkout.billing_profile.sub_fetch_failed sub=%s %s",
                subscription_id,
                str(exc)[:200],
            )
    profile = (
        await db.execute(select(BillingProfile).where(BillingProfile.org_id == org_id))
    ).scalar_one_or_none()
    if profile is None:
        profile = BillingProfile(org_id=org_id)
        db.add(profile)
    profile.stripe_customer_id = customer_id
    profile.stripe_subscription_id = subscription_id
    profile.plan = {"items": plan_items}
    profile.status = "active"
    await db.flush()


async def _persist_onboarding_funnel(
    db: AsyncSession,
    org: Organization,
    offer: Offer,
    link: CheckoutLink,
    addon_catalog: dict[str, Any] | None = None,
    onetime_catalog: dict[str, Any] | None = None,
) -> None:
    funnel_key = offer.funnel_key or "basic"
    addons = _link_addons(link, addon_catalog)
    onetime = _link_onetime_addons(link, onetime_catalog)
    addon_keys = [a.key for a in addons] + [a.key for a in onetime]
    addon_steps = [step for a in addons for step in a.onboarding_steps] + [
        step for a in onetime for step in a.onboarding_steps
    ]
    onboarding_override = (link.meta or {}).get("onboarding") or {}
    settings_obj = dict(org.settings or {})
    settings_obj["onboarding_funnel"] = funnel_key
    settings_obj["onboarding_offer_key"] = offer.key
    if addon_keys:
        settings_obj["onboarding_addons"] = addon_keys
        settings_obj["onboarding_addon_steps"] = addon_steps
    if onboarding_override:
        settings_obj["onboarding_override"] = onboarding_override
    org.settings = settings_obj
    intake = (
        await db.execute(select(OnboardingIntake).where(OnboardingIntake.org_id == org.id))
    ).scalar_one_or_none()
    prefill = onboarding_override.get("prefill") if isinstance(onboarding_override, dict) else None
    if intake is None:
        base_data: dict[str, Any] = {
            "funnel_key": funnel_key,
            "offer_key": offer.key,
            "addons": addon_keys,
            "addon_steps": addon_steps,
            "steps": {},
        }
        if onboarding_override:
            base_data["onboarding"] = onboarding_override
        if isinstance(prefill, dict):
            base_data.update(prefill)
        intake = OnboardingIntake(org_id=org.id, data=base_data, submitted=False)
        db.add(intake)
    else:
        data = dict(intake.data or {})
        data.setdefault("funnel_key", funnel_key)
        data.setdefault("offer_key", offer.key)
        if addon_keys:
            data["addons"] = addon_keys
            data["addon_steps"] = addon_steps
        if onboarding_override:
            data["onboarding"] = onboarding_override
        if isinstance(prefill, dict):
            for k, v in prefill.items():
                data.setdefault(k, v)
        intake.data = data
    await db.flush()


def _dashboard_url() -> str:
    return settings.checkout_landing_path or settings.checkout_landing_url


async def complete_checkout(
    db: AsyncSession,
    *,
    token: str,
    payment_method_id: str | None,
    email: str | None = None,
    password: str | None = None,
    agency_org_id: uuid.UUID,
    client_addon_keys: list[str] | None = None,
    client_onetime_keys: list[str] | None = None,
) -> dict[str, Any]:
    link = await resolve_link(db, token, lock=True)
    if link is None:
        raise CheckoutError("invalid checkout link")
    eff_email = (email or "").strip().lower()
    if not eff_email or not password:
        raise CheckoutError("email and password required")
    if link.status == "paid":
        grant = await _password_grant(email=eff_email, password=password)
        user_id = (grant.get("user") or {}).get("id")
        if not user_id or str(user_id) != (link.meta or {}).get("supabase_user_id"):
            raise CheckoutError("could not verify checkout account")
        return _completion_payload(link)
    if link.status in ("expired", "void"):
        raise CheckoutError(f"checkout link is {link.status}")
    offer = (await db.execute(select(Offer).where(Offer.id == link.offer_id))).scalar_one_or_none()
    if offer is None:
        raise CheckoutError("offer not found")
    addon_catalog = await resolve_addon_catalog(db, agency_org_id)
    onetime_catalog = await resolve_onetime_catalog(db, agency_org_id)
    _merge_client_addons(link, client_addon_keys, addon_catalog)
    _merge_client_onetime_addons(link, client_onetime_keys, onetime_catalog)
    account = await ensure_account(db, email=eff_email, password=password)
    user_id_str = account["user_id"]
    user_id = uuid.UUID(user_id_str)
    display_name = (link.client_ref or eff_email.split("@")[0] or "Client").strip()
    org = await _ensure_client_org(
        db, link=link, user_id=user_id, display_name=display_name, agency_org_id=agency_org_id
    )
    meta = dict(link.meta or {})
    meta.update({"email": eff_email, "supabase_user_id": user_id_str})
    link.meta = meta
    await db.flush()
    if not payment_method_id:
        raise CheckoutError("payment_method_id required to complete checkout")
    sb = StripeBilling()
    sb.assert_test_mode()
    customer_id = await _ensure_customer(sb, org, link)
    try:
        billing = _run_billing_mode(
            sb,
            link=link,
            offer=offer,
            customer_id=customer_id,
            payment_method_id=payment_method_id,
            addon_catalog=addon_catalog,
            onetime_catalog=onetime_catalog,
        )
    except StripeError as exc:
        logger.warning("checkout.stripe_error token=%s %s", token[:8], str(exc)[:300])
        raise CheckoutError(f"payment failed: {str(exc)[:200]}")
    await _upsert_billing_profile(
        db, org_id=org.id, customer_id=customer_id, billing=billing, sb=sb
    )
    await _persist_onboarding_funnel(db, org, offer, link, addon_catalog, onetime_catalog)
    try:
        from src.services.welcome_email import send_welcome_email

        await send_welcome_email(db, org, eff_email)
    except Exception:
        logger.warning("checkout.welcome_email_failed token=%s", token[:8])
    db.add(
        Activity(
            org_id=org.id,
            kind="billing_invoice",
            body=f"Checkout completed - {offer.name} ({link.billing_mode})",
            meta={
                "checkout_token": token,
                "billing_mode": link.billing_mode,
                "stripe_customer_id": customer_id,
                **{k: v for k, v in billing.items() if v is not None},
            },
            actor="system",
            provider_message_id=f"checkout:{token}",
        )
    )
    meta = dict(link.meta or {})
    meta.update(
        {
            "stripe_customer_id": customer_id,
            "payment_method_id": payment_method_id,
            "billing": billing,
            "funnel_key": offer.funnel_key,
            "completed_at": datetime.now(UTC).isoformat(),
        }
    )
    link.meta = meta
    link.status = "paid"
    await db.flush()
    try:
        from src.services.proposal_pricing import DEAL_ALERTS_CHANNEL, dollars
        from src.services.team_chat_notify import notify_team

        extras = [a.name for a in _link_addons(link, addon_catalog)]
        extras += [a.name for a in _link_onetime_addons(link, onetime_catalog)]
        who = link.client_ref or eff_email
        title = f"Payment received - {who}"
        card = {
            "fallback": title,
            "color": "#36a64f",
            "title": title,
            "text": f"{offer.name} checked out ({link.billing_mode}).",
            "fields": [
                {"short": True, "title": "Offer", "value": offer.name},
                {"short": True, "title": "Mode", "value": link.billing_mode},
                {
                    "short": True,
                    "title": "Amount",
                    "value": dollars(
                        _charge_preview_cents(link, offer, addon_catalog, onetime_catalog)
                    ),
                },
                {"short": True, "title": "Add-ons + upsells", "value": ", ".join(extras) or "-"},
                {"short": True, "title": "Provisioned org", "value": org.name or str(org.id)},
            ],
        }
        await notify_team(channel=DEAL_ALERTS_CHANNEL, text=title, attachments=[card])
    except Exception:
        logger.warning("checkout.deal_alert_failed token=%s", token[:8])
    return _completion_payload(link)


def _completion_payload(link: CheckoutLink) -> dict[str, Any]:
    meta = link.meta or {}
    return {
        "status": "paid",
        "org_id": str(link.provisioned_org_id) if link.provisioned_org_id else None,
        "funnel_key": meta.get("funnel_key"),
        "dashboard_url": _dashboard_url(),
        "stripe_customer_id": meta.get("stripe_customer_id"),
        "billing": meta.get("billing") or {},
    }
