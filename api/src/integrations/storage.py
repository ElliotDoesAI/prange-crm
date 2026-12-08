from __future__ import annotations
import logging
import mimetypes
import uuid
import httpx
from src.core.config import settings
from src.integrations import audio_transcode

logger = logging.getLogger(__name__)
MMS_BUCKET = settings.media_bucket
CHAT_BUCKET = settings.chat_bucket
MAX_MMS_BYTES = 3500000
ALLOWED_MMS_MIME = {"image/jpeg", "image/png", "image/gif", "image/webp", "video/mp4", "video/3gpp"}


def is_configured() -> bool:
    return bool(
        settings.supabase_url
        and settings.supabase_service_role_key
        and settings.media_bucket
        and settings.chat_bucket
    )


def public_url(path: str, *, bucket: str = MMS_BUCKET) -> str:
    base = (settings.supabase_url or "").rstrip("/")
    return f"{base}/storage/v1/object/public/{bucket}/{path.lstrip('/')}"


def _ext_for(content_type: str, filename: str | None) -> str:
    ext = mimetypes.guess_extension(content_type or "") or ""
    if not ext and filename and ("." in filename):
        ext = "." + filename.rsplit(".", 1)[-1].lower()
    return ext or ".bin"


MAX_CHAT_BYTES = 10485760
PRIVATE_CHAT_BUCKET = settings.chat_bucket


async def upload_chat_file(
    *, org_id: str, data: bytes, content_type: str, filename: str | None = None
) -> dict:
    if not is_configured():
        return {"ok": False, "error": "storage not configured"}
    size = len(data)
    if size == 0:
        return {"ok": False, "error": "empty file"}
    if size > MAX_CHAT_BYTES:
        return {
            "ok": False,
            "error": f"file too large ({size} bytes; max {MAX_CHAT_BYTES} = 10 MB)",
        }
    ct = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    ext = _ext_for(ct, filename)
    path = f"{org_id}/team/{uuid.uuid4().hex}{ext}"
    base = (settings.supabase_url or "").rstrip("/")
    url = f"{base}/storage/v1/object/{CHAT_BUCKET}/{path}"
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": ct,
        "Cache-Control": "max-age=31536000",
        "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            logger.warning("storage.http status=%s", resp.status_code)
            return {"ok": False, "error": f"storage upload failed ({resp.status_code})"}
    except Exception as exc:
        logger.warning("storage.upload_chat.error %s", type(exc).__name__)
        return {"ok": False, "error": "storage upload error"}
    return {
        "ok": True,
        "bucket": CHAT_BUCKET,
        "path": path,
        "size": size,
        "content_type": ct,
        "filename": filename or path.rsplit("/", 1)[-1],
    }


async def fetch_chat_file(*, bucket: str = PRIVATE_CHAT_BUCKET, path: str) -> dict:
    if not is_configured():
        return {"ok": False, "error": "storage not configured"}
    base = (settings.supabase_url or "").rstrip("/")
    url = f"{base}/storage/v1/object/{bucket}/{path.lstrip('/')}"
    key = settings.supabase_service_role_key or ""
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.get(url, headers=headers)
        if resp.status_code >= 400:
            logger.warning("storage.http status=%s", resp.status_code)
            return {"ok": False, "error": f"storage fetch failed ({resp.status_code})"}
        ct = (
            (resp.headers.get("content-type") or "application/octet-stream")
            .split(";")[0]
            .strip()
            .lower()
        )
        return {"ok": True, "data": resp.content, "content_type": ct}
    except Exception as exc:
        logger.warning("storage.fetch_chat.error %s", type(exc).__name__)
        return {"ok": False, "error": "storage fetch error"}


async def upload_mms_media(
    *,
    org_id: str,
    data: bytes,
    content_type: str,
    filename: str | None = None,
    bucket: str = MMS_BUCKET,
) -> dict:
    if not is_configured():
        return {"ok": False, "error": "storage not configured"}
    size = len(data)
    if size == 0:
        return {"ok": False, "error": "empty file"}
    if size > MAX_MMS_BYTES:
        return {
            "ok": False,
            "error": f"file too large for MMS ({size} bytes; max {MAX_MMS_BYTES} = Telnyx 3.5 MB ceiling)",
        }
    ct = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    ext = _ext_for(ct, filename)
    path = f"{org_id}/{uuid.uuid4().hex}{ext}"
    base = (settings.supabase_url or "").rstrip("/")
    url = f"{base}/storage/v1/object/{bucket}/{path}"
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": ct,
        "Cache-Control": "max-age=31536000",
        "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            logger.warning("storage.http status=%s", resp.status_code)
            return {"ok": False, "error": f"storage upload failed ({resp.status_code})"}
    except Exception as exc:
        logger.warning("storage.upload_mms.error %s", type(exc).__name__)
        return {"ok": False, "error": "storage upload error"}
    pub = public_url(path, bucket=bucket)
    logger.info("storage.upload_mms.ok org=%s path=%s size=%s ct=%s", org_id, path, size, ct)
    return {"ok": True, "url": pub, "path": path, "size": size, "content_type": ct}


MAX_VOICEMAIL_BYTES = 8388608
ALLOWED_VOICEMAIL_MIME = {
    "audio/mpeg",
    "audio/mp3",
    "audio/wav",
    "audio/x-wav",
    "audio/ogg",
    "audio/webm",
    "audio/mp4",
    "audio/m4a",
    "audio/x-m4a",
}


async def upload_voicemail_audio(
    *,
    org_id: str,
    data: bytes,
    content_type: str,
    filename: str | None = None,
    path_prefix: str = "",
) -> dict:
    if not is_configured():
        return {"ok": False, "error": "storage not configured"}
    size = len(data)
    if size == 0:
        return {"ok": False, "error": "empty file"}
    if size > MAX_VOICEMAIL_BYTES:
        return {
            "ok": False,
            "error": f"file too large ({size} bytes; max {MAX_VOICEMAIL_BYTES} = 8 MB)",
        }
    ct = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    if ct not in ALLOWED_VOICEMAIL_MIME:
        return {"ok": False, "error": f"unsupported audio type: {ct}"}
    if not audio_transcode.ffmpeg_available():
        logger.warning("storage.upload_voicemail.transcode_unavailable ct=%s", ct)
        return {"ok": False, "error": "audio conversion unavailable"}
    try:
        data = audio_transcode.transcode_to_8k_mono_mp3(data)
    except audio_transcode.TranscodeUnavailable:
        logger.warning("storage.upload_voicemail.transcode_unavailable ct=%s", ct)
        return {"ok": False, "error": "audio conversion unavailable"}
    except audio_transcode.TranscodeError as exc:
        logger.warning("storage.upload_voicemail.transcode_failed ct=%s %s", ct, type(exc).__name__)
        return {"ok": False, "error": "audio conversion failed"}
    ct = audio_transcode.TARGET_CONTENT_TYPE
    ext = audio_transcode.TARGET_EXT
    stem = f"{path_prefix}-{uuid.uuid4().hex}" if path_prefix else uuid.uuid4().hex
    path = f"{org_id}/voicemail/{stem}{ext}"
    base = (settings.supabase_url or "").rstrip("/")
    url = f"{base}/storage/v1/object/{MMS_BUCKET}/{path}"
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": ct,
        "Cache-Control": "max-age=31536000",
        "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            logger.warning("storage.http status=%s", resp.status_code)
            return {"ok": False, "error": f"storage upload failed ({resp.status_code})"}
    except Exception as exc:
        logger.warning("storage.upload_voicemail.error %s", type(exc).__name__)
        return {"ok": False, "error": "storage upload error"}
    return {"ok": True, "url": public_url(path), "path": path, "size": size, "content_type": ct}


MAX_BRANDING_BYTES = 4194304
ALLOWED_BRANDING_MIME = {
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/svg+xml",
    "image/x-icon",
    "image/vnd.microsoft.icon",
}
BRANDING_SLOTS = {"light", "dark", "mark"}


async def upload_branding_image(
    *, org_id: str, slot: str, data: bytes, content_type: str, filename: str | None = None
) -> dict:
    if not is_configured():
        return {"ok": False, "error": "storage not configured"}
    if slot not in BRANDING_SLOTS:
        return {"ok": False, "error": f"unknown branding slot: {slot}"}
    size = len(data or b"")
    if size == 0:
        return {"ok": False, "error": "empty file"}
    if size > MAX_BRANDING_BYTES:
        return {
            "ok": False,
            "error": f"file too large ({size} bytes; max {MAX_BRANDING_BYTES} = 4 MB)",
        }
    ct = (content_type or "application/octet-stream").split(";")[0].strip().lower()
    if ct not in ALLOWED_BRANDING_MIME:
        return {"ok": False, "error": f"unsupported image type: {ct}"}
    ext = _ext_for(ct, filename)
    path = f"{org_id}/branding/{slot}-{uuid.uuid4().hex}{ext}"
    base = (settings.supabase_url or "").rstrip("/")
    url = f"{base}/storage/v1/object/{MMS_BUCKET}/{path}"
    key = settings.supabase_service_role_key or ""
    headers = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Content-Type": ct,
        "Cache-Control": "max-age=31536000",
        "x-upsert": "false",
    }
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as http:
            resp = await http.post(url, content=data, headers=headers)
        if resp.status_code >= 400:
            logger.warning("storage.http status=%s", resp.status_code)
            return {"ok": False, "error": f"storage upload failed ({resp.status_code})"}
    except Exception as exc:
        logger.warning("storage.upload_branding.error %s", type(exc).__name__)
        return {"ok": False, "error": "storage upload error"}
    logger.info(
        "storage.upload_branding.ok org=%s slot=%s path=%s size=%s", org_id, slot, path, size
    )
    return {"ok": True, "url": public_url(path), "path": path, "size": size, "content_type": ct}
