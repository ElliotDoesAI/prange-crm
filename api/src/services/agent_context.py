from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact


def _iso(dt: Any) -> str | None:
    return dt.isoformat() if dt else None


async def build_contact_context(
    db: AsyncSession,
    contact_id: uuid.UUID,
    *,
    allowed_org_ids: set[uuid.UUID],
    activity_limit: int = 40,
) -> dict[str, Any] | None:
    contact = (
        await db.execute(select(Contact).where(Contact.id == contact_id))
    ).scalar_one_or_none()
    if contact is None or contact.org_id not in allowed_org_ids:
        return None
    org_id = contact.org_id
    acts = (
        (
            await db.execute(
                text(
                    "\n                SELECT id, kind, direction, left(coalesce(body,''), 400) AS body,\n                       actor, created_at, (meta->>'ai_summary') AS ai_summary\n                FROM crm.activities\n                WHERE org_id=:o AND contact_id=:c\n                ORDER BY created_at DESC NULLS LAST\n                LIMIT :lim\n                "
                ),
                {"o": str(org_id), "c": str(contact_id), "lim": activity_limit},
            )
        )
        .mappings()
        .all()
    )
    timeline = [
        {
            "source_id": str(a["id"]),
            "kind": a["kind"],
            "direction": a["direction"],
            "body": a["body"],
            "actor": a["actor"],
            "ai_summary": a["ai_summary"],
            "at": _iso(a["created_at"]),
        }
        for a in acts
    ]
    opps = (
        (
            await db.execute(
                text(
                    "\n                SELECT o.id, o.status, o.value, s.name AS stage, p.name AS pipeline, o.updated_at\n                FROM crm.opportunities o\n                LEFT JOIN crm.stages s ON s.id=o.stage_id\n                LEFT JOIN crm.pipelines p ON p.id=o.pipeline_id\n                WHERE o.org_id=:o2 AND o.contact_id=:c\n                ORDER BY o.updated_at DESC NULLS LAST\n                "
                ),
                {"o2": str(org_id), "c": str(contact_id)},
            )
        )
        .mappings()
        .all()
    )
    opportunities = [
        {
            "source_id": str(o["id"]),
            "pipeline": o["pipeline"],
            "stage": o["stage"],
            "status": o["status"],
            "value": float(o["value"]) if o["value"] is not None else None,
            "updated_at": _iso(o["updated_at"]),
        }
        for o in opps
    ]
    bookings: list[dict] = []
    try:
        async with db.begin_nested():
            bks = (
                (
                    await db.execute(
                        text(
                            "SELECT id, start_utc, status FROM crm.bookings WHERE org_id=:o AND contact_id=:c ORDER BY start_utc DESC NULLS LAST LIMIT 10"
                        ),
                        {"o": str(org_id), "c": str(contact_id)},
                    )
                )
                .mappings()
                .all()
            )
        bookings = [
            {"source_id": str(b["id"]), "start": _iso(b["start_utc"]), "status": b["status"]}
            for b in bks
        ]
    except Exception:
        bookings = []
    inbound = sum((1 for t in timeline if t["direction"] == "inbound"))
    outbound = sum((1 for t in timeline if t["direction"] == "outbound"))
    last_inbound = next((t["at"] for t in timeline if t["direction"] == "inbound"), None)
    return {
        "contact": {
            "id": str(contact.id),
            "name": f"{contact.first_name or ''} {contact.last_name or ''}".strip() or None,
            "first_name": contact.first_name,
            "last_name": contact.last_name,
            "email": contact.email,
            "phone": contact.phone,
            "company": contact.company,
            "source": contact.source,
            "tags": contact.tags or [],
            "custom": contact.custom or {},
            "dnc": getattr(contact, "dnc", None),
            "created_at": _iso(contact.created_at),
        },
        "timeline": timeline,
        "opportunities": opportunities,
        "bookings": bookings,
        "calls": [event for event in timeline if event["kind"] == "call"],
        "signals": {
            "activity_count": len(timeline),
            "inbound": inbound,
            "outbound": outbound,
            "last_inbound_at": last_inbound,
            "open_opps": sum((1 for o in opportunities if o["status"] == "open")),
            "has_booking": len(bookings) > 0,
            "has_call": any(event["kind"] == "call" for event in timeline),
        },
    }
