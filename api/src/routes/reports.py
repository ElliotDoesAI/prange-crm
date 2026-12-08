from __future__ import annotations
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db
from src.core.dependencies import OrgContext, get_current_org
from src.core.permissions import enforce_module
from src.routes._http import bind_scope, http_errors
from src.services.decision_support import reports as reports_app

router = APIRouter(prefix="/reports", tags=["reports"])
_MAX_DAYS = 365


@router.get("/dashboard")
async def dashboard_report(
    days: int = Query(30, ge=1, le=_MAX_DAYS),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).dashboard(days)


@router.get("/appointments")
async def appointments_report(
    days: int = Query(30, ge=1, le=_MAX_DAYS),
    from_date: str | None = Query(None, description="Custom range start (YYYY-MM-DD, inclusive)"),
    to_date: str | None = Query(None, description="Custom range end (YYYY-MM-DD, inclusive)"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).appointments(days, from_date, to_date)


@router.get("/calls")
async def calls_report(
    days: int = Query(30, ge=1, le=_MAX_DAYS),
    from_date: str | None = Query(None, description="Custom range start (YYYY-MM-DD, inclusive)"),
    to_date: str | None = Query(None, description="Custom range end (YYYY-MM-DD, inclusive)"),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).calls(days, from_date, to_date)


@router.get("/funnel-ratios")
async def funnel_ratios(
    days: int = Query(default=90, ge=1, le=365),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).funnel_ratios(days)


@router.get("/revenue")
async def revenue_report(
    days: int = Query(default=30, ge=1, le=_MAX_DAYS),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).revenue(days)


@router.get("/revenue-by-channel")
async def revenue_by_channel_report(
    days: int = Query(default=365, ge=1, le=365 * 5),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).revenue_by_channel(days)


@router.get("/attribution")
async def attribution_report(
    from_date: str | None = Query(None, description="Lead-cohort start (YYYY-MM-DD, inclusive)"),
    to_date: str | None = Query(None, description="Lead-cohort end (YYYY-MM-DD, inclusive)"),
    meta_spend: float | None = Query(
        None, ge=0, description="Meta ad spend (USD) for ROAS - INPUT"
    ),
    google_spend: float | None = Query(
        None, ge=0, description="Google ad spend (USD) for ROAS - INPUT"
    ),
    org: OrgContext = Depends(get_current_org),
    db: AsyncSession = Depends(get_db),
) -> dict:
    with http_errors():
        return await reports_app(bind_scope(db, org)).attribution(
            from_date, to_date, meta_spend, google_spend
        )


enforce_module(
    router,
    "reporting",
    overrides={"/attribution": "attribution", "/revenue-by-channel": "attribution"},
)
