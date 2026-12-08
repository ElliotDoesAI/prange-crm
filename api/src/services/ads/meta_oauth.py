from __future__ import annotations
import logging
from typing import Any
from urllib.parse import urlencode
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
GRAPH_VERSION = "v23.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
OAUTH_DIALOG = f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth"
SCOPES = [
    "ads_management",
    "ads_read",
    "business_management",
    "pages_show_list",
    "pages_read_engagement",
    "leads_retrieval",
]
_PIXEL_ACCOUNT_CAP = 12


class MetaOAuthError(RuntimeError):
    pass


def credentials() -> tuple[str, str]:
    return (settings.meta_app_id, settings.meta_app_secret)


def is_configured() -> bool:
    app_id, app_secret = credentials()
    return bool(app_id and app_secret)


def redirect_uri() -> str:
    if settings.meta_ads_redirect_uri:
        return settings.meta_ads_redirect_uri
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/api/v1/ads/meta/callback"


def build_auth_url(state: str, redirect: str | None = None) -> str:
    app_id, _ = credentials()
    if not app_id:
        raise MetaOAuthError("Meta OAuth is not configured (META_APP_ID unset)")
    return (
        OAUTH_DIALOG
        + "?"
        + urlencode(
            {
                "client_id": app_id,
                "redirect_uri": redirect or redirect_uri(),
                "response_type": "code",
                "scope": ",".join(SCOPES),
                "state": state,
            }
        )
    )


async def _graph_get(
    path: str, params: dict[str, Any], *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=25.0, transport=transport) as client:
        resp = await client.get(f"{GRAPH_BASE}{path}", params=params)
    if resp.status_code >= 400:
        raise MetaOAuthError(
            f"meta_oauth.provider_error status={resp.status_code}"
        )
    return resp.json()


async def exchange_code(
    code: str, redirect: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    app_id, app_secret = credentials()
    if not (app_id and app_secret):
        raise MetaOAuthError("Meta OAuth is not configured")
    short = await _graph_get(
        "/oauth/access_token",
        {"client_id": app_id, "client_secret": app_secret, "redirect_uri": redirect, "code": code},
        transport=transport,
    )
    short_token = str(short.get("access_token") or "")
    if not short_token:
        raise MetaOAuthError("Meta code exchange returned no access_token")
    long_body = await _graph_get(
        "/oauth/access_token",
        {
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": short_token,
        },
        transport=transport,
    )
    user_token = str(long_body.get("access_token") or "")
    if not user_token:
        raise MetaOAuthError("Meta long-lived exchange returned no access_token")
    return {
        "access_token": user_token,
        "expires_in": int(long_body.get("expires_in", 60 * 24 * 3600)),
    }


async def list_assets(
    user_token: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    adaccounts_raw = (
        await _graph_get(
            "/me/adaccounts",
            {
                "access_token": user_token,
                "fields": "account_id,name,currency,account_status",
                "limit": "100",
            },
            transport=transport,
        )
    ).get("data", [])
    pages_raw = (
        await _graph_get(
            "/me/accounts",
            {"access_token": user_token, "fields": "id,name", "limit": "100"},
            transport=transport,
        )
    ).get("data", [])
    adaccounts: list[dict[str, Any]] = []
    for a in adaccounts_raw:
        acct_id = str(a.get("account_id") or "")
        if not acct_id:
            continue
        adaccounts.append(
            {
                "id": f"act_{acct_id}",
                "account_id": acct_id,
                "name": a.get("name") or f"act_{acct_id}",
                "currency": a.get("currency"),
                "account_status": a.get("account_status"),
            }
        )
    pages = [
        {"id": str(p["id"]), "name": p.get("name") or str(p["id"])}
        for p in pages_raw
        if p.get("id")
    ]
    pixels: list[dict[str, Any]] = []
    for acct in adaccounts[:_PIXEL_ACCOUNT_CAP]:
        try:
            px = (
                await _graph_get(
                    f"/{acct['id']}/adspixels",
                    {"access_token": user_token, "fields": "id,name", "limit": "50"},
                    transport=transport,
                )
            ).get("data", [])
        except MetaOAuthError:
            continue
        for p in px:
            if p.get("id"):
                pixels.append(
                    {
                        "id": str(p["id"]),
                        "name": p.get("name") or str(p["id"]),
                        "ad_account_id": acct["id"],
                    }
                )
    return {"adaccounts": adaccounts, "pages": pages, "pixels": pixels}


def default_selection(assets: dict[str, Any]) -> dict[str, str | None] | None:
    adaccounts = assets.get("adaccounts") or []
    if len(adaccounts) != 1:
        return None
    acct = adaccounts[0]
    pages = assets.get("pages") or []
    pixels = [p for p in assets.get("pixels") or [] if p.get("ad_account_id") == acct["id"]]
    return {
        "ad_account_id": acct["id"],
        "page_id": str(pages[0]["id"]) if len(pages) == 1 else None,
        "pixel_id": str(pixels[0]["id"]) if len(pixels) == 1 else None,
    }


def validate_selection(
    assets: dict[str, Any], *, ad_account_id: str, page_id: str | None, pixel_id: str | None
) -> None:
    acct_ids = {a["id"] for a in assets.get("adaccounts") or []}
    norm = ad_account_id if ad_account_id.startswith("act_") else f"act_{ad_account_id}"
    if norm not in acct_ids:
        raise MetaOAuthError(f"ad account {ad_account_id} not in connected assets")
    if page_id is not None:
        page_ids = {str(p["id"]) for p in assets.get("pages") or []}
        if page_id not in page_ids:
            raise MetaOAuthError(f"page {page_id} not in connected assets")
    if pixel_id is not None:
        pixel_ids = {str(p["id"]) for p in assets.get("pixels") or []}
        if pixel_id not in pixel_ids:
            raise MetaOAuthError(f"pixel {pixel_id} not in connected assets")
