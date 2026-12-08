from __future__ import annotations
import logging
from datetime import UTC, datetime
from typing import Any
import httpx
from src.core.config import settings
from src.integrations import docuseal

logger = logging.getLogger(__name__)
_TIMEOUT = httpx.Timeout(30.0)
ARCHIVE_BUCKET = settings.docuseal_archive_bucket
SIGNED_URL_TTL_SECONDS = 365 * 24 * 60 * 60


def _bucket() -> str:
    return settings.docuseal_archive_bucket or ARCHIVE_BUCKET


def _archive_path(org_id: str, submission_id: str) -> str:
    return f"{org_id}/proposals/docuseal-{submission_id}.pdf"


def _signed_url(path: str, *, expires_in: int = SIGNED_URL_TTL_SECONDS) -> str | None:
    if not (settings.supabase_url and settings.supabase_service_role_key):
        return None
    base = (settings.supabase_url or "").rstrip("/")
    bucket = _bucket()
    key = settings.supabase_service_role_key or ""
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        import httpx as _httpx

        resp = _httpx.post(
            f"{base}/storage/v1/object/sign/{bucket}/{path}",
            json={"expiresIn": expires_in},
            headers=headers,
            timeout=15.0,
        )
        if resp.status_code >= 400:
            logger.warning("proposal_archive.sign status=%s", resp.status_code)
            return None
        token = (resp.json() or {}).get("signedURL")
        if not token:
            return None
        return f"{base}{token}"
    except Exception as exc:
        logger.warning("proposal_archive.sign error: %s", type(exc).__name__)
        return None


async def signed_archive_url(path: str, *, expires_in: int = SIGNED_URL_TTL_SECONDS) -> str | None:
    return _signed_url(path, expires_in=expires_in)


async def download_archived_pdf(path: str) -> bytes | None:
    if not (settings.supabase_url and settings.supabase_service_role_key):
        return None
    base = (settings.supabase_url or "").rstrip("/")
    bucket = _bucket()
    key = settings.supabase_service_role_key or ""
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.get(f"{base}/storage/v1/object/{bucket}/{path}", headers=headers)
        if resp.status_code >= 400:
            logger.warning("proposal_archive.download http_%s bucket=%s", resp.status_code, bucket)
            return None
        return resp.content
    except Exception as exc:
        logger.warning("proposal_archive.download error: %s", type(exc).__name__)
        return None


async def _upload_pdf(path: str, data: bytes) -> str | None:
    if not (settings.supabase_url and settings.supabase_service_role_key):
        logger.warning("proposal_archive.upload: storage not configured")
        return None
    base = (settings.supabase_url or "").rstrip("/")
    bucket = _bucket()
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/pdf",
        "x-upsert": "true",
    }
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT) as http:
            resp = await http.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            logger.warning("proposal_archive.upload status=%s", resp.status_code)
            return None
    except Exception as exc:
        logger.warning("proposal_archive.upload error: %s", type(exc).__name__)
        return None
    return _signed_url(path)


def _stamp_error(proposal: Any, op: str, detail: str) -> None:
    try:
        meta = getattr(proposal, "meta", None)
        if isinstance(meta, dict):
            meta["archive_error"] = docuseal.failure_note(op, detail)
    except Exception:
        pass


async def archive_signed_pdf(db, proposal, *, submission_id: str) -> dict | None:
    _ = db
    org_id = str(getattr(proposal, "org_id", "") or "")
    if not org_id:
        logger.warning("proposal_archive.skip submission=%s: proposal has no org_id", submission_id)
        _stamp_error(proposal, "archive_signed_pdf", "proposal has no org_id")
        return None
    try:
        sub_id = int(str(submission_id))
    except (TypeError, ValueError):
        logger.warning("proposal_archive.skip: bad submission_id %r", submission_id)
        _stamp_error(proposal, "archive_signed_pdf", f"bad submission_id {submission_id!r}")
        return None
    data = await docuseal.download_document(sub_id)
    if not data:
        logger.warning(
            "proposal_archive.fail org=%s submission=%s: document download failed", org_id, sub_id
        )
        _stamp_error(proposal, "download_document", f"submission {sub_id}")
        return None
    path = _archive_path(org_id, str(sub_id))
    url = await _upload_pdf(path, data)
    if not url:
        logger.warning(
            "proposal_archive.fail org=%s submission=%s: storage upload failed", org_id, sub_id
        )
        _stamp_error(proposal, "archive_upload", f"path {path}")
        return None
    archived_at = datetime.now(UTC).isoformat()
    logger.info(
        "proposal_archive.ok org=%s submission=%s path=%s bytes=%s", org_id, sub_id, path, len(data)
    )
    return {"file_path": path, "url": url, "archived_at": archived_at}
