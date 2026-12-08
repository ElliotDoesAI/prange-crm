from __future__ import annotations
from src.core.config import settings as product_settings
from datetime import datetime, timezone

PRODID = f"-//{product_settings.app_name}//{product_settings.app_name} Scheduling//EN"


def _utc_stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _escape_text(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _fold(line: str) -> str:
    raw = line.encode("utf-8")
    if len(raw) <= 75:
        return line
    out: list[bytes] = []
    idx, limit = (0, 75)
    while idx < len(raw):
        chunk = raw[idx : idx + limit]
        while chunk and chunk[-1] & 192 == 128 and (len(chunk) == limit):
            chunk = chunk[:-1]
        out.append(chunk)
        idx += len(chunk)
        limit = 74
    return "\r\n ".join((c.decode("utf-8") for c in out))


def _attendee_line(email: str, name: str | None, role: str) -> str:
    cn = f";CN={_escape_text(name)}" if name else ""
    return f"ATTENDEE{cn};ROLE={role};PARTSTAT=NEEDS-ACTION;RSVP=TRUE:mailto:{email}"


def build_ics(
    *,
    uid: str,
    dtstart: datetime,
    dtend: datetime,
    summary: str,
    organizer_email: str,
    organizer_name: str | None = None,
    attendees: list[tuple[str, str | None]] | None = None,
    description: str | None = None,
    location: str | None = None,
    url: str | None = None,
    method: str = "REQUEST",
    status: str = "CONFIRMED",
    sequence: int = 0,
    dtstamp: datetime | None = None,
) -> str:
    stamp = _utc_stamp(dtstamp or datetime.now(timezone.utc))
    org_cn = f";CN={_escape_text(organizer_name)}" if organizer_name else ""
    lines: list[str] = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{_utc_stamp(dtstart)}",
        f"DTEND:{_utc_stamp(dtend)}",
        f"SUMMARY:{_escape_text(summary)}",
        f"SEQUENCE:{int(sequence)}",
        f"STATUS:{status}",
        f"ORGANIZER{org_cn}:mailto:{organizer_email}",
    ]
    if description:
        lines.append(f"DESCRIPTION:{_escape_text(description)}")
    if location:
        lines.append(f"LOCATION:{_escape_text(location)}")
    if url:
        lines.append(f"URL:{url}")
    for email, name in attendees or []:
        if email:
            lines.append(_attendee_line(email, name, "REQ-PARTICIPANT"))
    lines += ["END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join((_fold(ln) for ln in lines)) + "\r\n"
