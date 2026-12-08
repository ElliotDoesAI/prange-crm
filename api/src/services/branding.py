from __future__ import annotations
from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.organization import Organization
from src.core.config import settings

BRANDING_KEY = "branding"
CRM_DEFAULTS: dict[str, Any] = {
    "product_name": settings.app_name,
    "logo_url": None,
    "logo_url_light": None,
    "logo_icon_url": None,
    "favicon_url": None,
    "apple_touch_icon_url": None,
    "accent_color": "#475569",
    "is_default": True,
}
LEGACY_CRM_ASSETS: dict[str, str] = {}


def canonical_brand_asset(value: str) -> str:
    return LEGACY_CRM_ASSETS.get(value, value)


def branding_of(org: Organization) -> dict[str, Any]:
    b = (org.settings or {}).get(BRANDING_KEY)
    return b if isinstance(b, dict) else {}


def _logo(b: dict[str, Any]) -> str | None:
    url = b.get("logo_url")
    return url.strip() if isinstance(url, str) and url.strip() else None


def _str(b: dict[str, Any], key: str) -> str | None:
    v = b.get(key)
    return v.strip() if isinstance(v, str) and v.strip() else None


def _default_brand_for(org: Organization) -> dict[str, Any]:
    _ = org
    return dict(CRM_DEFAULTS)


def _merge_brand(stored: dict[str, Any], default: dict[str, Any]) -> dict[str, Any]:
    out = dict(default)
    out.pop("is_default", None)
    customized = False
    for key in (
        "product_name",
        "logo_url",
        "logo_url_light",
        "logo_icon_url",
        "favicon_url",
        "apple_touch_icon_url",
        "accent_color",
    ):
        v = _str(stored, key)
        if v is not None:
            out[key] = canonical_brand_asset(v)
            customized = True
    out["is_default"] = not customized
    return out


async def effective_branding(db: AsyncSession, org: Organization) -> dict[str, Any]:
    own = branding_of(org)
    if any((_str(own, k) for k in ("product_name", "logo_url", "favicon_url", "accent_color"))):
        return _merge_brand(own, _default_brand_for(org))
    if org.parent_org_id:
        parent = (
            await db.execute(select(Organization).where(Organization.id == org.parent_org_id))
        ).scalar_one_or_none()
        if parent is not None:
            parent_brand = branding_of(parent)
            if any(
                (
                    _str(parent_brand, k)
                    for k in ("product_name", "logo_url", "favicon_url", "accent_color")
                )
            ):
                return _merge_brand(parent_brand, _default_brand_for(parent))
    return _default_brand_for(org)


async def effective_logo_url(db: AsyncSession, org: Organization) -> str | None:
    brand = await effective_branding(db, org)
    return brand.get("logo_url")


def _normalize_custom_domain(domain: str) -> str:
    host = (domain or "").strip().lower()
    return host.split("//")[-1].split("/")[0].split(":")[0]


async def _orgs_for_custom_domain(db: AsyncSession, domain: str) -> list[Organization]:
    host = _normalize_custom_domain(domain)
    if not host:
        return []
    rows = (
        (
            await db.execute(
                select(Organization).where(
                    func.lower(Organization.custom_domain) == host,
                    Organization.domain_status == "verified",
                    Organization.deactivated_at.is_(None),
                )
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def resolve_by_custom_domain(
    db: AsyncSession, domain: str
) -> tuple[Organization, dict[str, Any]] | None:
    rows = await _orgs_for_custom_domain(db, domain)
    if len(rows) != 1:
        return None
    (org,) = rows
    brand = await effective_branding(db, org)
    return (org, brand)


async def resolve_unique_org_by_custom_domain(db: AsyncSession, host: str) -> Organization | None:
    rows = await _orgs_for_custom_domain(db, host)
    if len(rows) != 1:
        return None
    (org,) = rows
    return org


import re as _re

_HEX_COLOR = _re.compile("^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _clean_url(value: str | None) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.strip()
    if not v:
        return None
    if v.startswith("/") or v.startswith("https://"):
        return v
    return None


def normalize_branding(
    logo_url: str | None,
    custom_domain: str | None,
    product_name: str | None = None,
    logo_url_light: str | None = None,
    favicon_url: str | None = None,
    accent_color: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    logo = _clean_url(logo_url)
    if logo:
        out["logo_url"] = logo
    logo_light = _clean_url(logo_url_light)
    if logo_light:
        out["logo_url_light"] = logo_light
    fav = _clean_url(favicon_url)
    if fav:
        out["favicon_url"] = fav
    if isinstance(product_name, str) and product_name.strip():
        out["product_name"] = product_name.strip()[:80]
    if isinstance(accent_color, str) and accent_color.strip():
        c = accent_color.strip()
        if _HEX_COLOR.match(c):
            out["accent_color"] = c
    _ = custom_domain
    return out
