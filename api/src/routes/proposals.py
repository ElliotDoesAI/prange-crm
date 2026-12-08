from __future__ import annotations
import hmac
import uuid
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.proposal import Proposal
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.commercial import checkout_token
from src.services.commercial import proposal_webhook as proposal_webhook_app
from src.services.commercial import proposals as proposal_app

proposals_router = APIRouter(tags=["proposals"])
docuseal_webhook_router = APIRouter(tags=["proposals"])


class CreateProposalRequest(BaseModel):
    contact_id: uuid.UUID = Field(..., description="Prospect contact to send to")
    template_id: int | None = Field(
        default=None, description="DocuSeal template id (defaults to the master service agreement)"
    )
    opportunity_id: uuid.UUID | None = Field(default=None)
    fields: dict[str, str] = Field(default_factory=dict)
    pricing: dict = Field(default_factory=dict)
    send_email: bool = Field(default=True, description="Have DocuSeal email the signer")


class GenerateProposalRequest(BaseModel):
    contact_id: uuid.UUID = Field(..., description="Prospect contact (must have an email)")
    offer_id: uuid.UUID = Field(..., description="A live crm.offers row (org-scoped, active)")
    billing_mode: str | None = Field(default=None)
    addons: list[str] = Field(default_factory=list)
    onetime_addons: list[str] = Field(default_factory=list)
    custom_amount_cents: int | None = Field(default=None, ge=0)
    opportunity_id: uuid.UUID | None = Field(default=None)
    prospect_name: str | None = Field(default=None)
    company: str | None = Field(default=None)
    start_date: str | None = Field(default=None)
    send_email: bool = Field(default=False)


class ProposalOut(BaseModel):
    id: uuid.UUID
    contact_id: uuid.UUID
    opportunity_id: uuid.UUID | None = None
    docuseal_template_id: int | None = None
    docuseal_submission_id: int | None = None
    docuseal_slug: str | None = None
    status: str
    sent_at: str | None = None
    signed_at: str | None = None
    signing_url: str | None = None
    checkout_url: str | None = None
    checkout_paid: bool | None = None
    paid_not_signed: bool = False
    signed_not_paid: bool = False
    urls: dict | None = None
    pricing: dict | None = None
    meta: dict | None = None
    created_at: str | None = None


def _to_out(p: Proposal, paid_map: dict[str, bool] | None = None) -> ProposalOut:
    urls = p.urls or {}
    token = checkout_token(p)
    checkout_paid: bool | None = None
    if token and paid_map is not None and (token in paid_map):
        checkout_paid = paid_map[token]
    signed = p.status == "signed"
    return ProposalOut(
        id=p.id,
        contact_id=p.contact_id,
        opportunity_id=p.opportunity_id,
        docuseal_template_id=p.docuseal_template_id,
        docuseal_submission_id=p.docuseal_submission_id,
        docuseal_slug=p.docuseal_slug,
        status=p.status,
        sent_at=p.sent_at.isoformat() if p.sent_at else None,
        signed_at=p.signed_at.isoformat() if p.signed_at else None,
        signing_url=urls.get("signing_url"),
        checkout_url=urls.get("checkout_url"),
        checkout_paid=checkout_paid,
        paid_not_signed=bool(checkout_paid) and (not signed),
        signed_not_paid=signed and checkout_paid is False,
        urls=p.urls,
        pricing=p.pricing,
        meta={k: v for k, v in (p.meta or {}).items() if k not in {"two_party", "crm_auto_signed"}},
        created_at=p.created_at.isoformat() if p.created_at else None,
    )


@proposals_router.get("/proposals/offers")
async def list_offers(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        return await proposal_app(bind_scope(db, org)).list_offers()


@proposals_router.post("/proposals/generate", response_model=ProposalOut)
async def generate_proposal(
    payload: GenerateProposalRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ProposalOut:
    with http_errors():
        bundle = await proposal_app(bind_scope(db, org)).generate(payload.model_dump())
    return _to_out(bundle.proposal, bundle.paid_map)


@proposals_router.post("/proposals", response_model=ProposalOut)
async def create_proposal(
    payload: CreateProposalRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ProposalOut:
    with http_errors():
        proposal = await proposal_app(bind_scope(db, org)).create(payload.model_dump())
    return _to_out(proposal)


@proposals_router.get("/proposals", response_model=list[ProposalOut])
async def list_proposals(
    org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> list[ProposalOut]:
    with http_errors():
        rows, paid_map = await proposal_app(bind_scope(db, org)).list_all()
    return [_to_out(item, paid_map) for item in rows]


@proposals_router.get("/proposals/{proposal_id}", response_model=ProposalOut)
async def get_proposal(
    proposal_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> ProposalOut:
    with http_errors():
        bundle = await proposal_app(bind_scope(db, org)).get(proposal_id)
    return _to_out(bundle.proposal, bundle.paid_map)


@proposals_router.post("/proposals/{proposal_id}/send-email")
async def send_proposal_email(
    proposal_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await proposal_app(bind_scope(db, org)).send_email(proposal_id)


@proposals_router.get("/contacts/{contact_id}/proposals", response_model=list[ProposalOut])
async def list_contact_proposals(
    contact_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> list[ProposalOut]:
    with http_errors():
        rows, paid_map = await proposal_app(bind_scope(db, org)).list_for_contact(contact_id)
    return [_to_out(item, paid_map) for item in rows]


def _webhook_secret() -> str:
    return settings.docuseal_webhook_secret or ""


@docuseal_webhook_router.post("/webhooks/docuseal")
async def docuseal_webhook(
    payload: dict,
    db: AsyncSession = Depends(get_db),
    x_crm_secret: str | None = Header(default=None),
) -> dict:
    expected = _webhook_secret()
    provided = x_crm_secret
    if (
        not expected
        or not provided
        or (not hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8")))
    ):
        raise HTTPException(status_code=401, detail="bad shared secret")
    with http_errors():
        return await proposal_webhook_app(db).ingest(payload)


enforce_module(proposals_router, "proposals")
