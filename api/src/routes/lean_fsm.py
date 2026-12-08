from __future__ import annotations
import uuid
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, File, Form, Header, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.models.lean_fsm import ClientInvoice, Job, JobVisit, PriceBookItem, Quote
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.sales_delivery import invoices as invoice_app
from src.services.sales_delivery import jobs as job_app
from src.services.sales_delivery import price_book as price_book_app
from src.services.sales_delivery import quotes as quote_app

router = APIRouter(tags=["lean-fsm"])
UTC = timezone.utc


class PriceBookItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = None
    kind: str = "service"
    unit: str = "each"
    unit_price_cents: int = Field(default=0, ge=0)
    currency: str = "usd"
    tax_rate_bp: int = Field(default=0, ge=0, le=100000)
    active: bool = True


class PriceBookItemUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=255)
    description: str | None = None
    kind: str | None = None
    unit: str | None = None
    unit_price_cents: int | None = Field(default=None, ge=0)
    currency: str | None = None
    tax_rate_bp: int | None = Field(default=None, ge=0, le=100000)
    active: bool | None = None


def _price_item_out(p: PriceBookItem) -> dict:
    return {
        "id": str(p.id),
        "name": p.name,
        "description": p.description,
        "kind": p.kind,
        "unit": p.unit,
        "unit_price_cents": p.unit_price_cents,
        "currency": p.currency,
        "tax_rate_bp": p.tax_rate_bp,
        "active": p.active,
    }


@router.get("/price-book")
async def list_price_book(
    active: bool | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await price_book_app(bind_scope(db, org)).list(active)
    return {"items": [_price_item_out(p) for p in rows]}


@router.post("/price-book", status_code=201)
async def create_price_book_item(
    body: PriceBookItemIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        item = await price_book_app(bind_scope(db, org)).create(body.model_dump())
    return _price_item_out(item)


@router.patch("/price-book/{item_id}")
async def update_price_book_item(
    item_id: uuid.UUID,
    body: PriceBookItemUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        item = await price_book_app(bind_scope(db, org)).update(
            item_id, body.model_dump(exclude_unset=True)
        )
    return _price_item_out(item)


@router.delete("/price-book/{item_id}", status_code=204)
async def delete_price_book_item(
    item_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> None:
    with http_errors():
        await price_book_app(bind_scope(db, org)).delete(item_id)


class LineItemIn(BaseModel):
    price_book_item_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=255)
    qty: int = Field(default=1, ge=0)
    unit_price_cents: int = Field(default=0, ge=0)
    tax_rate_bp: int = Field(default=0, ge=0, le=100000)
    description: str | None = None
    unit: str | None = None


class QuoteCreate(BaseModel):
    contact_id: uuid.UUID
    opportunity_id: uuid.UUID | None = None
    title: str | None = None
    line_items: list[LineItemIn] = Field(default_factory=list)
    valid_until: date | None = None
    currency: str = "usd"


class QuoteUpdate(BaseModel):
    title: str | None = None
    line_items: list[LineItemIn] | None = None
    valid_until: date | None = None


def _quote_out(q: Quote) -> dict:
    return {
        "id": str(q.id),
        "contact_id": str(q.contact_id),
        "opportunity_id": str(q.opportunity_id) if q.opportunity_id else None,
        "number": q.number,
        "title": q.title,
        "status": q.status,
        "line_items": q.line_items,
        "subtotal_cents": q.subtotal_cents,
        "tax_cents": q.tax_cents,
        "total_cents": q.total_cents,
        "currency": q.currency,
        "valid_until": q.valid_until.isoformat() if q.valid_until else None,
        "sent_at": q.sent_at.isoformat() if q.sent_at else None,
        "approved_at": q.approved_at.isoformat() if q.approved_at else None,
        "declined_at": q.declined_at.isoformat() if q.declined_at else None,
        "docuseal_submission_id": q.docuseal_submission_id,
        "docuseal_slug": q.docuseal_slug,
        "meta": q.meta,
    }


@router.get("/quotes")
async def list_quotes(
    status: str | None = None,
    contact_id: uuid.UUID | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await quote_app(bind_scope(db, org)).list(status=status, contact_id=contact_id)
    return {"items": [_quote_out(q) for q in rows]}


@router.post("/quotes", status_code=201)
async def create_quote(
    body: QuoteCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump()
    payload["line_items"] = [item.model_dump() for item in body.line_items]
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).create(payload)
    return _quote_out(quote)


@router.get("/quotes/{quote_id}")
async def get_quote(
    quote_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).get(quote_id)
    return _quote_out(quote)


@router.patch("/quotes/{quote_id}")
async def update_quote(
    quote_id: uuid.UUID,
    body: QuoteUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    data = body.model_dump(exclude_unset=True)
    if body.line_items is not None:
        data["line_items"] = [item.model_dump() for item in body.line_items]
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).update(quote_id, data)
    return _quote_out(quote)


@router.delete("/quotes/{quote_id}", dependencies=[Depends(require_not_client)])
async def delete_quote(
    quote_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await quote_app(bind_scope(db, org)).delete(quote_id)
    return {"deleted": True, "id": str(quote_id)}


@router.post("/quotes/{quote_id}/send")
async def send_quote(
    quote_id: uuid.UUID,
    template_id: int | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).send(quote_id, template_id)
    return _quote_out(quote)


@router.post("/quotes/{quote_id}/approve")
async def approve_quote(
    quote_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).approve(quote_id)
    return _quote_out(quote)


@router.post("/quotes/{quote_id}/decline")
async def decline_quote(
    quote_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        quote = await quote_app(bind_scope(db, org)).decline(quote_id)
    return _quote_out(quote)


class ConvertQuoteRequest(BaseModel):
    title: str | None = None
    address: str | None = None
    notes: str | None = None


@router.post("/quotes/{quote_id}/convert", status_code=201)
async def convert_quote_to_job(
    quote_id: uuid.UUID,
    body: ConvertQuoteRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        job = await quote_app(bind_scope(db, org)).convert(quote_id, body.model_dump())
    return _job_out(job)


class JobCreate(BaseModel):
    contact_id: uuid.UUID
    quote_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=255)
    address: str | None = None
    notes: str | None = None
    recurrence: dict | None = None


class JobUpdate(BaseModel):
    title: str | None = None
    status: str | None = None
    address: str | None = None
    notes: str | None = None
    recurrence: dict | None = None


def _job_out(j: Job) -> dict:
    return {
        "id": str(j.id),
        "contact_id": str(j.contact_id),
        "quote_id": str(j.quote_id) if j.quote_id else None,
        "title": j.title,
        "status": j.status,
        "address": j.address,
        "notes": j.notes,
        "recurrence": j.recurrence,
    }


def _visit_out(v: JobVisit) -> dict:
    return {
        "id": str(v.id),
        "job_id": str(v.job_id),
        "assigned_member_user_id": str(v.assigned_member_user_id)
        if v.assigned_member_user_id
        else None,
        "booking_id": str(v.booking_id) if v.booking_id else None,
        "title": v.title,
        "status": v.status,
        "start": v.start_utc.astimezone(UTC).isoformat(),
        "end": v.end_utc.astimezone(UTC).isoformat(),
        "timezone": v.timezone,
        "occurrence_key": v.occurrence_key,
        "notes": v.notes,
        "photos": list(v.photos or []),
        "checklist": list(v.checklist or []),
        "completed_at": v.completed_at.astimezone(UTC).isoformat() if v.completed_at else None,
        "completed_by": v.completed_by,
    }


def _visit_field_out(v: JobVisit, job: Job, contact_name: str | None) -> dict:
    out = _visit_out(v)
    out.update(
        {
            "job_title": job.title,
            "job_status": job.status,
            "address": job.address,
            "contact_id": str(job.contact_id),
            "contact_name": contact_name,
        }
    )
    return out


@router.get("/jobs/dispatch")
async def jobs_dispatch(
    date_str: str | None = Query(default=None, alias="date"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await job_app(bind_scope(db, org)).dispatch(date_str)


@router.post("/jobs/dispatch/optimize")
async def jobs_dispatch_optimize(
    date_str: str | None = Query(default=None, alias="date"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await job_app(bind_scope(db, org)).optimize(date_str)


@router.get("/jobs")
async def list_jobs(
    status: str | None = None,
    contact_id: uuid.UUID | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await job_app(bind_scope(db, org)).list(status=status, contact_id=contact_id)
    return {"items": [_job_out(j) for j in rows]}


@router.post("/jobs", status_code=201)
async def create_job(
    body: JobCreate, org: OrgContext = Depends(get_current_org), db: AsyncSession = Depends(get_db)
) -> dict:
    with http_errors():
        job = await job_app(bind_scope(db, org)).create(body.model_dump())
    return _job_out(job)


@router.get("/jobs/{job_id}")
async def get_job(
    job_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        job = await job_app(bind_scope(db, org)).get(job_id)
    return _job_out(job)


@router.patch("/jobs/{job_id}")
async def update_job(
    job_id: uuid.UUID,
    body: JobUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        job = await job_app(bind_scope(db, org)).update(job_id, body.model_dump(exclude_unset=True))
    return _job_out(job)


@router.delete("/jobs/{job_id}", dependencies=[Depends(require_not_client)])
async def delete_job(
    job_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await job_app(bind_scope(db, org)).delete(job_id)
    return {"deleted": True, "id": str(job_id)}


@router.get("/jobs/{job_id}/visits")
async def list_visits(
    job_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await job_app(bind_scope(db, org)).list_visits(job_id)
    return {"items": [_visit_out(v) for v in rows]}


class VisitScheduleRequest(BaseModel):
    start: datetime
    duration_min: int = Field(default=60, ge=1, le=1440)
    assigned_member_user_id: uuid.UUID | None = None
    timezone: str = "UTC"
    horizon_days: int = Field(default=56, ge=1, le=365)


@router.post("/jobs/{job_id}/visits", status_code=201, dependencies=[Depends(require_not_client)])
async def schedule_visits(
    job_id: uuid.UUID,
    body: VisitScheduleRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await job_app(bind_scope(db, org)).schedule_visits(
            job_id,
            start=body.start,
            duration_min=body.duration_min,
            member_id=body.assigned_member_user_id,
            timezone_name=body.timezone,
            horizon_days=body.horizon_days,
        )


class ChecklistItemIn(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    done: bool = False
    note: str | None = Field(default=None, max_length=500)


class VisitUpdate(BaseModel):
    status: str | None = None
    notes: str | None = None
    assigned_member_user_id: uuid.UUID | None = None
    checklist: list[ChecklistItemIn] | None = None


@router.get("/jobs/{job_id}/visits/{visit_id}")
async def get_visit(
    job_id: uuid.UUID,
    visit_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        visit = await job_app(bind_scope(db, org)).get_visit(job_id, visit_id)
    return _visit_out(visit)


@router.patch("/jobs/{job_id}/visits/{visit_id}", dependencies=[Depends(require_not_client)])
async def update_visit(
    job_id: uuid.UUID,
    visit_id: uuid.UUID,
    body: VisitUpdate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    data = body.model_dump(exclude_unset=True)
    if body.checklist is not None:
        data["checklist"] = [item.model_dump() for item in body.checklist]
    with http_errors():
        visit = await job_app(bind_scope(db, org, actor_override=x_actor)).update_visit(
            job_id, visit_id, data
        )
    return _visit_out(visit)


@router.post("/jobs/{job_id}/visits/{visit_id}/photos", status_code=201)
async def add_visit_photo(
    job_id: uuid.UUID,
    visit_id: uuid.UUID,
    file: UploadFile = File(...),
    caption: str | None = Form(default=None),
    slot: str = Form(default="other"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
    x_actor: str | None = Header(default=None, alias="X-Actor"),
) -> dict:
    raw = await file.read()
    with http_errors():
        visit = await job_app(bind_scope(db, org, actor_override=x_actor)).add_photo(
            job_id,
            visit_id,
            raw=raw,
            content_type=file.content_type or "",
            filename=file.filename,
            caption=caption,
            slot=slot,
        )
    return _visit_out(visit)


@router.get("/jobs/visits/my-day")
async def my_day_visits(
    date_str: str | None = Query(default=None, alias="date"),
    member_id: uuid.UUID | None = Query(default=None),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        day = await job_app(bind_scope(db, org)).my_day(date_str, member_id)
    return {
        "date": day.day.isoformat(),
        "member_user_id": str(day.member_user_id),
        "visits": [
            _visit_field_out(item.visit, item.job, item.contact_name) for item in day.visits
        ],
    }


class ClientInvoiceCreate(BaseModel):
    contact_id: uuid.UUID
    job_id: uuid.UUID | None = None
    quote_id: uuid.UUID | None = None
    line_items: list[LineItemIn] = Field(default_factory=list)
    currency: str = "usd"
    application_fee_cents: int | None = Field(default=None, ge=0)


def _invoice_out(inv: ClientInvoice) -> dict:
    return {
        "id": str(inv.id),
        "contact_id": str(inv.contact_id),
        "job_id": str(inv.job_id) if inv.job_id else None,
        "quote_id": str(inv.quote_id) if inv.quote_id else None,
        "number": inv.number,
        "status": inv.status,
        "line_items": inv.line_items,
        "subtotal_cents": inv.subtotal_cents,
        "tax_cents": inv.tax_cents,
        "total_cents": inv.total_cents,
        "currency": inv.currency,
        "application_fee_cents": inv.application_fee_cents,
        "stripe_invoice_id": inv.stripe_invoice_id,
        "hosted_invoice_url": inv.hosted_invoice_url,
        "connected_account_id": inv.connected_account_id,
        "sent_at": inv.sent_at.isoformat() if inv.sent_at else None,
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
    }


@router.get("/client-invoices")
async def list_client_invoices(
    status: str | None = None,
    contact_id: uuid.UUID | None = None,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        rows = await invoice_app(bind_scope(db, org)).list(status=status, contact_id=contact_id)
    return {"items": [_invoice_out(inv) for inv in rows]}


@router.post("/client-invoices", status_code=201)
async def create_client_invoice(
    body: ClientInvoiceCreate,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump()
    payload["line_items"] = [item.model_dump() for item in body.line_items]
    with http_errors():
        invoice = await invoice_app(bind_scope(db, org)).create(payload)
    return _invoice_out(invoice)


@router.post("/client-invoices/{invoice_id}/send")
async def send_client_invoice(
    invoice_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        invoice = await invoice_app(bind_scope(db, org)).send(invoice_id)
    return _invoice_out(invoice)


@router.post("/client-invoices/{invoice_id}/void")
async def void_client_invoice(
    invoice_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        invoice = await invoice_app(bind_scope(db, org)).void(invoice_id)
    return _invoice_out(invoice)


@router.delete("/client-invoices/{invoice_id}", dependencies=[Depends(require_not_client)])
async def delete_client_invoice(
    invoice_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        await invoice_app(bind_scope(db, org)).delete(invoice_id)
    return {"deleted": True, "id": str(invoice_id)}


class ConnectOnboardRequest(BaseModel):
    return_url: str | None = None
    refresh_url: str | None = None


@router.post("/connect/onboard")
async def connect_onboard(
    body: ConnectOnboardRequest,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    owner_email = getattr(org.user, "email", None) if org.user else None
    with http_errors():
        return await invoice_app(bind_scope(db, org)).onboard(
            return_url=body.return_url, refresh_url=body.refresh_url, owner_email=owner_email
        )


enforce_module(router, "opportunities")
