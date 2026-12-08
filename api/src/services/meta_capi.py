from __future__ import annotations
import hashlib
import logging
import re
import time
import uuid
from typing import Any
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.crm import Contact

logger = logging.getLogger(__name__)
LIVE_CAPI_ENABLED: bool = False
GRAPH_API_VERSION = "v19.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
CAPI_TIMEOUT_S = 5.0
DEFAULT_CONFIG: dict[str, Any] = {
    "enabled": False,
    "pixel_id": "",
    "access_token": "",
    "test_event_code": "",
}


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _hash_email(email: str) -> str:
    return _sha256(email.strip().lower())


def _hash_phone(phone: str) -> str:
    digits = re.sub("\\D", "", phone or "")
    if len(digits) == 10:
        digits = "1" + digits
    return _sha256(digits)


def _hash_name(name: str) -> str:
    return _sha256(name.strip().lower())


def build_schedule_user_data(contact: Contact) -> dict[str, Any]:
    attribution = contact.attribution or {}
    user_data: dict[str, Any] = {}
    if contact.email:
        user_data["em"] = [_hash_email(contact.email)]
    if contact.phone:
        user_data["ph"] = [_hash_phone(contact.phone)]
    if getattr(contact, "first_name", None):
        user_data["fn"] = [_hash_name(contact.first_name)]
    if getattr(contact, "last_name", None):
        user_data["ln"] = [_hash_name(contact.last_name)]
    user_data["external_id"] = [_sha256(str(contact.id))]
    fbp = attribution.get("fbp")
    fbc = attribution.get("fbc")
    fbclid = attribution.get("fbclid")
    if fbp:
        user_data["fbp"] = fbp
    if fbc:
        user_data["fbc"] = fbc
    elif fbclid:
        user_data["fbc"] = f"fb.1.{int(time.time() * 1000)}.{fbclid}"
    if attribution.get("client_ip"):
        user_data["client_ip_address"] = attribution["client_ip"]
    if attribution.get("client_ua"):
        user_data["client_user_agent"] = attribution["client_ua"]
    return user_data


def _org_capi_config(org_settings: dict | None) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if org_settings:
        cfg.update(org_settings.get("meta_capi") or {})
    return cfg


async def maybe_fire_schedule_capi(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    contact: Contact | None,
    booking: Any,
    org_settings: dict | None = None,
) -> dict[str, Any]:
    try:
        if contact is None:
            return {"ok": True, "fired": False, "reason": "no_contact"}
        if org_settings is None:
            try:
                from src.services import calendar_connections as cc

                org_settings = await cc.load_org_settings(db, org_id)
            except Exception:
                org_settings = None
        cfg = _org_capi_config(org_settings)
        booking_id = str(getattr(booking, "id", "") or "")
        event_id = _sha256(f"{contact.id}:{booking_id}")[:40]
        user_data = build_schedule_user_data(contact)
        event = {
            "event_name": "Schedule",
            "event_time": int(time.time()),
            "event_id": event_id,
            "action_source": "system_generated",
            "user_data": user_data,
            "custom_data": {"value": 0, "currency": "USD"},
        }
        pixel_id = str(cfg.get("pixel_id") or "")
        access_token = str(cfg.get("access_token") or "")
        gated_off = (
            not LIVE_CAPI_ENABLED or not cfg.get("enabled") or (not pixel_id) or (not access_token)
        )
        if gated_off:
            logger.info(
                "meta_capi.schedule.dry_run org=%s contact=%s event_id=%s live=%s org_enabled=%s has_pixel=%s has_token=%s",
                org_id,
                contact.id,
                event_id,
                LIVE_CAPI_ENABLED,
                bool(cfg.get("enabled")),
                bool(pixel_id),
                bool(access_token),
            )
            return {
                "ok": True,
                "fired": False,
                "reason": "gated",
                "event_id": event_id,
                "event": event,
            }
        payload: dict[str, Any] = {"data": [event]}
        test_event_code = str(cfg.get("test_event_code") or "")
        if test_event_code:
            payload["test_event_code"] = test_event_code
        url = f"{GRAPH_BASE}/{pixel_id}/events?access_token={access_token}"
        async with httpx.AsyncClient(timeout=CAPI_TIMEOUT_S) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code >= 400:
            logger.warning("meta_capi.error status=%s", resp.status_code)
            return {"ok": False, "fired": False, "reason": "graph_error", "event_id": event_id}
        logger.info(
            "meta_capi.schedule.fired org=%s contact=%s event_id=%s test=%s",
            org_id,
            contact.id,
            event_id,
            bool(test_event_code),
        )
        return {"ok": True, "fired": True, "event_id": event_id}
    except Exception as exc:
        logger.warning("meta_capi.schedule.failed org=%s: %s", org_id, type(exc).__name__)
        return {"ok": False, "fired": False, "reason": "exception"}
