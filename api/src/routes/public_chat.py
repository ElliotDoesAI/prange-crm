from __future__ import annotations
import logging
from pathlib import Path
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field, StrictBool
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import clear_bypass_and_set_org, get_db_public
from src.services import chat_widget

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/public/chat", tags=["public-chat"])
_CORS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type",
    "Access-Control-Max-Age": "86400",
}
_WIDGET_JS_PATH = Path(__file__).resolve().parent.parent / "static" / "chat-widget.js"
_widget_js_cache: str | None = None


def _load_widget_js() -> str:
    global _widget_js_cache
    if _widget_js_cache is None:
        try:
            _widget_js_cache = _WIDGET_JS_PATH.read_text(encoding="utf-8")
        except Exception:
            logger.exception("chat_widget.loader_read_failed path=%s", _WIDGET_JS_PATH)
            _widget_js_cache = "/* crm chat widget unavailable */"
    return _widget_js_cache


class ChatMessageIn(BaseModel):
    key: str = Field(min_length=1, max_length=120)
    name: str | None = Field(default=None, max_length=120)
    sms_consent: StrictBool = False
    sms_consent_text: str | None = Field(default=None, max_length=1000)
    phone: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=200)
    message: str = Field(min_length=1, max_length=2000)
    page_url: str | None = Field(default=None, max_length=500)
    session_id: str | None = Field(default=None, max_length=80)
    attribution: dict | None = Field(default=None)


@router.options("/config")
@router.options("/message")
async def chat_preflight() -> Response:
    return Response(status_code=204, headers=_CORS)


@router.get("/widget.js")
async def widget_js() -> Response:
    return Response(
        content=_load_widget_js(),
        media_type="application/javascript",
        headers={**_CORS, "Cache-Control": "public, max-age=300"},
    )


@router.get("/config")
async def get_config(
    key: str = Query(..., min_length=1, max_length=120), db: AsyncSession = Depends(get_db_public)
) -> Response:
    resolved = await chat_widget.resolve_enabled_widget(db, key)
    if resolved is None:
        return JSONResponse({"enabled": False}, headers=_CORS)
    cfg = resolved[1]
    return JSONResponse(chat_widget.public_widget_config(cfg), headers=_CORS)


@router.post("/message")
async def post_message(body: ChatMessageIn, db: AsyncSession = Depends(get_db_public)) -> Response:
    resolved = await chat_widget.resolve_enabled_widget(db, body.key)
    if resolved is None:
        return JSONResponse(
            {"ok": False, "error": "widget not found"}, status_code=404, headers=_CORS
        )
    org, cfg = resolved
    if (cfg.get("require_phone") and not (body.phone or "").strip()) or (
        (body.phone or "").strip()
        and (not body.sms_consent or body.sms_consent_text != chat_widget.widget_consent_text(cfg))
    ):
        return JSONResponse(
            {"ok": False, "error": "A phone number and consent are required for text replies."},
            status_code=422,
            headers=_CORS,
        )
    if not (body.phone or body.email):
        return JSONResponse(
            {"ok": False, "error": "phone or email required"}, status_code=422, headers=_CORS
        )
    try:
        await clear_bypass_and_set_org(db, org.id)
        result = await chat_widget.ingest_chat_message(
            db,
            org=org,
            cfg=cfg,
            name=body.name,
            phone=body.phone,
            sms_consent=body.sms_consent,
            email=body.email,
            message=body.message,
            page_url=body.page_url,
            session_id=body.session_id,
            attribution=body.attribution,
        )
    except Exception:
        logger.exception("webchat.ingest_failed key=%s", (body.key or "")[:8])
        return JSONResponse({"ok": False, "error": "server error"}, status_code=500, headers=_CORS)
    return JSONResponse({"ok": True, "reply": result.get("ack")}, headers=_CORS)
