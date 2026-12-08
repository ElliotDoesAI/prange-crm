from __future__ import annotations
import hashlib
import hmac
import json
import logging
import re
from urllib.parse import urlsplit, urlunsplit
from fastapi import APIRouter, Request, Response, status
from src.core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter()
_URL_RE = re.compile("https?://[^\\s]+", re.IGNORECASE)
_EMAIL_RE = re.compile("[A-Za-z0-9._%+\\-]+@[A-Za-z0-9.\\-]+\\.[A-Za-z]{2,}")
_JWT_RE = re.compile("[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+")
_HEX_RE = re.compile("\\b(?:[0-9a-fA-F]{64}|[0-9a-fA-F]{40}|[0-9a-fA-F]{32})\\b")
_BEARER_RE = re.compile("Bearer\\s+\\S+", re.IGNORECASE)


def _drop_url_query(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def _jwt_replace(match: re.Match[str]) -> str:
    segs = match.group(0).split(".")
    if not any((len(seg) >= 16 for seg in segs)):
        return match.group(0)
    if all((seg.isdigit() for seg in segs)):
        return match.group(0)
    return "[token]"


def _scrub(text) -> str:
    s = "" if text is None else str(text)
    s = _URL_RE.sub(lambda m: _drop_url_query(m.group(0)), s)
    s = _EMAIL_RE.sub("[email]", s)
    s = _JWT_RE.sub(_jwt_replace, s)
    s = _HEX_RE.sub("[token]", s)
    s = _BEARER_RE.sub("[token]", s)
    return s


def _clip(v):
    if v is None:
        return None
    return str(v)[:80].replace("`", "").replace("\n", " ")


def _extract(payload: dict) -> dict:
    data = payload.get("data") or {}
    issue = data.get("issue") or data.get("event") or {}
    meta = issue.get("metadata") or {}
    title = (
        issue.get("title")
        or payload.get("message")
        or payload.get("title")
        or meta.get("value")
        or "Sentry issue"
    )
    culprit = issue.get("culprit") or payload.get("culprit") or ""
    level = issue.get("level") or payload.get("level") or "error"
    url = issue.get("web_url") or issue.get("url") or payload.get("url") or ""
    project = (
        payload.get("project_name")
        or payload.get("project")
        or (data.get("project") or {}).get("slug")
        or "crm-backend"
    )
    tags: dict = {}
    for t in issue.get("tags") or payload.get("tags") or []:
        if isinstance(t, (list, tuple)) and len(t) == 2:
            tags[t[0]] = t[1]
        elif isinstance(t, dict):
            tags[t.get("key")] = t.get("value")
    return {
        "title": str(title)[:300],
        "culprit": str(culprit)[:200],
        "level": str(level),
        "url": str(url)[:400],
        "project": str(project)[:120],
        "service": tags.get("service"),
        "org_id": tags.get("org_id"),
    }


def _format(d: dict) -> str:
    icon = {"fatal": "💀", "error": "🔴", "warning": "🟠", "info": "🔵"}.get(
        d["level"].lower(), "🔴"
    )
    lines = [f"{icon} **Sentry - {d['project']}** ({d['level']})", f"**{d['title']}**"]
    if d["service"]:
        meta = f"service: `{d['service']}`"
        if d["org_id"]:
            meta += f" · org: `{d['org_id']}`"
        lines.append(meta)
    if d["culprit"]:
        lines.append(f"culprit: `{d['culprit']}`")
    if d["url"]:
        lines.append(d["url"])
    return "\n".join(lines)


def _hmac_hex_ok(raw: bytes, signature: str, current: str, previous: str) -> bool:
    provided = (signature or "").strip()
    for secret in (current, previous):
        if not secret:
            continue
        expected = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        if len(provided) == len(expected) and hmac.compare_digest(provided, expected):
            return True
    return False


@router.post("/internal/sentry-webhook")
async def sentry_webhook(request: Request) -> Response:
    current = (settings.sentry_webhook_token or "").strip()
    previous = (settings.sentry_webhook_token_previous or "").strip()
    if not current:
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    signature = (request.headers.get("Sentry-Hook-Signature") or "").strip()
    cl = request.headers.get("content-length")
    if cl and cl.isdigit() and int(cl) > 262144:
        return Response(status_code=413)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 262144:
            return Response(status_code=413)
        raw.extend(chunk)
    if not _hmac_hex_ok(raw, signature, current, previous):
        return Response(status_code=status.HTTP_403_FORBIDDEN)
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            payload = {}
    except Exception:
        payload = {}
    extracted = _extract(payload)
    for key in ("title", "culprit", "url", "service", "org_id"):
        val = extracted.get(key)
        if val is not None:
            extracted[key] = _scrub(str(val))
    extracted["service"] = _clip(extracted.get("service"))
    extracted["org_id"] = _clip(extracted.get("org_id"))
    text = _format(extracted)
    try:
        from src.services.team_chat_notify import notify_team

        await notify_team(channel="ops-alerts", text=text, username="sentry")
    except Exception as exc:
        logger.warning("sentry-webhook relay failed: %s", type(exc).__name__)
    return Response(status_code=status.HTTP_200_OK)
