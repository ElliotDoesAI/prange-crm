from __future__ import annotations
import uuid
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services import checkout as checkout_svc
from src.services.commercial import checkout_admin as checkout_admin_app

router = APIRouter(prefix="/checkout", tags=["checkout"])


def _public_url(token: str) -> str:
    base = (settings.checkout_public_base_url or "https://example.com").rstrip("/")
    return f"{base}/checkout/{token}"


def _link_summary(link, offer, *, with_url: bool = True, contact=None) -> dict:
    meta = link.meta or {}
    return {
        "id": str(link.id),
        "token": link.token,
        "url": _public_url(link.token) if with_url else None,
        "offer_id": str(link.offer_id),
        "offer_name": offer.name if offer else None,
        "offer_key": offer.key if offer else None,
        "billing_mode": link.billing_mode,
        "custom_amount_cents": link.custom_amount_cents,
        "status": link.status,
        "client_ref": link.client_ref,
        "prefill_email": link.prefill_email,
        "contact_id": meta.get("contact_id"),
        "contact_name": contact.company or contact.full_name or None
        if contact is not None
        else None,
        "created_by": link.created_by,
        "addons": (link.meta or {}).get("addons") or [],
        "onetime_addons": (link.meta or {}).get("onetime_addons") or [],
        "provisioned_org_id": str(link.provisioned_org_id) if link.provisioned_org_id else None,
        "expires_at": link.expires_at.isoformat() if link.expires_at else None,
        "created_at": link.created_at.isoformat() if link.created_at else None,
    }


class CreateLinkRequest(BaseModel):
    offer_id: uuid.UUID
    billing_mode: str | None = Field(default=None)
    custom_amount_cents: int | None = Field(default=None, ge=0)
    addons: list[str] | None = Field(default=None)
    onetime_addons: list[str] | None = Field(default=None)
    client_ref: str | None = Field(default=None, max_length=255)
    prefill_email: str | None = Field(default=None, max_length=255)
    contact_id: uuid.UUID | None = Field(default=None)
    opportunity_id: uuid.UUID | None = Field(default=None)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)
    onboarding: dict | None = Field(default=None)


class CreateOfferRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    key: str | None = Field(default=None, max_length=60)
    summary: str | None = None
    monthly_cents: int = Field(default=0, ge=0)
    currency: str = Field(default="usd", max_length=8)
    billing_modes: list[str] | None = Field(default=None)
    value_stack: list | None = Field(default=None)
    guarantee: str | None = None
    funnel_key: str | None = Field(default=None, max_length=60)
    pricing_summary: str | None = Field(default=None, max_length=500)


class UpdateOfferRequest(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    summary: str | None = None
    monthly_cents: int | None = Field(default=None, ge=0)
    billing_modes: list[str] | None = None
    value_stack: list | None = None
    guarantee: str | None = None
    funnel_key: str | None = Field(default=None, max_length=60)
    active: bool | None = None
    pricing_summary: str | None = Field(default=None, max_length=500)


class CreateAddonRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    key: str | None = Field(default=None, max_length=60)
    summary: str | None = None
    monthly_cents: int = Field(default=0, ge=0)
    allowed_modes: list[str] | None = None
    onboarding_steps: list[str] | None = None
    currency: str = Field(default="usd", max_length=8)


class UpdateAddonRequest(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    summary: str | None = None
    monthly_cents: int | None = Field(default=None, ge=0)
    allowed_modes: list[str] | None = None
    onboarding_steps: list[str] | None = None
    active: bool | None = None


class CreateOnetimeRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    key: str | None = Field(default=None, max_length=60)
    summary: str | None = None
    amount_cents: int = Field(default=0, ge=0)
    prepay_amount_cents: int = Field(default=0, ge=0)
    prepay_modes: list[str] | None = None
    assumed_close: str | None = None
    onboarding_steps: list[str] | None = None
    currency: str = Field(default="usd", max_length=8)


class UpdateOnetimeRequest(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    summary: str | None = None
    amount_cents: int | None = Field(default=None, ge=0)
    prepay_amount_cents: int | None = Field(default=None, ge=0)
    prepay_modes: list[str] | None = None
    assumed_close: str | None = None
    onboarding_steps: list[str] | None = None
    active: bool | None = None


@router.get("/payment-status")
async def payment_status(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await checkout_admin_app(bind_scope(db, org)).payment_status()


@router.get("/offers")
async def list_offers(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await checkout_admin_app(bind_scope(db, org)).list_catalog()


@router.post("/offers/seed")
async def seed_offers(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        offers = await checkout_admin_app(bind_scope(db, org)).seed_offers()
    return {"offers": [checkout_svc.offer_to_dict(offer) for offer in offers]}


@router.delete("/offers/{offer_id}")
async def delete_offer(
    offer_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await checkout_admin_app(bind_scope(db, org)).delete_offer(offer_id)
    return {"deleted": True, "id": str(offer_id)}


@router.get("/links")
async def list_links(
    status: str | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await checkout_admin_app(bind_scope(db, org)).list_links(status)
    return {"links": [_link_summary(item.link, item.offer, contact=item.contact) for item in rows]}


@router.post("/links", status_code=201)
async def create_link(
    body: CreateLinkRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        created = await checkout_admin_app(bind_scope(db, org)).create_link(body.model_dump())
    return _link_summary(created.link, created.offer, contact=created.contact)


@router.get("/clients/{client_org_id}")
async def client_checkout_overview(
    client_org_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        overview = await checkout_admin_app(bind_scope(db, org)).client_overview(client_org_id)
    return {
        "client_org_id": overview["client_org_id"],
        "links": [_link_summary(item.link, item.offer) for item in overview["rows"]],
        "offers": [checkout_svc.offer_to_dict(offer) for offer in overview["offers"]],
    }


@router.post("/links/{link_id}/void")
async def void_link(
    link_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        voided = await checkout_admin_app(bind_scope(db, org)).void_link(link_id)
    return _link_summary(voided.link, voided.offer, contact=voided.contact)


@router.post("/offers", status_code=201)
async def create_offer(
    body: CreateOfferRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        app = checkout_admin_app(bind_scope(db, org))
        offer = await app.create_offer(body.model_dump())
        return await app.offer_out(offer)


@router.patch("/offers/{offer_id}")
async def update_offer(
    offer_id: uuid.UUID,
    body: UpdateOfferRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        app = checkout_admin_app(bind_scope(db, org))
        offer = await app.update_offer(offer_id, body.model_dump(exclude_unset=True))
        return await app.offer_out(offer)


@router.post("/offer-addons", status_code=201)
async def create_offer_addon(
    body: CreateAddonRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        addon = await checkout_admin_app(bind_scope(db, org)).create_addon(body.model_dump())
    return checkout_svc.addon_row_to_dict(addon)


@router.patch("/offer-addons/{addon_id}")
async def update_offer_addon(
    addon_id: uuid.UUID,
    body: UpdateAddonRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        addon = await checkout_admin_app(bind_scope(db, org)).update_addon(
            addon_id, body.model_dump(exclude_unset=True)
        )
    return checkout_svc.addon_row_to_dict(addon)


@router.delete("/offer-addons/{addon_id}")
async def delete_offer_addon(
    addon_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await checkout_admin_app(bind_scope(db, org)).delete_addon(addon_id)
    return {"deleted": True, "id": str(addon_id)}


@router.post("/offer-onetime-addons", status_code=201)
async def create_offer_onetime_addon(
    body: CreateOnetimeRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        upsell = await checkout_admin_app(bind_scope(db, org)).create_onetime(body.model_dump())
    return checkout_svc.onetime_row_to_dict(upsell)


@router.patch("/offer-onetime-addons/{addon_id}")
async def update_offer_onetime_addon(
    addon_id: uuid.UUID,
    body: UpdateOnetimeRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        upsell = await checkout_admin_app(bind_scope(db, org)).update_onetime(
            addon_id, body.model_dump(exclude_unset=True)
        )
    return checkout_svc.onetime_row_to_dict(upsell)


@router.delete("/offer-onetime-addons/{addon_id}")
async def delete_offer_onetime_addon(
    addon_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await checkout_admin_app(bind_scope(db, org)).delete_onetime(addon_id)
    return {"deleted": True, "id": str(addon_id)}


enforce_module(router, "billing")
