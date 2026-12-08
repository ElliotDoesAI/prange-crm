from __future__ import annotations
import uuid
from typing import Any
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module, require_not_client
from src.routes._http import bind_scope, http_errors
from src.services.sales_delivery import costing

router = APIRouter(tags=["job-costing"])


class LaborIn(BaseModel):
    minutes: int = Field(ge=0)
    rate_cents: int = Field(ge=0)
    worker_user_id: uuid.UUID | None = None
    supersedes_id: uuid.UUID | None = None


class MaterialIn(BaseModel):
    description: str = Field(min_length=1)
    qty: int = Field(ge=0)
    unit_cost_cents: int = Field(ge=0)
    price_book_item_id: uuid.UUID | None = None
    supersedes_id: uuid.UUID | None = None


class PurchaseOrderIn(BaseModel):
    vendor: str = Field(min_length=1)
    amount_cents: int = Field(ge=0)


def _as_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _as_iso(value: object) -> str | None:
    if value is None:
        return None
    iso = getattr(value, "isoformat", None)
    if callable(iso):
        return iso()
    return str(value)


def _labor_out(row: Any) -> dict:
    return {
        "id": str(row.id),
        "job_id": str(row.job_id),
        "worker_user_id": _as_str(row.worker_user_id),
        "minutes": row.minutes,
        "rate_cents": row.rate_cents,
        "total_cents": row.total_cents,
        "supersedes_id": _as_str(row.supersedes_id),
        "created_at": _as_iso(row.created_at),
    }


def _material_out(row: Any) -> dict:
    return {
        "id": str(row.id),
        "job_id": str(row.job_id),
        "price_book_item_id": _as_str(row.price_book_item_id),
        "description": row.description,
        "qty": row.qty,
        "unit_cost_cents": row.unit_cost_cents,
        "total_cents": row.total_cents,
        "supersedes_id": _as_str(row.supersedes_id),
        "created_at": _as_iso(row.created_at),
    }


def _po_out(row: Any) -> dict:
    return {
        "id": str(row.id),
        "job_id": str(row.job_id),
        "vendor": row.vendor,
        "amount_cents": row.amount_cents,
        "status": row.status,
        "received_at": _as_iso(row.received_at),
        "supersedes_id": _as_str(row.supersedes_id),
        "created_at": _as_iso(row.created_at),
    }


def _costs_out(summary: Any) -> dict:
    return {
        "labor": [_labor_out(row) for row in summary.get("labor") or []],
        "materials": [_material_out(row) for row in summary.get("materials") or []],
        "purchase_orders": [_po_out(row) for row in summary.get("purchase_orders") or []],
        "cost_cents": summary.get("cost_cents", 0),
    }


def _margin_out(payload: Any) -> dict:
    return {
        "revenue_cents": payload.get("revenue_cents", 0),
        "cost_cents": payload.get("cost_cents", 0),
        "margin_cents": payload.get("margin_cents", 0),
        "margin_bp": payload.get("margin_bp"),
        "margin": payload.get("margin"),
    }


@router.get("/jobs/{job_id}/costs", dependencies=[Depends(require_not_client)])
async def list_job_costs(
    job_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        summary = await costing(bind_scope(db, org)).list_costs(job_id)
    return _costs_out(summary)


@router.get("/jobs/{job_id}/margin", dependencies=[Depends(require_not_client)])
async def get_job_margin(
    job_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return per-job margin against invoiced revenue."""
    with http_errors():
        payload = await costing(bind_scope(db, org)).margin(job_id)
    return _margin_out(payload)


@router.post(
    "/jobs/{job_id}/costs/labor", status_code=201, dependencies=[Depends(require_not_client)]
)
async def add_job_labor(
    job_id: uuid.UUID,
    body: LaborIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        row = await costing(bind_scope(db, org)).add_labor(
            job_id,
            minutes=body.minutes,
            rate_cents=body.rate_cents,
            worker_user_id=body.worker_user_id,
            supersedes_id=body.supersedes_id,
        )
    return _labor_out(row)


@router.post(
    "/jobs/{job_id}/costs/materials", status_code=201, dependencies=[Depends(require_not_client)]
)
async def add_job_material(
    job_id: uuid.UUID,
    body: MaterialIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        row = await costing(bind_scope(db, org)).add_material(
            job_id,
            description=body.description,
            qty=body.qty,
            unit_cost_cents=body.unit_cost_cents,
            price_book_item_id=body.price_book_item_id,
            supersedes_id=body.supersedes_id,
        )
    return _material_out(row)


@router.post(
    "/jobs/{job_id}/costs/purchase-orders",
    status_code=201,
    dependencies=[Depends(require_not_client)],
)
async def add_job_purchase_order(
    job_id: uuid.UUID,
    body: PurchaseOrderIn,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        row = await costing(bind_scope(db, org)).add_purchase_order(
            job_id, vendor=body.vendor, amount_cents=body.amount_cents
        )
    return _po_out(row)


@router.post(
    "/jobs/{job_id}/costs/purchase-orders/{po_id}/receive",
    dependencies=[Depends(require_not_client)],
)
async def receive_job_purchase_order(
    job_id: uuid.UUID,
    po_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        row = await costing(bind_scope(db, org)).receive_purchase_order(job_id, po_id)
    return _po_out(row)


@router.post(
    "/jobs/{job_id}/costs/purchase-orders/{po_id}/void", dependencies=[Depends(require_not_client)]
)
async def void_job_purchase_order(
    job_id: uuid.UUID,
    po_id: uuid.UUID,
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        row = await costing(bind_scope(db, org)).void_purchase_order(job_id, po_id)
    return _po_out(row)


enforce_module(router, "opportunities")
