"""Authenticated phone inbox for one workspace and one dedicated provider account."""

import base64
import os
import re
from uuid import uuid4

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from fastapi.middleware.cors import CORSMiddleware

from . import provider
from .services.phone import is_stop_keyword, is_help_keyword
from .services.telnyx_verify import check_telnyx_webhook
from .store import add_message, database, get_thread

app = FastAPI(title=os.getenv("APP_NAME", "").strip() or "CRM")
if origin := os.getenv("MOBILE_WEB_ORIGIN", "").strip():
    app.add_middleware(CORSMiddleware, allow_origins=[origin],
                       allow_methods=["GET", "POST", "DELETE"],
                       allow_headers=["Authorization", "Content-Type", "X-Org-Id", "X-Impersonate-Token"])

PHONE = re.compile(r"\+[1-9][0-9]{7,14}")


async def member(authorization: str = Header(default=""), x_org_id: str = Header(default=""),
                 x_impersonate_token: str = Header(default="")):
    if not authorization.startswith("Bearer ") or x_impersonate_token:
        raise HTTPException(401, "A workspace session is required")
    workspace = provider.setting("PHONE_WORKSPACE_ID")
    if x_org_id and x_org_id != workspace:
        raise HTTPException(403, "Different workspace")
    url = provider.setting("SUPABASE_URL").rstrip("/")
    async with httpx.AsyncClient(timeout=8) as client:
        try:
            response = await client.get(f"{url}/auth/v1/user", headers={
                "Authorization": authorization, "apikey": provider.setting("SUPABASE_ANON_KEY"),
            })
        except httpx.RequestError:
            raise HTTPException(503, "Session verification unavailable") from None
    if not response.is_success:
        raise HTTPException(401, "Invalid session")
    metadata = response.json().get("app_metadata") or {}
    if metadata.get("phone_workspace") != workspace or metadata.get("phone_role") not in ("member", "admin"):
        raise HTTPException(403, "Phone workspace access required")
    return {**metadata, "user_id": response.json().get("id")}


def admin(user=Depends(member)):
    if user["phone_role"] != "admin":
        raise HTTPException(403, "Phone administrator required")


class Reply(BaseModel):
    body: str = Field(min_length=1, max_length=1600)


class Number(BaseModel):
    phone_number: str


@app.get("/numbers", dependencies=[Depends(admin)])
async def numbers(page: int = Query(1, ge=1)):
    return await provider.request("GET", "phone_numbers", params={"page[number]": page, "page[size]": 100})


@app.get("/numbers/search", dependencies=[Depends(admin)])
async def available(area_code: str = Query(pattern=r"^[2-9][0-9]{2}$")):
    return await provider.search(area_code)


@app.post("/numbers", dependencies=[Depends(admin)])
async def buy(data: Number):
    if not PHONE.fullmatch(data.phone_number):
        raise HTTPException(422, "Invalid number")
    return await provider.order(data.phone_number)


@app.delete("/numbers/{number_id}", dependencies=[Depends(admin)])
async def release(number_id: str):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,80}", number_id):
        raise HTTPException(422, "Invalid number identifier")
    await provider.request("DELETE", f"phone_numbers/{number_id}")
    return {"released": True}


def thread_by_id(thread_id, require_reply=False):
    with database() as db:
        row = db.execute("SELECT * FROM threads WHERE id=?", (thread_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Conversation not found")
        if require_reply and row["stopped"]:
            raise HTTPException(409, "Contact opted out")
        return dict(row)


@app.get("/conversations", dependencies=[Depends(member)])
def conversations(offset: int = Query(0, ge=0), limit: int = Query(30, ge=1, le=100),
                  search: str = "", view: str = "all"):
    with database() as db:
        filters = "WHERE archived=0 AND contact LIKE ? AND (? != 'unread' OR unread>0)"
        params = (f"%{search}%", view)
        total = db.execute("SELECT COUNT(*) FROM threads " + filters, params).fetchone()[0]
        rows = db.execute("""
            SELECT id, contact AS contact_phone, contact AS contact_name, id AS contact_id,
            unread AS unread_count, 'open' AS status, 'phone' AS channel,
            (SELECT created_at FROM messages WHERE thread=threads.id ORDER BY rowid DESC LIMIT 1) AS last_message_at,
            (SELECT body FROM messages WHERE thread=threads.id ORDER BY rowid DESC LIMIT 1) AS last_message_preview
            FROM threads """ + filters + " ORDER BY last_message_at DESC, id LIMIT ? OFFSET ?",
            (*params, limit, offset)).fetchall()
        return {"conversations": [dict(row) for row in rows], "total": total}


@app.get("/conversations/{thread_id}/messages", dependencies=[Depends(member)])
def history(thread_id: str):
    thread_by_id(thread_id)
    with database() as db:
        db.execute("UPDATE threads SET unread=0 WHERE id=?", (thread_id,))
        return [dict(row) for row in db.execute("SELECT * FROM messages WHERE thread=? ORDER BY rowid", (thread_id,))]


@app.post("/conversations/{thread_id}/messages", dependencies=[Depends(member)])
async def reply(thread_id: str, data: Reply):
    thread = thread_by_id(thread_id, require_reply=True)
    with database() as db:
        inbound_sms = db.execute(
            "SELECT 1 FROM messages WHERE thread=? AND direction='inbound' AND kind='sms' LIMIT 1",
            (thread_id,),
        ).fetchone()
    if not inbound_sms:
        raise HTTPException(409, "A reply requires an incoming text in this conversation")
    body = data.body.strip()
    if not body:
        raise HTTPException(422, "Reply is empty")
    sent = await provider.request("POST", "messages", body={
        "type": "SMS", "from": thread["local"], "to": thread["contact"], "text": body,
        "messaging_profile_id": provider.setting("TELNYX_MESSAGING_PROFILE_ID"),
    })
    with database() as db:
        add_message(db, sent["id"], thread_id, "outbound", "sms", body)
        return dict(db.execute("SELECT * FROM messages WHERE id=?", (sent["id"],)).fetchone())


class CallConsent(BaseModel):
    granted: bool
    method: str = Field(min_length=1, max_length=250)


@app.post("/conversations/{thread_id}/call-consent")
def record_call_consent(thread_id: str, data: CallConsent, user=Depends(member)):
    thread_by_id(thread_id)
    if not user.get("user_id"):
        raise HTTPException(403, "Staff identity required")
    if not data.method.strip():
        raise HTTPException(422, "Describe how consent was obtained or withdrawn")
    with database() as db:
        db.execute("INSERT INTO call_consent (thread, granted, actor, method) VALUES (?, ?, ?, ?)",
                   (thread_id, data.granted, user["user_id"], data.method.strip()))
    return {"granted": data.granted}


def call_allowed(thread_id):
    with database() as db:
        row = db.execute("SELECT granted FROM call_consent WHERE thread=? ORDER BY rowid DESC LIMIT 1",
                         (thread_id,)).fetchone()
    return bool(row and row["granted"])


@app.post("/conversations/{thread_id}/bridge")
async def manual_bridge(thread_id: str, user=Depends(member)):
    thread = thread_by_id(thread_id, require_reply=True)
    if not call_allowed(thread_id):
        raise HTTPException(409, "Recorded permission to call is required")
    rep = user.get("phone_callback") or ""
    if not PHONE.fullmatch(rep):
        raise HTTPException(422, "Configure the staff callback number")
    marker = uuid4().hex
    with database() as db:
        db.execute("INSERT INTO voice_calls VALUES (?, ?, 'rep')", (marker, thread_id))
    await provider.request("POST", "calls", body={
        "connection_id": provider.setting("TELNYX_CONNECTION_ID"), "to": rep, "from": thread["local"],
        "client_state": base64.b64encode(marker.encode()).decode(),
    })
    return {"status": "ringing_staff"}


@app.post("/conversations/{thread_id}/archive", dependencies=[Depends(member)])
def archive(thread_id: str):
    thread_by_id(thread_id)
    with database() as db:
        db.execute("UPDATE threads SET archived=1 WHERE id=?", (thread_id,))
    return {"archived": True}


@app.post("/conversations/{thread_id}/unread", dependencies=[Depends(member)])
def unread(thread_id: str):
    thread_by_id(thread_id)
    with database() as db:
        db.execute("UPDATE threads SET unread=MAX(unread,1) WHERE id=?", (thread_id,))
    return {"unread": True}


async def fallback(call_id, event_id):
    assistant = os.getenv("INBOUND_ASSISTANT_ID", "").strip()
    disclosure = os.getenv("INBOUND_ASSISTANT_DISCLOSURE", "You are speaking with an automated assistant").strip()
    if assistant and disclosure:
        with database() as db:
            db.execute("UPDATE voice_calls SET stage='disclosing' WHERE id=?", (call_id,))
        await provider.action(call_id, "speak", event_id, language="en-US", voice="female", payload=disclosure)
    else:
        with database() as db:
            db.execute("UPDATE voice_calls SET stage='voicemail_prompt' WHERE id=?", (call_id,))
        await provider.action(call_id, "speak", event_id, language="en-US", voice="female",
                              payload="Please leave a voicemail after this prompt. Your message will be transcribed.")


def marker_from(payload):
    try:
        return base64.b64decode(payload.get("client_state") or "", validate=True).decode("ascii")
    except (ValueError, UnicodeError):
        return ""


async def voice_event(kind, payload, event_id):
    call_id = payload.get("call_control_id")
    if not call_id:
        return
    marker = marker_from(payload)
    with database() as db:
        tracked = db.execute("SELECT * FROM voice_calls WHERE id=?", (marker or call_id,)).fetchone()
    if kind == "call.initiated" and payload.get("direction") == "incoming" and not marker:
        caller, local = payload.get("from", ""), payload.get("to", "")
        if not PHONE.fullmatch(caller) or not PHONE.fullmatch(local):
            return
        with database() as db:
            thread = get_thread(db, local, caller)
            db.execute("INSERT OR IGNORE INTO voice_calls VALUES (?, ?, 'inbound')", (call_id, thread["id"]))
        await provider.action(call_id, "answer", event_id)
    elif tracked:
        thread = thread_by_id(tracked["thread"])
        stage = tracked["stage"]
        if kind == "call.answered" and stage == "rep" and marker:
            if thread["stopped"] or not call_allowed(thread["id"]):
                await provider.action(call_id, "hangup", event_id)
            else:
                await provider.action(call_id, "transfer", event_id, to=thread["contact"], **{"from": thread["local"]})
                with database() as db:
                    db.execute("UPDATE voice_calls SET stage='connected' WHERE id=?", (marker,))
        elif kind == "call.answered" and stage == "inbound":
            staff = os.getenv("INBOUND_STAFF_NUMBER", "").strip()
            if PHONE.fullmatch(staff):
                # The marker ties the new staff leg to this incoming call only.
                tag = f"staff:{call_id}"
                with database() as db:
                    db.execute("INSERT OR IGNORE INTO voice_calls VALUES (?, ?, 'staff')", (tag, thread["id"]))
                await provider.request("POST", "calls", body={
                    "connection_id": provider.setting("TELNYX_CONNECTION_ID"), "command_id": event_id,
                    "link_to": call_id, "to": staff, "from": thread["local"], "timeout_secs": 20,
                    "client_state": base64.b64encode(tag.encode()).decode(),
                })
            else:
                await fallback(call_id, event_id)
        elif stage == "staff" and marker.startswith("staff:"):
            parent = marker.removeprefix("staff:")
            if kind == "call.answered":
                await provider.action(call_id, "bridge", event_id, call_control_id_to_bridge_with=parent)
                with database() as db:
                    db.execute("UPDATE voice_calls SET stage='connected' WHERE id=?", (marker,))
            elif kind == "call.hangup":
                await fallback(parent, event_id)
        elif kind == "call.speak.ended" and stage == "disclosing":
            assistant = os.getenv("INBOUND_ASSISTANT_ID", "").strip()
            disclosure = os.getenv("INBOUND_ASSISTANT_DISCLOSURE", "You are speaking with an automated assistant").strip()
            if assistant and disclosure:
                await provider.action(call_id, "ai_assistant_start", event_id, assistant={"id": assistant})
                with database() as db:
                    db.execute("UPDATE voice_calls SET stage='assistant' WHERE id=?", (call_id,))
            else:
                await fallback(call_id, event_id)
        elif kind == "call.speak.ended" and stage == "voicemail_prompt":
            await provider.action(call_id, "transcription_start", event_id, language="en", transcription_tracks="inbound")
            with database() as db:
                db.execute("UPDATE voice_calls SET stage='voicemail' WHERE id=?", (call_id,))
        elif kind == "call.transcription" and stage == "voicemail":
            data = payload.get("transcription_data") or {}
            if data.get("is_final") and data.get("transcript"):
                with database() as db:
                    add_message(db, event_id, thread["id"], "inbound", "voicemail", data["transcript"])
        if kind == "call.hangup" and stage != "voicemail":
            with database() as db:
                db.execute("DELETE FROM voice_calls WHERE id=?", (marker or call_id,))


@app.post("/webhooks/provider")
async def webhook(request: Request):
    raw = await request.body()
    ok, _ = check_telnyx_webhook(
        raw, request.headers.get("telnyx-signature-ed25519"), request.headers.get("telnyx-timestamp"),
        public_key=provider.setting("TELNYX_PUBLIC_KEY"),
    )
    if not ok:
        raise HTTPException(403, "Invalid webhook signature")
    event = (await request.json()).get("data") or {}
    kind, payload, event_id = event.get("event_type", ""), event.get("payload") or {}, event.get("id")
    if not event_id:
        raise HTTPException(422, "Missing event identifier")
    if kind == "message.received" and payload.get("messaging_profile_id") == provider.setting("TELNYX_MESSAGING_PROFILE_ID"):
        sender = (payload.get("from") or {}).get("phone_number", "")
        targets = payload.get("to") or []
        local = targets[0].get("phone_number", "") if len(targets) == 1 else ""
        if PHONE.fullmatch(sender) and PHONE.fullmatch(local):
            text = payload.get("text") or ""
            with database() as db:
                thread = get_thread(db, local, sender)
                if add_message(db, event_id, thread["id"], "inbound", "sms", text):
                    name = os.getenv("APP_NAME", "").strip() or "This workspace"
                    answer = None
                    if is_stop_keyword(text):
                        db.execute("UPDATE threads SET stopped=1 WHERE id=?", (thread["id"],))
                        answer = f"{name}: You have opted out. Reply START to resume texts."
                    elif is_help_keyword(text):
                        answer = f"{name}: Reply to this number for assistance. Reply STOP to opt out."
                    elif text.strip().upper() == "START":
                        db.execute("UPDATE threads SET stopped=0 WHERE id=?", (thread["id"],))
                    if answer:
                        db.execute("INSERT INTO keyword_replies(event_id, body) VALUES (?, ?)", (event_id, answer))
                pending = db.execute(
                    "UPDATE keyword_replies SET claimed_until=unixepoch()+30 "
                    "WHERE event_id=? AND sent=0 AND claimed_until<=unixepoch() RETURNING body",
                    (event_id,),
                ).fetchone()
                if pending is None and db.execute(
                    "SELECT 1 FROM keyword_replies WHERE event_id=? AND sent=0", (event_id,)
                ).fetchone():
                    raise HTTPException(503, "Keyword reply in progress")
            if pending:
                # Redelivery after a provider timeout uses the same idempotency key.
                try:
                    sent = await provider.request("POST", "messages", idempotency_key=event_id, body={
                        "type": "SMS", "from": local, "to": sender, "text": pending["body"],
                        "messaging_profile_id": payload["messaging_profile_id"],
                    })
                except Exception:
                    with database() as db:
                        db.execute("UPDATE keyword_replies SET claimed_until=0 WHERE event_id=?", (event_id,))
                    raise
                with database() as db:
                    db.execute("UPDATE keyword_replies SET sent=1 WHERE event_id=?", (event_id,))
                    add_message(db, sent["id"], thread["id"], "outbound", "sms", pending["body"])
    elif kind.startswith("call.") and payload.get("connection_id") == provider.setting("TELNYX_CONNECTION_ID"):
        await voice_event(kind, payload, event_id)
    return {"received": True}
