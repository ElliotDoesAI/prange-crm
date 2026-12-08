from __future__ import annotations
import asyncio
import json
import logging
import os
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from src.core.config import settings
from src.worker import celery_app

logger = logging.getLogger(__name__)
TEAM_CHAT_PRIVATE_BUCKET = settings.chat_bucket
LEGACY_PUBLIC_BUCKET = settings.media_bucket
_REPO_API_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_GATE_PATH = os.path.join(_REPO_API_ROOT, "scripts", "out", "retention_sweep_gate.json")
_gate_path = DEFAULT_GATE_PATH


def set_gate_path(path: str) -> None:
    global _gate_path
    _gate_path = path


def read_gate() -> dict[str, Any]:
    try:
        with open(_gate_path) as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_gate_evidence(
    *,
    lt5_complete: bool | None = None,
    lt5_note: str | None = None,
    disjointness_proven: bool | None = None,
    disjointness_note: str | None = None,
) -> dict[str, Any]:
    existing = read_gate()
    proposed = dict(existing)
    if lt5_complete is not None:
        proposed["lt5_complete"] = bool(lt5_complete)
    if lt5_note is not None:
        proposed["lt5_note"] = lt5_note
    if disjointness_proven is not None:
        proposed["disjointness_proven"] = bool(disjointness_proven)
    if disjointness_note is not None:
        proposed["disjointness_note"] = disjointness_note
    complete = bool(proposed.get("lt5_complete")) and bool(proposed.get("disjointness_proven"))
    if not complete:
        return existing
    if not proposed.get("armed_at"):
        proposed["armed_at"] = datetime.now(UTC).isoformat()
    os.makedirs(os.path.dirname(_gate_path), exist_ok=True)
    with open(_gate_path, "w") as fh:
        json.dump(proposed, fh, indent=2, sort_keys=True)
    return proposed


def _sweeps_armed() -> tuple[bool, str]:
    from src.core.config import settings

    if not settings.team_attachment_sweeps_enabled:
        return (False, "settings.team_attachment_sweeps_enabled is False")
    gate = read_gate()
    if not gate.get("lt5_complete"):
        return (False, "gate evidence lacks lt5_complete")
    if not gate.get("disjointness_proven"):
        return (False, "gate evidence lacks disjointness_proven")
    if not gate.get("armed_at"):
        return (False, "gate evidence lacks armed_at")
    return (True, "armed")


def _parse_iso(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except Exception:
        return None


class SupabaseStorageBoundary:
    MAX_LIST_PAGES = 10000

    def __init__(self, transport: Any | None = None) -> None:
        self._transport = transport

    def _headers(self) -> dict[str, str] | None:
        from src.core.config import settings

        key = settings.supabase_service_role_key or ""
        if not settings.supabase_url or not key:
            return None
        return {"apikey": key, "Authorization": f"Bearer {key}"}

    async def delete_object(self, bucket: str, path: str) -> dict:
        from src.core.config import settings

        headers = self._headers()
        if headers is None:
            return {"ok": False, "error": "storage not configured"}
        base = settings.supabase_url.rstrip("/")
        url = f"{base}/storage/v1/object/{bucket}/{path}"
        try:
            import httpx

            async with httpx.AsyncClient(
                timeout=httpx.Timeout(30.0), transport=self._transport
            ) as http:
                resp = await http.delete(url, headers=headers)
            if resp.status_code < 400 or resp.status_code == 404:
                return {"ok": True, "status": resp.status_code}
            logger.warning(
                "retention.delete.http_%s bucket=%s path=%s", resp.status_code, bucket, path
            )
            return {"ok": False, "error": f"delete failed ({resp.status_code})"}
        except Exception as exc:
            logger.warning(
                "retention.delete.error bucket=%s path=%s %s", bucket, path, str(exc)[:200]
            )
            return {"ok": False, "error": "storage delete error"}

    async def list_under_prefix(self, bucket: str, prefix: str) -> dict:
        from src.core.config import settings

        headers = self._headers()
        if headers is None:
            return {"ok": False, "error": "storage not configured"}
        base = settings.supabase_url.rstrip("/")
        url = f"{base}/storage/v1/object/list/{bucket}"
        objects: list[dict[str, Any]] = []
        limit = 1000
        exhausted = False
        try:
            import httpx

            async with httpx.AsyncClient(
                timeout=httpx.Timeout(60.0), transport=self._transport
            ) as http:
                for offset in range(0, limit * self.MAX_LIST_PAGES, limit):
                    resp = await http.post(
                        url,
                        headers=headers,
                        json={"prefix": prefix, "limit": limit, "offset": offset},
                    )
                    if resp.status_code >= 400:
                        return {"ok": False, "error": f"list failed ({resp.status_code})"}
                    page = resp.json() or []
                    objects.extend(page)
                    if len(page) < limit:
                        exhausted = True
                        break
            normalized = []
            for obj in objects:
                name = obj.get("name") or ""
                path_full = name if name.startswith(prefix) else prefix + name
                meta = obj.get("metadata") or {}
                normalized.append(
                    {
                        "path": path_full,
                        "created_at": obj.get("created_at") or obj.get("updated_at"),
                        "size": meta.get("size"),
                    }
                )
            return {"ok": True, "objects": normalized, "exhausted": exhausted}
        except Exception as exc:
            logger.warning(
                "retention.list.error bucket=%s prefix=%s %s", bucket, prefix, str(exc)[:200]
            )
            return {"ok": False, "error": "storage list error"}

    async def list_org_folders(self, bucket: str) -> dict:
        from src.core.config import settings

        headers = self._headers()
        if headers is None:
            return {"ok": False, "error": "storage not configured"}
        base = settings.supabase_url.rstrip("/")
        url = f"{base}/storage/v1/object/list/{bucket}"
        folders: set[str] = set()
        limit = 1000
        try:
            import httpx

            async with httpx.AsyncClient(
                timeout=httpx.Timeout(60.0), transport=self._transport
            ) as http:
                for offset in range(0, limit * self.MAX_LIST_PAGES, limit):
                    resp = await http.post(
                        url,
                        headers=headers,
                        json={"prefix": "", "limit": limit, "offset": offset, "delimiter": "/"},
                    )
                    if resp.status_code >= 400:
                        return {"ok": False, "error": f"list failed ({resp.status_code})"}
                    page = resp.json() or []
                    for entry in page:
                        name = entry.get("name") or ""
                        if entry.get("id") in (None, "") and name:
                            folders.add(name.rstrip("/").split("/")[0])
                    if len(page) < limit:
                        break
            return {"ok": True, "folders": sorted(folders)}
        except Exception as exc:
            logger.warning("retention.folders.error bucket=%s %s", bucket, str(exc)[:200])
            return {"ok": False, "error": "storage list error"}


_EXPIRY_SELECT = "\nWITH windows AS (\n    SELECT ta.id, ta.bucket, ta.object_path, ta.created_at,\n           CASE\n               WHEN ta.message_id IS NULL THEN :orphan_days\n               ELSE COALESCE(\n                   CASE\n                       WHEN o.settings->>'team_attachment_retention_days' ~ '^[0-9]+$'\n                       THEN (o.settings->>'team_attachment_retention_days')::int\n                   END,\n                   :attached_days\n               )\n           END AS win\n    FROM crm.team_attachments ta\n    LEFT JOIN crm.organizations o ON o.id = ta.org_id\n    WHERE ta.purged_at IS NULL\n)\nSELECT id, bucket, object_path FROM windows\nWHERE win > 0 AND created_at + make_interval(days => win) < :now\nORDER BY created_at\nLIMIT :cap\n"


async def expire_once(
    storage: Any | None = None, *, now: datetime | None = None, limits: dict[str, int] | None = None
) -> dict[str, Any]:
    from sqlalchemy import text
    from src.core.config import settings
    from src.core.database import get_db_context

    boundary = storage if storage is not None else SupabaseStorageBoundary()
    now = now or datetime.now(UTC)
    expiry_cap = int((limits or {}).get("expiry", settings.team_attachment_expiry_cap))
    sweep_cap = int((limits or {}).get("sweep", settings.team_attachment_sweep_cap))
    summary: dict[str, Any] = {
        "expired": 0,
        "expired_failed": 0,
        "expiry_capped": False,
        "dead_org_deleted": 0,
        "dead_org_failed": 0,
        "dead_org_skipped_incomplete": 0,
        "legacy_deleted": 0,
        "legacy_failed": 0,
        "legacy_skipped_incomplete": 0,
        "legacy_next_eligible_at": None,
        "sweeps_armed": False,
        "gate_reason": "",
    }
    try:
        async with get_db_context(system="team_attachments.expire") as db:
            rows = (
                (
                    await db.execute(
                        text(_EXPIRY_SELECT),
                        {
                            "orphan_days": settings.team_attachment_orphan_retention_days,
                            "attached_days": settings.team_attachment_retention_days,
                            "now": now,
                            "cap": expiry_cap,
                        },
                    )
                )
                .mappings()
                .all()
            )
            summary["expiry_capped"] = len(rows) >= expiry_cap
            for row in rows:
                result = await boundary.delete_object(row["bucket"], row["object_path"])
                if result.get("ok"):
                    await db.execute(
                        text("UPDATE crm.team_attachments SET purged_at = :now WHERE id = :id"),
                        {"now": now, "id": row["id"]},
                    )
                    summary["expired"] += 1
                else:
                    summary["expired_failed"] += 1
            armed, reason = _sweeps_armed()
            summary["sweeps_armed"] = armed
            summary["gate_reason"] = reason
            if not armed:
                return summary
            live_ids: set[str] = {
                str(r[0])
                for r in (await db.execute(text("SELECT id FROM crm.organizations"))).all()
            }
            try:
                budget = sweep_cap
                for bucket in (TEAM_CHAT_PRIVATE_BUCKET, LEGACY_PUBLIC_BUCKET):
                    folders_res = await boundary.list_org_folders(bucket)
                    if not folders_res.get("ok"):
                        continue
                    dead_folders = [
                        f
                        for f in folders_res.get("folders", [])
                        if _is_uuid(f) and f not in live_ids
                    ]
                    for folder in dead_folders:
                        if budget <= 0:
                            break
                        prefix = f"{folder}/team/"
                        listing = await boundary.list_under_prefix(bucket, prefix)
                        if not listing.get("ok") or not listing.get("exhausted"):
                            summary["dead_org_skipped_incomplete"] += 1
                            continue
                        for obj in listing.get("objects", []):
                            if budget <= 0:
                                break
                            result = await boundary.delete_object(bucket, obj["path"])
                            if result.get("ok"):
                                summary["dead_org_deleted"] += 1
                                budget -= 1
                            else:
                                summary["dead_org_failed"] += 1
            except Exception as exc:
                logger.warning("team_attachments dead-org sweep soft failure: %s", str(exc)[:300])
                summary["dead_org_error"] = str(exc)[:300]
            armed_at = _parse_iso(read_gate().get("armed_at"))
            if armed_at is None:
                return summary
            deadline = armed_at + timedelta(days=settings.team_attachment_legacy_grace_days)
            if now < deadline:
                summary["legacy_next_eligible_at"] = deadline.isoformat()
                return summary
            budget = sweep_cap
            try:
                public_folders = await boundary.list_org_folders(LEGACY_PUBLIC_BUCKET)
                if public_folders.get("ok"):
                    live_public = [
                        f
                        for f in public_folders.get("folders", [])
                        if _is_uuid(f) and f in live_ids
                    ]
                    for folder in live_public:
                        if budget <= 0:
                            break
                        prefix = f"{folder}/team/"
                        listing = await boundary.list_under_prefix(LEGACY_PUBLIC_BUCKET, prefix)
                        if not listing.get("ok") or not listing.get("exhausted"):
                            summary["legacy_skipped_incomplete"] += 1
                            continue
                        for obj in listing.get("objects", []):
                            if budget <= 0:
                                break
                            result = await boundary.delete_object(LEGACY_PUBLIC_BUCKET, obj["path"])
                            if result.get("ok"):
                                summary["legacy_deleted"] += 1
                                budget -= 1
                            else:
                                summary["legacy_failed"] += 1
            except Exception as exc:
                logger.warning("team_attachments legacy sweep soft failure: %s", str(exc)[:300])
                summary["legacy_error"] = str(exc)[:300]
            return summary
    except Exception as exc:
        logger.warning("team_attachments.expire soft failure: %s", str(exc)[:300])
        summary["error"] = str(exc)[:300]
        return summary


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False


async def _expire() -> dict[str, Any]:
    started = datetime.now(UTC)
    summary = await expire_once()
    summary["ran_at"] = started.isoformat()
    summary["duration_ms"] = int((datetime.now(UTC) - started).total_seconds() * 1000)
    total = (
        summary["expired"]
        + summary["expired_failed"]
        + summary["dead_org_deleted"]
        + summary["legacy_deleted"]
    )
    if total or summary.get("error"):
        logger.info(
            "team_attachments.expire expired=%d failed=%d dead_org=%d legacy=%d armed=%s err=%s",
            summary["expired"],
            summary["expired_failed"],
            summary["dead_org_deleted"],
            summary["legacy_deleted"],
            summary["sweeps_armed"],
            summary.get("error", ""),
        )
    return summary


@celery_app.task(name="team_attachments.expire")
def expire_task() -> dict[str, Any]:
    return asyncio.run(_expire())
