from __future__ import annotations
import json
import logging
from typing import Any
import httpx

logger = logging.getLogger(__name__)
GRAPH_VERSION = "v23.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_VERSION}"
PAUSED = "PAUSED"
OBJECTIVE_MAP = {
    "leads": "OUTCOME_LEADS",
    "traffic": "OUTCOME_TRAFFIC",
    "sales": "OUTCOME_SALES",
    "engagement": "OUTCOME_ENGAGEMENT",
    "awareness": "OUTCOME_AWARENESS",
}


class MetaLaunchError(RuntimeError):
    pass


async def _graph_post(
    path: str,
    access_token: str,
    data: dict[str, Any],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    payload: dict[str, str] = {"access_token": access_token}
    for key, value in data.items():
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            payload[key] = json.dumps(value)
        else:
            payload[key] = str(value)
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        response = await client.post(f"{GRAPH_BASE}{path}", data=payload)
    if response.status_code >= 400:
        raise MetaLaunchError(
            f"meta_launch.provider_error status={response.status_code}"
        )
    return response.json()


def _normalize_account_id(account_id: str) -> str:
    return account_id if account_id.startswith("act_") else f"act_{account_id}"


def build_geo_targeting(targeting: dict[str, Any], answers: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = dict(targeting or {})
    geo: dict[str, Any] = dict(out.get("geo_locations") or {})
    if answers.get("geo_cities"):
        geo["cities"] = answers["geo_cities"]
    if answers.get("geo_zips"):
        geo["zips"] = answers["geo_zips"]
    if answers.get("geo_countries"):
        geo["countries"] = answers["geo_countries"]
    if "location_types" in out and "location_types" not in geo:
        geo["location_types"] = out.pop("location_types")
    if geo:
        out["geo_locations"] = geo
    return out


async def launch_meta(
    *,
    connection: Any,
    rendered: dict[str, Any],
    answers: dict[str, Any],
    name: str,
    budget_cents: int | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, str]:
    token = getattr(connection, "access_token", None)
    if not token:
        raise MetaLaunchError("Meta connection is missing an access token")
    if not connection.ad_account_id:
        raise MetaLaunchError("Meta connection is missing an ad_account_id")
    if not connection.page_id:
        raise MetaLaunchError("Meta connection is missing a page_id")
    account = _normalize_account_id(connection.ad_account_id)
    campaign_cfg = rendered.get("campaign") or {}
    adset_cfg = rendered.get("adset") or {}
    creative_cfg = rendered.get("creative") or {}
    destination = rendered.get("destination") or {}
    raw_budget = budget_cents if budget_cents is not None else campaign_cfg.get("daily_budget_cents")
    if isinstance(raw_budget, str) and raw_budget.isascii() and raw_budget.isdecimal():
        raw_budget = int(raw_budget)
    if type(raw_budget) is not int or raw_budget < 1:
        raise MetaLaunchError("A positive daily_budget_cents is required")
    daily_budget = raw_budget
    objective = OBJECTIVE_MAP.get(
        str(campaign_cfg.get("objective", "leads")).lower(), "OUTCOME_LEADS"
    )
    campaign_payload: dict[str, Any] = {
        "name": name,
        "objective": objective,
        "status": PAUSED,
        "special_ad_categories": "[]",
        "is_campaign_budget_optimize": bool(campaign_cfg.get("is_campaign_budget_optimize", True)),
        "daily_budget": daily_budget,
        "bid_strategy": campaign_cfg.get("bid_strategy", "LOWEST_COST_WITHOUT_CAP"),
    }
    campaign = await _graph_post(
        f"/{account}/campaigns", token, campaign_payload, transport=transport
    )
    campaign_id = campaign["id"]
    targeting = build_geo_targeting(adset_cfg.get("targeting") or {}, answers)
    promoted_object = dict(adset_cfg.get("promoted_object") or {})
    if connection.pixel_id and "pixel_id" not in promoted_object:
        promoted_object["pixel_id"] = connection.pixel_id
    adset_payload: dict[str, Any] = {
        "campaign_id": campaign_id,
        "name": adset_cfg.get("name", f"{name} - Ad Set"),
        "status": PAUSED,
        "optimization_goal": adset_cfg.get("optimization_goal", "QUALITY_LEAD"),
        "billing_event": adset_cfg.get("billing_event", "IMPRESSIONS"),
        "targeting": targeting,
    }
    if promoted_object:
        adset_payload["promoted_object"] = promoted_object
    adset = await _graph_post(f"/{account}/adsets", token, adset_payload, transport=transport)
    adset_id = adset["id"]
    destination_url = (
        answers.get("destination_url")
        or destination.get("url")
        or creative_cfg.get("destination_url")
    )
    if not destination_url:
        raise MetaLaunchError("Launch is missing a destination_url")
    link_data: dict[str, Any] = {
        "link": destination_url,
        "message": creative_cfg.get("primary_text", ""),
        "call_to_action": {
            "type": creative_cfg.get("cta_type", "GET_QUOTE"),
            "value": {"link": destination_url},
        },
    }
    if creative_cfg.get("headline"):
        link_data["name"] = creative_cfg["headline"]
    if creative_cfg.get("description"):
        link_data["description"] = creative_cfg["description"]
    media_url = answers.get("media_url") or creative_cfg.get("media_url")
    if media_url:
        link_data["picture"] = media_url
    image_hash = answers.get("image_hash") or creative_cfg.get("image_hash")
    if image_hash:
        link_data["image_hash"] = image_hash
    creative_payload: dict[str, Any] = {
        "name": f"Creative - {name}",
        "object_story_spec": {"page_id": connection.page_id, "link_data": link_data},
    }
    creative = await _graph_post(
        f"/{account}/adcreatives", token, creative_payload, transport=transport
    )
    creative_id = creative["id"]
    ad_payload: dict[str, Any] = {
        "name": name,
        "adset_id": adset_id,
        "creative": {"creative_id": creative_id},
        "status": PAUSED,
    }
    ad = await _graph_post(f"/{account}/ads", token, ad_payload, transport=transport)
    ad_id = ad["id"]
    return {"campaign": campaign_id, "adset": adset_id, "creative": creative_id, "ad": ad_id}
