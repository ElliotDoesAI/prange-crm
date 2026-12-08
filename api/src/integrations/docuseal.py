from __future__ import annotations
import logging
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit
import httpx
from src.core.config import settings

logger = logging.getLogger(__name__)
_TIMEOUT = httpx.Timeout(30.0)
_EVENT_STATUS = {
    "form.viewed": "viewed",
    "form.opened": "viewed",
    "submission.created": "sent",
    "form.completed": "signed",
    "submission.completed": "signed",
    "form.declined": "declined",
}


def is_configured() -> bool:
    return bool((settings.docuseal_api_key or "").strip())


def _base_url() -> str:
    if not settings.docuseal_base_url:
        raise ValueError("Configure the document signing service URL")
    return settings.docuseal_base_url.rstrip("/")


def _headers() -> dict[str, str]:
    return {"X-Auth-Token": settings.docuseal_api_key or "", "Content-Type": "application/json"}


def submission_url(slug: str) -> str:
    return f"{_base_url()}/s/{slug}"


async def list_templates(limit: int = 100) -> list[dict[str, Any]] | None:
    if not is_configured():
        logger.warning("docuseal.list_templates: not configured")
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(
                f"{_base_url()}/api/templates", headers=_headers(), params={"limit": limit}
            )
        if resp.status_code != 200:
            logger.warning("docuseal.list_templates status=%s", resp.status_code)
            return None
        return (resp.json() or {}).get("data") or []
    except httpx.HTTPError as e:
        logger.warning("docuseal.list_templates.transport_error")
        return None


async def get_template(template_id: int) -> dict[str, Any] | None:
    if not is_configured():
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(f"{_base_url()}/api/templates/{template_id}", headers=_headers())
        if resp.status_code != 200:
            logger.info("docuseal.get_template %s -> http_%s", template_id, resp.status_code)
            return None
        return resp.json()
    except httpx.HTTPError as e:
        logger.warning("docuseal.get_template.transport_error")
        return None


async def create_submission_from_template(
    *,
    template_id: int,
    submitter: dict[str, Any],
    fields: dict[str, Any] | None = None,
    send_email: bool = True,
    completed_redirect_url: str | None = None,
) -> dict[str, Any] | None:
    if not is_configured():
        logger.warning("docuseal.create_submission: not configured")
        return None
    submitter_payload: dict[str, Any] = {
        "role": submitter.get("role") or "First Party",
        "email": submitter.get("email"),
        "name": submitter.get("name"),
    }
    if fields:
        submitter_payload["values"] = {k: v for k, v in fields.items() if v is not None}
    if completed_redirect_url:
        submitter_payload["completed_redirect_url"] = completed_redirect_url
    body = {"template_id": template_id, "send_email": send_email, "submitters": [submitter_payload]}
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.post(f"{_base_url()}/api/submissions", headers=_headers(), json=body)
        if resp.status_code >= 400:
            logger.warning("docuseal.create_submission status=%s", resp.status_code)
            return None
        data = resp.json()
    except httpx.HTTPError as e:
        logger.warning("docuseal.create_submission.transport_error")
        return None
    submitters_raw = data if isinstance(data, list) else data.get("submitters") or []
    if not submitters_raw:
        logger.warning("docuseal.create_submission: empty response")
        return None
    first = submitters_raw[0]
    submission_id = first.get("submission_id") or (
        data.get("id") if isinstance(data, dict) else None
    )
    slug = first.get("slug")
    submitters = [
        {"email": s.get("email"), "slug": s.get("slug"), "role": s.get("role")}
        for s in submitters_raw
    ]
    return {
        "submission_id": submission_id,
        "slug": slug,
        "submitters": submitters,
        "signing_url": submission_url(slug) if slug else None,
        "raw": data,
    }


async def get_submission(submission_id: int) -> dict[str, Any] | None:
    if not is_configured():
        logger.warning("docuseal.get_submission: not configured")
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(
                f"{_base_url()}/api/submissions/{submission_id}", headers=_headers()
            )
        if resp.status_code != 200:
            logger.warning("docuseal.get_submission status=%s", resp.status_code)
            return None
        return resp.json()
    except httpx.HTTPError as e:
        logger.warning("docuseal.get_submission.transport_error")
        return None


async def send_submitter_email(submitter_id: int) -> dict[str, Any] | None:
    if not is_configured():
        logger.warning("docuseal.send_submitter_email: not configured")
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.put(
                f"{_base_url()}/api/submitters/{submitter_id}",
                headers=_headers(),
                json={"send_email": True},
            )
        if resp.status_code >= 400:
            logger.warning("docuseal.send_submitter_email status=%s", resp.status_code)
            return None
        return resp.json()
    except httpx.HTTPError as e:
        logger.warning("docuseal.send_submitter_email.transport_error")
        return None


def failure_note(op: str, detail: str) -> dict[str, Any]:
    return {"op": op, "detail": (detail or "")[:300], "at": datetime.now(UTC).isoformat()}


async def list_documents(submission_id: int) -> list[dict[str, Any]] | None:
    if not is_configured():
        logger.warning("docuseal.list_documents: not configured")
        return None
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(
                f"{_base_url()}/api/submissions/{submission_id}/documents", headers=_headers()
            )
        if resp.status_code == 200:
            data = resp.json() or {}
            docs = data.get("documents") if isinstance(data, dict) else data
            if docs:
                return docs
        else:
            logger.warning("docuseal.list_documents status=%s", resp.status_code)
    except httpx.HTTPError as e:
        logger.warning("docuseal.list_documents.transport_error")
    sub = await get_submission(submission_id)
    if sub and (sub.get("documents") or []):
        return sub["documents"]
    return None


async def download_document(submission_id: int) -> bytes | None:
    docs = await list_documents(submission_id)
    if not docs:
        logger.warning("docuseal.download_document %s: no documents available", submission_id)
        return None
    url = (docs[0] or {}).get("url") or ""
    if not url:
        logger.warning("docuseal.download_document %s: document has no url", submission_id)
        return None
    parsed = urlsplit(url)
    if parsed.path:
        url = f"{_base_url()}{parsed.path}"
        if parsed.query:
            url = f"{url}?{parsed.query}"
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT, follow_redirects=True) as http:
            resp = await http.get(url)
            if resp.status_code in (401, 403):
                resp = await http.get(url, headers=_headers())
        if resp.status_code != 200 or not resp.content:
            logger.warning(
                "docuseal.download_document %s -> http_%s (%s bytes)",
                submission_id,
                resp.status_code,
                len(resp.content or b""),
            )
            return None
        return resp.content
    except httpx.HTTPError as e:
        logger.warning("docuseal.download_document.transport_error")
        return None


def parse_webhook(payload: dict[str, Any]) -> dict[str, Any]:
    event_type = payload.get("event_type") or payload.get("event") or ""
    data = payload.get("data") or {}
    submission_id = data.get("submission_id")
    if submission_id is None and event_type.startswith("submission"):
        submission_id = data.get("id")
    submitter = data
    if event_type.startswith("submission"):
        subs = data.get("submitters") or []
        submitter = subs[0] if subs else {}
    return {
        "event_type": event_type,
        "status": _EVENT_STATUS.get(event_type),
        "submission_id": submission_id,
        "submitter_slug": submitter.get("slug") if isinstance(submitter, dict) else None,
        "email": submitter.get("email") if isinstance(submitter, dict) else None,
        "completed_at": (submitter or {}).get("completed_at")
        if isinstance(submitter, dict)
        else None,
        "declined_at": (submitter or {}).get("declined_at")
        if isinstance(submitter, dict)
        else None,
    }
