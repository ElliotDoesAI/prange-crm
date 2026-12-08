from __future__ import annotations
import logging
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import get_db_public
from src.services.branding import CRM_DEFAULTS, resolve_by_custom_domain

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/public/branding", tags=["public-branding"])


@router.get("/resolve")
async def resolve_branding(
    domain: str = Query(..., max_length=255), db: AsyncSession = Depends(get_db_public)
) -> dict:
    hit = await resolve_by_custom_domain(db, domain)
    if hit is None:
        return {"branded": False, "logo_url": CRM_DEFAULTS["logo_url"], "brand": dict(CRM_DEFAULTS)}
    _, brand = hit
    return {
        "branded": True,
        "logo_url": brand.get("logo_url"),
        "brand": brand,
    }
