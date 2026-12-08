from __future__ import annotations
import logging
from typing import Any
from urllib.parse import urlencode
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
ADS_API_VERSION = "v21"
ADS_API_BASE = f"https://googleads.googleapis.com/{ADS_API_VERSION}"
OAUTH_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = ["https://www.googleapis.com/auth/adwords"]
_CONV_ACTION_ACCOUNT_CAP = 12


class GoogleOAuthError(RuntimeError):
    pass


def credentials() -> tuple[str, str]:
    client_id = settings.google_ads_oauth_client_id or settings.google_ads_client_id
    client_secret = settings.google_ads_oauth_client_secret or settings.google_ads_client_secret
    return (client_id, client_secret)


def is_configured() -> bool:
    client_id, client_secret = credentials()
    return bool(client_id and client_secret and settings.google_ads_developer_token)


def redirect_uri() -> str:
    if settings.google_ads_redirect_uri:
        return settings.google_ads_redirect_uri
    base = (settings.public_base_url or "").rstrip("/")
    return f"{base}/api/v1/ads/google/callback"


def build_auth_url(state: str, redirect: str | None = None) -> str:
    client_id, _ = credentials()
    if not client_id:
        raise GoogleOAuthError("Google OAuth is not configured (client id unset)")
    return (
        OAUTH_AUTH_URL
        + "?"
        + urlencode(
            {
                "client_id": client_id,
                "redirect_uri": redirect or redirect_uri(),
                "response_type": "code",
                "scope": " ".join(SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "include_granted_scopes": "true",
                "state": state,
            }
        )
    )


def _login_customer_id() -> str:
    return (settings.google_ads_login_customer_id or "").replace("-", "")


async def exchange_code(
    code: str, redirect: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    client_id, client_secret = credentials()
    if not (client_id and client_secret):
        raise GoogleOAuthError("Google OAuth is not configured")
    async with httpx.AsyncClient(timeout=25.0, transport=transport) as client:
        resp = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect,
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code >= 400:
        raise GoogleOAuthError(
            f"google_oauth.provider_error status={resp.status_code}"
        )
    body = resp.json()
    refresh_token = str(body.get("refresh_token") or "")
    access_token = str(body.get("access_token") or "")
    if not access_token:
        raise GoogleOAuthError("Google code exchange returned no access_token")
    return {
        "refresh_token": refresh_token,
        "access_token": access_token,
        "expires_in": int(body.get("expires_in", 3600)),
    }


def _ads_headers(access_token: str) -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {access_token}",
        "developer-token": settings.google_ads_developer_token,
        "Content-Type": "application/json",
    }
    login_cid = _login_customer_id()
    if login_cid:
        h["login-customer-id"] = login_cid
    return h


async def _ads_get(
    path: str, access_token: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=25.0, transport=transport) as client:
        resp = await client.get(f"{ADS_API_BASE}{path}", headers=_ads_headers(access_token))
    if resp.status_code >= 400:
        raise GoogleOAuthError(
            f"google_oauth.provider_error status={resp.status_code}"
        )
    return resp.json()


async def _ads_search(
    customer_id: str,
    query: str,
    access_token: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict[str, Any]]:
    async with httpx.AsyncClient(timeout=25.0, transport=transport) as client:
        resp = await client.post(
            f"{ADS_API_BASE}/customers/{customer_id}/googleAds:search",
            headers=_ads_headers(access_token),
            json={"query": query},
        )
    if resp.status_code >= 400:
        raise GoogleOAuthError(
            f"google_oauth.provider_error status={resp.status_code}"
        )
    return resp.json().get("results", [])


def _digits(cid: str) -> str:
    return (cid or "").replace("customers/", "").replace("-", "").strip()


def _format_cid(cid: str) -> str:
    d = _digits(cid)
    return f"{d[0:3]}-{d[3:6]}-{d[6:10]}" if len(d) == 10 else d


async def list_accounts(
    access_token: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    listed = await _ads_get("/customers:listAccessibleCustomers", access_token, transport=transport)
    resource_names = listed.get("resourceNames", []) or []
    customers: list[dict[str, Any]] = []
    for rn in resource_names:
        cid = _digits(rn)
        if not cid:
            continue
        name = _format_cid(cid)
        currency: str | None = None
        is_manager = False
        try:
            rows = await _ads_search(
                cid,
                "SELECT customer.id, customer.descriptive_name, customer.currency_code, customer.manager FROM customer LIMIT 1",
                access_token,
                transport=transport,
            )
            if rows:
                c = rows[0].get("customer", {})
                name = c.get("descriptiveName") or name
                currency = c.get("currencyCode")
                is_manager = bool(c.get("manager"))
        except GoogleOAuthError:
            pass
        customers.append(
            {
                "id": cid,
                "display_id": _format_cid(cid),
                "name": name,
                "currency": currency,
                "is_manager": is_manager,
                "conversion_actions": [],
            }
        )
    selectable = [c for c in customers if not c["is_manager"]]
    for cust in selectable[:_CONV_ACTION_ACCOUNT_CAP]:
        try:
            rows = await _ads_search(
                cust["id"],
                "SELECT conversion_action.id, conversion_action.name, conversion_action.type, conversion_action.status FROM conversion_action WHERE conversion_action.status != 'REMOVED'",
                access_token,
                transport=transport,
            )
        except GoogleOAuthError:
            continue
        actions: list[dict[str, Any]] = []
        for r in rows:
            ca = r.get("conversionAction", {})
            if ca.get("id"):
                actions.append(
                    {
                        "id": str(ca["id"]),
                        "name": ca.get("name") or str(ca["id"]),
                        "type": ca.get("type"),
                        "status": ca.get("status"),
                    }
                )
        cust["conversion_actions"] = actions
    return {"customers": customers}


def default_selection(assets: dict[str, Any]) -> dict[str, str | None] | None:
    selectable = [c for c in assets.get("customers") or [] if not c.get("is_manager")]
    if len(selectable) != 1:
        return None
    cust = selectable[0]
    actions = cust.get("conversion_actions") or []
    return {
        "customer_id": cust["id"],
        "conversion_action_id": str(actions[0]["id"]) if len(actions) == 1 else None,
    }


def validate_selection(
    assets: dict[str, Any], *, customer_id: str, conversion_action_id: str | None
) -> None:
    cust_id = _digits(customer_id)
    by_id = {c["id"]: c for c in assets.get("customers") or []}
    cust = by_id.get(cust_id)
    if cust is None:
        raise GoogleOAuthError(f"customer {customer_id} not in connected accounts")
    if cust.get("is_manager"):
        raise GoogleOAuthError(
            f"customer {customer_id} is a manager account - pick a client account"
        )
    if conversion_action_id is not None:
        action_ids = {str(a["id"]) for a in cust.get("conversion_actions") or []}
        if conversion_action_id not in action_ids:
            raise GoogleOAuthError(
                f"conversion action {conversion_action_id} not on customer {customer_id}"
            )
