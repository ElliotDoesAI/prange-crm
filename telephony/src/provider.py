"""Telnyx request shapes for a single dedicated provider account."""

import os

import httpx
from fastapi import HTTPException


def setting(name):
    value = os.getenv(name, "").strip()
    if not value or value == "changeme":
        raise HTTPException(503, f"Configure {name}")
    return value


async def request(method, path, *, body=None, params=None, idempotency_key=None):
    headers = {"Authorization": f"Bearer {setting('TELNYX_API_KEY')}"}
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key
    try:
        async with httpx.AsyncClient(base_url="https://api.telnyx.com/v2/", timeout=15) as client:
            response = await client.request(method, path.lstrip("/"), headers=headers, json=body, params=params)
    except httpx.RequestError:
        raise HTTPException(502, "Provider unavailable") from None
    if not response.is_success:
        raise HTTPException(502, f"Provider rejected the request ({response.status_code})")
    return response.json().get("data") if response.content else None


async def search(area_code):
    return await request("GET", "available_phone_numbers", params=[
        ("filter[country_code]", "US"), ("filter[national_destination_code]", area_code),
        ("filter[limit]", "20"), ("filter[features][]", "sms"), ("filter[features][]", "voice"),
    ])


async def order(number):
    return await request("POST", "number_orders", body={
        "phone_numbers": [{"phone_number": number}],
        "connection_id": setting("TELNYX_CONNECTION_ID"),
        "messaging_profile_id": setting("TELNYX_MESSAGING_PROFILE_ID"),
    })


async def action(call_id, name, event_id, **options):
    from urllib.parse import quote

    return await request("POST", f"calls/{quote(call_id, safe='')}/actions/{name}",
                         body={"command_id": event_id, **options})
