from __future__ import annotations
import hashlib
import hmac
import json
import time
from fastapi import APIRouter, HTTPException, Request
from src.core.config import settings
from src.core.database import get_db_context
from src.routes._http import http_errors
from src.services.administration import billing_hooks as billing_hooks_app

router = APIRouter(prefix="/billing", tags=["billing"])
_WEBHOOK_TOLERANCE_SECONDS = 300


def _verify_stripe_signature(payload: bytes, sig_header: str, secret: str) -> dict:
    if not secret or secret == "WEBHOOK_SECRET_REDACTED":
        raise HTTPException(status_code=503, detail="stripe webhook secret not configured")
    timestamp: str | None = None
    v1_sigs: list[str] = []
    for part in sig_header.split(","):
        key, _, value = part.partition("=")
        key, value = (key.strip(), value.strip())
        if key == "t":
            timestamp = value
        elif key == "v1":
            v1_sigs.append(value)
    if not timestamp or not v1_sigs:
        raise HTTPException(status_code=400, detail="malformed signature header")
    try:
        ts_int = int(timestamp)
    except ValueError:
        raise HTTPException(status_code=400, detail="bad signature timestamp")
    if abs(time.time() - ts_int) > _WEBHOOK_TOLERANCE_SECONDS:
        raise HTTPException(status_code=400, detail="signature timestamp outside tolerance")
    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    if not any((hmac.compare_digest(expected, sig) for sig in v1_sigs)):
        raise HTTPException(status_code=400, detail="signature mismatch")
    try:
        return json.loads(payload.decode())
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="invalid payload")


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request) -> dict:
    payload = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    if not sig_header:
        raise HTTPException(status_code=400, detail="missing signature")
    event = _verify_stripe_signature(payload, sig_header, settings.stripe_webhook_secret)
    event_type = event.get("type", "")
    obj = (event.get("data") or {}).get("object") or {}
    connected_account = event.get("account")
    async with get_db_context(system="billing.stripe_webhook") as db:
        with http_errors():
            await billing_hooks_app(db).dispatch(
                event_type, obj, connected_account, event_id=event.get("id")
            )
    return {"received": True, "type": event_type}
