from __future__ import annotations
import logging
import re
from typing import Any
from urllib.parse import urlparse
import httpx
from src.core.config import settings
from src.services.geo.scorer import ClientParams

logger = logging.getLogger(__name__)
_TEST_TRANSPORT: httpx.MockTransport | None = None
TOKEN_URL = "https://oauth2.googleapis.com/token"
GBP_ACCT = "https://mybusinessaccountmanagement.googleapis.com/v1"
GBP_INFO = "https://mybusinessbusinessinformation.googleapis.com/v1"
_LOCATION_READ_MASK = "name,title,categories,serviceArea,storefrontAddress,websiteUri,metadata"
_CANONICAL_LOCATION_RE = re.compile("^accounts/[^/]+/locations/[^/]+$")


def canonical_location_resource_name(raw: str | None) -> str:
    if raw is None:
        raise GbpSeedError("missing GBP location resource name")
    text = str(raw).strip()
    if not text:
        raise GbpSeedError("empty GBP location resource name")
    prefixes = (f"{GBP_INFO}/", GBP_INFO, f"{GBP_ACCT}/", GBP_ACCT)
    lowered = text.lower()
    for prefix in prefixes:
        if lowered.startswith(prefix.lower()):
            text = text[len(prefix) :]
            break
    text = text.strip().lstrip("/")
    while "//" in text:
        text = text.replace("//", "/")
    if not _CANONICAL_LOCATION_RE.fullmatch(text):
        raise GbpSeedError(
            f"GBP location resource name is not canonical (want accounts/{{accountId}}/locations/{{locationId}}): {text[:80]}"
        )
    return text


class GbpSeedError(Exception):
    pass


async def _access_token() -> str:
    if not settings.gbp_refresh_token:
        raise GbpSeedError("no GBP refresh token configured (settings.gbp_refresh_token)")
    if not settings.google_oauth_client_id or not settings.google_oauth_client_secret:
        raise GbpSeedError("Google OAuth client id/secret not configured")
    body = {
        "client_id": settings.google_oauth_client_id,
        "client_secret": settings.google_oauth_client_secret,
        "refresh_token": settings.gbp_refresh_token,
        "grant_type": "refresh_token",
    }
    async with httpx.AsyncClient(timeout=30.0, transport=_TEST_TRANSPORT) as cx:
        resp = await cx.post(TOKEN_URL, data=body)
    if resp.status_code != 200:
        raise GbpSeedError(f"gbp_seed.provider_error status={resp.status_code}")
    tok = resp.json().get("access_token")
    if not tok:
        raise GbpSeedError("token refresh returned no access_token")
    return tok


async def _get(url: str, token: str) -> Any:
    async with httpx.AsyncClient(timeout=30.0, transport=_TEST_TRANSPORT) as cx:
        resp = await cx.get(url, headers={"Authorization": f"Bearer {token}"})
    if resp.status_code == 429:
        raise GbpSeedError("GBP API quota not granted (HTTP 429) - read access still gated")
    if resp.status_code != 200:
        raise GbpSeedError(f"gbp_seed.provider_error status={resp.status_code}")
    return resp.json()


async def list_locations() -> list[dict]:
    token = await _access_token()
    accounts = (await _get(f"{GBP_ACCT}/accounts", token)).get("accounts", [])
    locations: list[dict] = []
    for acct in accounts:
        acct_name = acct.get("name")
        if not acct_name:
            continue
        url = f"{GBP_INFO}/{acct_name}/locations?readMask={_LOCATION_READ_MASK}&pageSize=100"
        locations.extend((await _get(url, token)).get("locations", []))
    return locations


def _params_from_location(loc: dict, *, fallback_brand: str = "") -> tuple[ClientParams, str]:
    brand = (loc.get("title") or fallback_brand or "").strip()
    cats = loc.get("categories") or {}
    primary = (cats.get("primaryCategory") or {}).get("displayName", "")
    additional = [
        c.get("displayName", "")
        for c in cats.get("additionalCategories") or []
        if c.get("displayName")
    ]
    cities: list[str] = []
    for pi in ((loc.get("serviceArea") or {}).get("places") or {}).get("placeInfos") or []:
        name = (pi.get("placeName") or "").split(",")[0].strip()
        if name and name not in cities:
            cities.append(name)
    state = ((loc.get("storefrontAddress") or {}).get("administrativeArea", "") or "").strip()
    domain = ""
    if loc.get("websiteUri"):
        host = urlparse(loc["websiteUri"]).netloc or loc["websiteUri"]
        domain = host.replace("www.", "").strip("/")
    place_id = (loc.get("metadata") or {}).get("placeId", "")
    params = ClientParams(
        brand=brand,
        niche=(primary or "local services").lower(),
        state=state,
        domain=domain,
        aliases=[],
        cities=cities,
        services=[s.lower() for s in additional],
        competitors=[],
    )
    return (params, place_id)


async def params_from_gbp(
    *, location_name: str | None = None, brand_hint: str = "", authorized: list[str]
) -> tuple[ClientParams, str]:
    if not authorized:
        raise GbpSeedError("no authorized GBP location")
    if location_name and location_name not in authorized:
        raise GbpSeedError("no authorized GBP location")
    token = await _access_token()
    if location_name:
        loc = await _get(f"{GBP_INFO}/{location_name}?readMask={_LOCATION_READ_MASK}", token)
        return _params_from_location(loc, fallback_brand=brand_hint)
    locations: list[dict] = []
    for name in authorized:
        loc = await _get(f"{GBP_INFO}/{name}?readMask={_LOCATION_READ_MASK}", token)
        locations.append(loc)
    if not locations:
        raise GbpSeedError("no GBP locations found for this token")
    if len(locations) == 1:
        return _params_from_location(locations[0], fallback_brand=brand_hint)
    if brand_hint:
        hint = brand_hint.lower()
        for loc in locations:
            if hint in (loc.get("title") or "").lower():
                return _params_from_location(loc, fallback_brand=brand_hint)
    titles = ", ".join((loc.get("title") or "?" for loc in locations[:10]))
    raise GbpSeedError(
        f"{len(locations)} GBP locations managed - pass location_name (or a brand_hint). Candidates: {titles}"
    )
