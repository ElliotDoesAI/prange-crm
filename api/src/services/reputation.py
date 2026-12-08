from __future__ import annotations
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Activity
from src.core.models.crm import Contact
from src.services.timeline import record

ACTOR = "system:reputation"
DEFAULT_REQUEST_TEMPLATE = "Hi {{first_name}}, thanks for choosing {{company}}! If you have a moment, we'd really appreciate a quick Google review: {{review_url}}"


def review_url_for(place_id: str) -> str:
    return f"https://search.google.com/local/writereview?placeid={place_id.strip()}"


DEFAULT_DEDUPE_DAYS = 60


def normalize_config(stored: Any) -> dict[str, Any]:
    blob = stored if isinstance(stored, dict) else {}
    place_id = (blob.get("place_id") or "").strip()
    explicit = (blob.get("review_url") or "").strip()
    review_url = explicit or (review_url_for(place_id) if place_id else "")
    template = blob.get("request_template")
    if not isinstance(template, str) or not template.strip():
        template = DEFAULT_REQUEST_TEMPLATE
    reviews = blob.get("reviews")
    if not isinstance(reviews, list):
        reviews = []
    auto_channel = str(blob.get("auto_channel") or "sms").strip().lower()
    if auto_channel not in ("sms", "email"):
        auto_channel = "sms"
    try:
        dedupe_days = int(blob.get("dedupe_days", DEFAULT_DEDUPE_DAYS))
    except (TypeError, ValueError):
        dedupe_days = DEFAULT_DEDUPE_DAYS
    if dedupe_days < 0:
        dedupe_days = 0
    auto_tmpl = blob.get("auto_template")
    auto_template = (
        auto_tmpl.strip() if isinstance(auto_tmpl, str) and auto_tmpl.strip() else template
    )
    return {
        "place_id": place_id,
        "review_url": review_url,
        "request_template": template,
        "configured": bool(review_url),
        "reviews": reviews,
        "auto_send": bool(blob.get("auto_send", False)),
        "auto_channel": auto_channel,
        "auto_template": auto_template,
        "dedupe_days": dedupe_days,
    }


def apply_config_update(stored: Any, body: dict[str, Any]) -> dict[str, Any]:
    blob = dict(stored) if isinstance(stored, dict) else {}
    if "place_id" in body:
        blob["place_id"] = (body.get("place_id") or "").strip()
    if "review_url" in body:
        blob["review_url"] = (body.get("review_url") or "").strip()
    if "request_template" in body:
        tmpl = body.get("request_template")
        blob["request_template"] = tmpl.strip() if isinstance(tmpl, str) else ""
    if "auto_send" in body:
        blob["auto_send"] = bool(body.get("auto_send"))
    if "auto_channel" in body:
        ch = str(body.get("auto_channel") or "sms").strip().lower()
        blob["auto_channel"] = ch if ch in ("sms", "email") else "sms"
    if "auto_template" in body:
        at = body.get("auto_template")
        blob["auto_template"] = at.strip() if isinstance(at, str) else ""
    if "dedupe_days" in body:
        try:
            dd = int(body.get("dedupe_days"))
        except (TypeError, ValueError):
            dd = DEFAULT_DEDUPE_DAYS
        blob["dedupe_days"] = max(0, dd)
    return blob


def render_request(template: str, *, contact: Contact, company: str, review_url: str) -> str:
    first = (contact.first_name or "").strip()
    name = contact.full_name
    tokens = {
        "first_name": first or name or "there",
        "contact.first_name": first or name or "there",
        "company": company or "",
        "review_url": review_url or "",
    }
    out = template
    for key, val in tokens.items():
        out = out.replace("{{" + key + "}}", val).replace("{{ " + key + " }}", val)
    out = re.sub("\\{\\{\\s*[\\w.]+\\s*\\}\\}", "", out)
    return out.strip()


async def draft_review_request(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    contact: Contact,
    company: str,
    review_url: str,
    template: str,
    channel: str = "sms",
    conversation_id: uuid.UUID | None = None,
) -> Any:
    body = render_request(template, contact=contact, company=company, review_url=review_url)
    act = await record(
        db,
        org_id=org_id,
        contact_id=contact.id,
        kind="note",
        actor=ACTOR,
        conversation_id=conversation_id,
        body=body,
        meta={
            "suggestion": True,
            "review_request": True,
            "channel": channel,
            "review_url": review_url,
        },
    )
    return act


async def recent_review_request_exists(
    db: AsyncSession, *, org_id: uuid.UUID, contact_id: uuid.UUID, within_days: int
) -> bool:
    if within_days <= 0:
        return False
    cutoff = datetime.now(timezone.utc) - timedelta(days=within_days)
    row = (
        await db.execute(
            select(Activity.id)
            .where(
                Activity.org_id == org_id,
                Activity.contact_id == contact_id,
                Activity.meta["review_request"].astext == "true",
                Activity.created_at >= cutoff,
            )
            .limit(1)
        )
    ).first()
    return row is not None
