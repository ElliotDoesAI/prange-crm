from __future__ import annotations
import base64
import logging
from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import urlencode
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
SCOPE_CALENDAR_EVENTS = "https://www.googleapis.com/auth/calendar.events"
SCOPE_CALENDAR_READONLY = "https://www.googleapis.com/auth/calendar.readonly"
SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly",
    SCOPE_CALENDAR_EVENTS,
    SCOPE_CALENDAR_READONLY,
    "openid",
    "email",
]
CALENDAR_ONLY_SCOPES = [SCOPE_CALENDAR_EVENTS, SCOPE_CALENDAR_READONLY, "openid", "email"]


def calendar_oauth_credentials() -> tuple[str, str]:
    cid = settings.google_calendar_oauth_client_id or settings.google_oauth_client_id
    secret = settings.google_calendar_oauth_client_secret or settings.google_oauth_client_secret
    return (cid, secret)


def calendar_freebusy_scope_granted(scopes: str | None) -> bool:
    granted = set((scopes or "").split())
    return bool(
        granted
        & {
            SCOPE_CALENDAR_READONLY,
            "https://www.googleapis.com/auth/calendar",
            "https://www.googleapis.com/auth/calendar.freebusy",
        }
    )


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
GMAIL_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
GMAIL_SEND_URL = f"{GMAIL_BASE}/messages/send"


def oauth_authorize_url_mailbox(state: str, redirect_uri: str) -> str:
    params = {
        "client_id": settings.google_oauth_client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


def oauth_authorize_url_calendar(state: str, redirect_uri: str) -> str:
    client_id, _ = calendar_oauth_credentials()
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(CALENDAR_ONLY_SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "false",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def _email_from_token(access_token: str, id_token: str | None) -> str | None:
    if id_token:
        try:
            payload_b64 = id_token.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            import json

            claims = json.loads(base64.urlsafe_b64decode(payload_b64))
            email = claims.get("email")
            if email:
                return email
        except Exception as exc:
            logger.warning("google_mail.id_token_decode_failed %s", type(exc).__name__)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as http:
            resp = await http.get(
                GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"}
            )
        if resp.status_code < 400:
            return resp.json().get("email")
        logger.warning("google_mail.userinfo_http status=%s", resp.status_code)
    except Exception as exc:
        logger.warning("google_mail.userinfo_error %s", type(exc).__name__)
    return None


async def exchange_code(
    code: str, redirect_uri: str, *, client_id: str | None = None, client_secret: str | None = None
) -> dict:
    data = {
        "code": code,
        "client_id": client_id or settings.google_oauth_client_id,
        "client_secret": client_secret or settings.google_oauth_client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
        resp = await http.post(GOOGLE_TOKEN_URL, data=data)
    resp.raise_for_status()
    tok = resp.json()
    access_token = tok.get("access_token")
    email = await _email_from_token(access_token, tok.get("id_token"))
    return {
        "access_token": access_token,
        "refresh_token": tok.get("refresh_token"),
        "expires_in": tok.get("expires_in"),
        "email": email,
        "scope": tok.get("scope"),
    }


async def refresh(
    refresh_token: str, *, client_id: str | None = None, client_secret: str | None = None
) -> dict:
    data = {
        "refresh_token": refresh_token,
        "client_id": client_id or settings.google_oauth_client_id,
        "client_secret": client_secret or settings.google_oauth_client_secret,
        "grant_type": "refresh_token",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
        resp = await http.post(GOOGLE_TOKEN_URL, data=data)
    resp.raise_for_status()
    tok = resp.json()
    return {"access_token": tok.get("access_token"), "expires_in": tok.get("expires_in")}


def _build_raw(
    *,
    from_email: str,
    to: str,
    subject: str,
    body_text: str,
    in_reply_to: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    from_name: str | None = None,
    ics: str | None = None,
    ics_method: str = "REQUEST",
) -> str:
    msg = EmailMessage()
    msg["From"] = formataddr((from_name, from_email)) if from_name else from_email
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    if bcc:
        msg["Bcc"] = bcc
    msg["Subject"] = subject
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = in_reply_to
    msg.set_content(body_text)
    if ics:
        msg.add_attachment(
            ics.encode("utf-8"),
            maintype="text",
            subtype="calendar",
            filename="invite.ics",
            params={"method": ics_method, "charset": "UTF-8"},
        )
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


async def send_email(
    *,
    from_email: str,
    access_token: str,
    to: str,
    subject: str,
    body_text: str,
    in_reply_to: str | None = None,
    thread_id: str | None = None,
    cc: str | None = None,
    bcc: str | None = None,
    from_name: str | None = None,
    ics: str | None = None,
    ics_method: str = "REQUEST",
) -> dict:
    raw = _build_raw(
        from_email=from_email,
        to=to,
        subject=subject,
        body_text=body_text,
        in_reply_to=in_reply_to,
        cc=cc,
        bcc=bcc,
        from_name=from_name,
        ics=ics,
        ics_method=ics_method,
    )
    payload: dict = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(GMAIL_SEND_URL, json=payload, headers=headers)
        if resp.status_code >= 400:
            logger.warning("google_mail.send_http status=%s", resp.status_code)
            return {"status": "failed", "message_id": None, "thread_id": None}
        data = resp.json() if resp.content else {}
        return {"status": "sent", "message_id": data.get("id"), "thread_id": data.get("threadId")}
    except Exception as exc:
        logger.warning("google_mail.send_error %s", type(exc).__name__)
        return {"status": "failed", "message_id": None, "thread_id": None}


async def get_profile(access_token: str) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(15.0)) as http:
        resp = await http.get(
            f"{GMAIL_BASE}/profile", headers={"Authorization": f"Bearer {access_token}"}
        )
    resp.raise_for_status()
    return resp.json()


async def list_new_inbox_message_ids(
    access_token: str, start_history_id: str
) -> tuple[list[str], str | None]:
    ids: list[str] = []
    latest: str | None = start_history_id
    params: dict = {
        "startHistoryId": start_history_id,
        "historyTypes": "messageAdded",
        "labelId": "INBOX",
        "maxResults": 100,
    }
    headers = {"Authorization": f"Bearer {access_token}"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
        while True:
            resp = await http.get(f"{GMAIL_BASE}/history", params=params, headers=headers)
            if resp.status_code == 404:
                return ([], None)
            resp.raise_for_status()
            data = resp.json()
            if data.get("historyId"):
                latest = data["historyId"]
            for h in data.get("history", []):
                for added in h.get("messagesAdded", []):
                    msg = added.get("message") or {}
                    if msg.get("id"):
                        ids.append(msg["id"])
            token = data.get("nextPageToken")
            if not token:
                break
            params["pageToken"] = token
    return (list(dict.fromkeys(ids)), latest)


async def list_recent_inbox_message_ids(access_token: str, max_results: int = 25) -> list[str]:
    ids: list[str] = []
    params: dict = {"labelIds": "INBOX", "maxResults": max(1, min(max_results, 100))}
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.get(f"{GMAIL_BASE}/messages", params=params, headers=headers)
        if resp.status_code >= 400:
            logger.warning("google_mail.list_recent_http status=%s", resp.status_code)
            return []
        for m in resp.json().get("messages", []) or []:
            if m.get("id"):
                ids.append(m["id"])
    except Exception as exc:
        logger.warning("google_mail.list_recent_error %s", type(exc).__name__)
    return ids


def _walk_for_text(part: dict) -> str | None:
    if part.get("mimeType") == "text/plain":
        data = (part.get("body") or {}).get("data")
        if data:
            try:
                return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
                    "utf-8", errors="replace"
                )
            except Exception:
                return None
    for child in part.get("parts") or []:
        found = _walk_for_text(child)
        if found:
            return found
    return None


async def get_message(access_token: str, message_id: str) -> dict | None:
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.get(
                f"{GMAIL_BASE}/messages/{message_id}", params={"format": "full"}, headers=headers
            )
        if resp.status_code >= 400:
            logger.warning("google_mail.get_message_http status=%s", resp.status_code)
            return None
        data = resp.json()
    except Exception as exc:
        logger.warning("google_mail.get_message_error %s", type(exc).__name__)
        return None
    payload = data.get("payload") or {}
    hdrs = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}

    def _addr(value: str | None) -> str | None:
        if not value:
            return None
        import email.utils

        _, addr = email.utils.parseaddr(value)
        return addr.lower() or None

    return {
        "id": data.get("id"),
        "thread_id": data.get("threadId"),
        "label_ids": data.get("labelIds") or [],
        "from_email": _addr(hdrs.get("from")),
        "from_header": hdrs.get("from"),
        "to_email": _addr(hdrs.get("to")),
        "subject": hdrs.get("subject") or "",
        "message_id_header": hdrs.get("message-id"),
        "body_text": _walk_for_text(payload) or data.get("snippet") or "",
        "snippet": data.get("snippet") or "",
    }
