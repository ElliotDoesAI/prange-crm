from __future__ import annotations
import logging
from datetime import datetime
from urllib.parse import quote
import httpx

logger = logging.getLogger(__name__)
CALENDAR_API = "https://www.googleapis.com/calendar/v3"
CALENDAR_BASE = f"{CALENDAR_API}/calendars/primary/events"
FREEBUSY_URL = f"{CALENDAR_API}/freeBusy"
CALENDAR_LIST_URL = f"{CALENDAR_API}/users/me/calendarList"


def _rfc3339(dt: datetime) -> str:
    return dt.isoformat()


def _events_url(calendar_id: str) -> str:
    return f"{CALENDAR_API}/calendars/{quote(calendar_id, safe='')}/events"


async def create_meet_event(
    *,
    access_token: str,
    summary: str,
    start: datetime,
    end: datetime,
    attendee_email: str | None,
    timezone: str,
    request_id: str,
    host_email: str | None = None,
    calendar_id: str = "primary",
) -> dict | None:
    body: dict = {
        "summary": summary,
        "start": {"dateTime": _rfc3339(start), "timeZone": timezone},
        "end": {"dateTime": _rfc3339(end), "timeZone": timezone},
        "conferenceData": {
            "createRequest": {
                "requestId": request_id,
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
    }
    attendees: list[dict] = []
    for _em in (attendee_email, host_email):
        if _em and (not any((a["email"].lower() == _em.lower() for a in attendees))):
            attendees.append({"email": _em})
    if attendees:
        body["attendees"] = attendees
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(
                _events_url(calendar_id),
                params={"conferenceDataVersion": 1, "sendUpdates": "all"},
                json=body,
                headers=headers,
            )
        if resp.status_code >= 400:
            logger.warning("google_calendar.create_http status=%s", resp.status_code)
            return None
        data = resp.json() if resp.content else {}
    except Exception as exc:
        logger.warning("google_calendar.create_error %s", type(exc).__name__)
        return None
    event_id = data.get("id")
    meet_url = data.get("hangoutLink")
    if not meet_url:
        for ep in (data.get("conferenceData") or {}).get("entryPoints") or []:
            if ep.get("entryPointType") == "video" and ep.get("uri"):
                meet_url = ep["uri"]
                break
    if not event_id or not meet_url:
        logger.warning("google_calendar.create_no_link event_id=%s", event_id)
        return None
    return {"event_id": event_id, "meet_url": meet_url}


async def create_event(
    *,
    access_token: str,
    calendar_id: str,
    summary: str,
    start: datetime,
    end: datetime,
    attendee_email: str | None,
    timezone: str,
    description: str | None = None,
) -> str | None:
    body: dict = {
        "summary": summary,
        "start": {"dateTime": _rfc3339(start), "timeZone": timezone},
        "end": {"dateTime": _rfc3339(end), "timeZone": timezone},
    }
    if description:
        body["description"] = description
    if attendee_email:
        body["attendees"] = [{"email": attendee_email}]
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(_events_url(calendar_id), json=body, headers=headers)
        if resp.status_code >= 400:
            logger.warning("google_calendar.create_event_http status=%s", resp.status_code)
            return None
        data = resp.json() if resp.content else {}
    except Exception as exc:
        logger.warning("google_calendar.create_event_error %s", type(exc).__name__)
        return None
    return data.get("id")


async def patch_event_times(
    *,
    access_token: str,
    event_id: str,
    start: datetime,
    end: datetime,
    timezone: str,
    calendar_id: str = "primary",
) -> bool:
    body = {
        "start": {"dateTime": _rfc3339(start), "timeZone": timezone},
        "end": {"dateTime": _rfc3339(end), "timeZone": timezone},
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.patch(
                f"{_events_url(calendar_id)}/{quote(event_id, safe='')}", json=body, headers=headers
            )
        if resp.status_code >= 400:
            logger.warning("google_calendar.patch_http status=%s", resp.status_code)
            return False
        return True
    except Exception as exc:
        logger.warning("google_calendar.patch_error %s", type(exc).__name__)
        return False


async def delete_event(*, access_token: str, event_id: str, calendar_id: str = "primary") -> bool:
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.delete(
                f"{_events_url(calendar_id)}/{quote(event_id, safe='')}", headers=headers
            )
        if resp.status_code >= 400 and resp.status_code != 410:
            logger.warning("google_calendar.delete_http status=%s", resp.status_code)
            return False
        return True
    except Exception as exc:
        logger.warning("google_calendar.delete_error %s", type(exc).__name__)
        return False


async def list_calendars(access_token: str) -> list[dict]:
    headers = {"Authorization": f"Bearer {access_token}"}
    params = {
        "minAccessRole": "freeBusyReader",
        "maxResults": "250",
        "fields": "items(id,accessRole,primary,selected,summary)",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.get(CALENDAR_LIST_URL, headers=headers, params=params)
        if resp.status_code >= 400:
            logger.warning("google_calendar.calendarlist_http status=%s", resp.status_code)
            return []
        return (resp.json() or {}).get("items") or []
    except Exception as exc:
        logger.warning("google_calendar.calendarlist_error %s", type(exc).__name__)
        return []


async def freebusy(
    *,
    access_token: str,
    calendar_id: str | None = None,
    calendar_ids: list[str] | None = None,
    time_min: datetime,
    time_max: datetime,
    unverified_ids: list[str] | None = None,
) -> list[tuple[datetime, datetime]] | None:
    ids: list[str] = []
    for c in (calendar_ids or []) + ([calendar_id] if calendar_id else []):
        if c and c not in ids:
            ids.append(c)
    if not ids:
        return None
    body = {
        "timeMin": _rfc3339(time_min),
        "timeMax": _rfc3339(time_max),
        "items": [{"id": c} for c in ids[:50]],
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0)) as http:
            resp = await http.post(FREEBUSY_URL, json=body, headers=headers)
        if resp.status_code >= 400:
            logger.warning("google_calendar.freebusy_http status=%s", resp.status_code)
            return None
        data = resp.json() if resp.content else {}
    except Exception as exc:
        logger.warning("google_calendar.freebusy_error %s", type(exc).__name__)
        return None
    calendars = data.get("calendars") or {}
    out: list[tuple[datetime, datetime]] = []
    any_ok = False
    unverified: list[str] = []
    for cid in ids:
        cal = calendars.get(cid)
        if cal is None:
            logger.warning("google_calendar.freebusy_cal_missing %s", cid)
            unverified.append(cid)
            continue
        if cal.get("errors"):
            logger.warning(
                "google_calendar.freebusy_cal_errors %s %s", cid, str(cal["errors"])[:160]
            )
            unverified.append(cid)
            continue
        any_ok = True
        for span in cal.get("busy") or []:
            s = _parse_rfc3339(span.get("start"))
            e = _parse_rfc3339(span.get("end"))
            if s is not None and e is not None and (e > s):
                out.append((s, e))
    if unverified_ids is not None:
        unverified_ids.extend(unverified)
    if not any_ok:
        return None
    return out


def _parse_rfc3339(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        dt = datetime.fromisoformat(normalized)
    except (ValueError, TypeError):
        return None
    from datetime import timezone as _tz

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_tz.utc)
    return dt.astimezone(_tz.utc)
