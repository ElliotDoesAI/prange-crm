from __future__ import annotations
import logging
from typing import Any, Awaitable, Callable
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
API_VERSION = "v21"
API_BASE = f"https://googleads.googleapis.com/{API_VERSION}"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
PAUSED = "PAUSED"
_TEMP_BUDGET = "-1"
_TEMP_CAMPAIGN = "-2"
_TEMP_AD_GROUP = "-3"


class GoogleLaunchError(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(
        settings.google_ads_developer_token
        and settings.google_ads_client_id
        and settings.google_ads_client_secret
        and settings.google_ads_refresh_token
    )


async def _refresh_access_token(*, transport: httpx.AsyncBaseTransport | None = None) -> str:
    async with httpx.AsyncClient(timeout=20.0, transport=transport) as client:
        r = await client.post(
            OAUTH_TOKEN_URL,
            data={
                "refresh_token": settings.google_ads_refresh_token,
                "client_id": settings.google_ads_client_id,
                "client_secret": settings.google_ads_client_secret,
                "grant_type": "refresh_token",
            },
        )
    if r.status_code != 200:
        raise GoogleLaunchError(f"google_launch.provider_error status={r.status_code}")
    return str(r.json()["access_token"])


def _headers(access_token: str) -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {access_token}",
        "developer-token": settings.google_ads_developer_token,
        "Content-Type": "application/json",
    }
    login_cid = (settings.google_ads_login_customer_id or "").replace("-", "")
    if login_cid:
        h["login-customer-id"] = login_cid
    return h


Poster = Callable[[str, dict[str, Any], str], Awaitable[dict[str, Any]]]


async def _default_poster(
    path: str,
    body: dict[str, Any],
    access_token: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=60.0, transport=transport) as client:
        r = await client.post(f"{API_BASE}{path}", headers=_headers(access_token), json=body)
    if r.status_code >= 400:
        raise GoogleLaunchError(f"google_launch.provider_error status={r.status_code}")
    return r.json()


def build_rsa_ad(rsa: dict[str, Any]) -> dict[str, Any]:
    headlines = [{"text": h} for h in rsa.get("headlines") or [] if h]
    descriptions = [{"text": d} for d in rsa.get("descriptions") or [] if d]
    final_url = rsa.get("final_url")
    return {
        "final_urls": [final_url] if final_url else [],
        "responsive_search_ad": {"headlines": headlines, "descriptions": descriptions},
    }


async def launch_google(
    *,
    connection: Any,
    rendered: dict[str, Any],
    answers: dict[str, Any],
    name: str,
    budget_cents: int | None = None,
    poster: Poster | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, str]:
    if not is_configured():
        raise GoogleLaunchError(
            "Google Ads is not configured (GOOGLE_ADS_* missing) - launch refused"
        )
    customer_id = (getattr(connection, "customer_id", "") or "").replace("-", "")
    if not customer_id:
        raise GoogleLaunchError("Google connection is missing a customer_id")
    access_token = await _refresh_access_token(transport=transport)

    async def _post(path: str, body: dict[str, Any]) -> dict[str, Any]:
        if poster is not None:
            return await poster(path, body, access_token)
        return await _default_poster(path, body, access_token, transport=transport)

    campaign_cfg = rendered.get("campaign") or {}
    ad_group_cfg = rendered.get("ad_group") or {}
    rsa_cfg = rendered.get("rsa") or {}
    raw_budget = budget_cents if budget_cents is not None else campaign_cfg.get("daily_budget_cents")
    if isinstance(raw_budget, str) and raw_budget.isascii() and raw_budget.isdecimal():
        raw_budget = int(raw_budget)
    if type(raw_budget) is not int or raw_budget < 1:
        raise GoogleLaunchError("A positive daily_budget_cents is required")
    daily_budget = raw_budget
    budget_micros = daily_budget * 10000
    budget_resp = await _post(
        f"/customers/{customer_id}/campaignBudgets:mutate",
        {
            "operations": [
                {
                    "create": {
                        "name": f"{name} Budget",
                        "amountMicros": str(budget_micros),
                        "deliveryMethod": "STANDARD",
                    }
                }
            ]
        },
    )
    budget_rn = _first_resource(budget_resp)
    campaign_resp = await _post(
        f"/customers/{customer_id}/campaigns:mutate",
        {
            "operations": [
                {
                    "create": {
                        "name": name,
                        "status": PAUSED,
                        "advertisingChannelType": campaign_cfg.get(
                            "advertising_channel_type", "SEARCH"
                        ),
                        "manualCpc": {},
                        "campaignBudget": budget_rn,
                    }
                }
            ]
        },
    )
    campaign_rn = _first_resource(campaign_resp)
    cpc_bid_micros = int(ad_group_cfg.get("default_cpc_bid_cents", 300)) * 10000
    ad_group_resp = await _post(
        f"/customers/{customer_id}/adGroups:mutate",
        {
            "operations": [
                {
                    "create": {
                        "name": f"{name} - Ad Group",
                        "status": PAUSED,
                        "campaign": campaign_rn,
                        "type": "SEARCH_STANDARD",
                        "cpcBidMicros": str(cpc_bid_micros),
                    }
                }
            ]
        },
    )
    ad_group_rn = _first_resource(ad_group_resp)
    ad = build_rsa_ad(rsa_cfg)
    ad_resp = await _post(
        f"/customers/{customer_id}/adGroupAds:mutate",
        {"operations": [{"create": {"status": PAUSED, "adGroup": ad_group_rn, "ad": ad}}]},
    )
    ad_rn = _first_resource(ad_resp)
    geo_ids = answers.get("google_geo_target_ids") or []
    if geo_ids:
        await _post(
            f"/customers/{customer_id}/campaignCriteria:mutate",
            {
                "operations": [
                    {
                        "create": {
                            "campaign": campaign_rn,
                            "location": {"geoTargetConstant": f"geoTargetConstants/{gid}"},
                        }
                    }
                    for gid in geo_ids
                ]
            },
        )
    return {"budget": budget_rn, "campaign": campaign_rn, "ad_group": ad_group_rn, "ad": ad_rn}


def _first_resource(resp: dict[str, Any]) -> str:
    results = resp.get("results") or []
    if not results:
        raise GoogleLaunchError(f"Google mutate returned no results: {resp}")
    rn = results[0].get("resourceName")
    if not rn:
        raise GoogleLaunchError(f"Google mutate result missing resourceName: {results[0]}")
    return str(rn)
