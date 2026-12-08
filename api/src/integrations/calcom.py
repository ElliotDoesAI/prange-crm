from __future__ import annotations
import json
import logging
import urllib.parse
from typing import Any
import httpx

logger = logging.getLogger(__name__)
from src.core.config import settings

CAL_BASE = settings.calcom_base_url.rstrip("/")
CAL_USERNAME = settings.calcom_username
DEFAULT_TZ = "UTC"
EVENT_TYPES = settings.calcom_event_types
_TIMEOUT = httpx.Timeout(20.0)


class CalcomError(RuntimeError):
    pass


async def get_slots(
    *, event_type_slug: str, start_iso: str, end_iso: str, timezone: str = DEFAULT_TZ
) -> dict[str, list[str]]:
    if event_type_slug not in EVENT_TYPES:
        raise CalcomError(f"unknown event type: {event_type_slug}")
    payload = {
        "json": {
            "isTeamEvent": False,
            "usernameList": [CAL_USERNAME],
            "eventTypeSlug": event_type_slug,
            "startTime": start_iso,
            "endTime": end_iso,
            "timeZone": timezone,
            "duration": None,
            "rescheduleUid": None,
            "orgSlug": None,
            "teamMemberEmail": None,
            "routedTeamMemberIds": None,
            "skipContactOwner": False,
            "routingFormResponseId": None,
            "email": None,
            "_isDryRun": False,
        },
        "meta": {
            "values": {
                "duration": ["undefined"],
                "orgSlug": ["undefined"],
                "teamMemberEmail": ["undefined"],
                "routingFormResponseId": ["undefined"],
            }
        },
    }
    url = f"{CAL_BASE}/api/trpc/slots/getSchedule?input=" + urllib.parse.quote(json.dumps(payload))
    async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
        resp = await http.get(url)
    if resp.status_code != 200:
        raise CalcomError(f"calcom.provider_error status={resp.status_code}")
    data = resp.json()
    slots = (((data.get("result") or {}).get("data") or {}).get("json") or {}).get("slots") or {}
    return {
        day: [s.get("time") for s in day_slots if s.get("time")] for day, day_slots in slots.items()
    }


async def create_booking(
    *,
    event_type_slug: str,
    start_iso: str,
    name: str,
    email: str,
    phone: str | None = None,
    notes: str = "",
    timezone: str = DEFAULT_TZ,
) -> dict[str, Any]:
    et = EVENT_TYPES.get(event_type_slug)
    if not et:
        raise CalcomError(f"unknown event type: {event_type_slug}")
    from datetime import datetime, timedelta

    start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    end_dt = start_dt + timedelta(minutes=et["length"])
    body = {
        "responses": {"name": name, "email": email, "guests": [], "notes": notes},
        "user": CAL_USERNAME,
        "start": start_dt.isoformat().replace("+00:00", "Z"),
        "end": end_dt.isoformat().replace("+00:00", "Z"),
        "eventTypeId": et["id"],
        "eventTypeSlug": event_type_slug,
        "timeZone": timezone,
        "language": "en",
        "metadata": {"source": "crm"},
        "hasHashedBookingLink": False,
    }
    if phone:
        body["responses"]["phone"] = phone
    async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
        resp = await http.post(f"{CAL_BASE}/api/book/event", json=body)
    if resp.status_code >= 400:
        raise CalcomError(f"calcom.provider_error status={resp.status_code}")
    return resp.json()
