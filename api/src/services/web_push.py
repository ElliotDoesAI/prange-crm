from __future__ import annotations
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Awaitable, Callable
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings
from src.core.models.user_prefs import UserPref

logger = logging.getLogger(__name__)
if TYPE_CHECKING:
    from pywebpush import WebPushException, webpush

    _HAVE = True
else:
    try:
        from pywebpush import WebPushException, webpush

        _HAVE = True
    except Exception:
        _HAVE = False
        webpush = None

        class WebPushException(Exception):
            pass


Transport = Callable[[dict[str, Any], str], Awaitable[int]]
SUBSCRIPTIONS_KEY = "web_push_subscriptions"
MAX_SUBSCRIPTIONS = 20


def vapid_configured(s: Any = settings) -> bool:
    return bool(_HAVE and getattr(s, "vapid_private_key", "") and getattr(s, "vapid_subject", ""))


def _norm_subscription(stored: dict[str, Any] | None) -> dict[str, Any] | None:
    if not stored:
        return None
    endpoint = stored.get("endpoint")
    p256dh = stored.get("p256dh")
    auth = stored.get("auth")
    if not (endpoint and p256dh and auth):
        return None
    return {"endpoint": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}


def upsert_subscription(
    current: list[dict[str, Any]],
    new_sub: dict[str, Any],
    *,
    cap: int = MAX_SUBSCRIPTIONS,
    now: str | None = None,
) -> list[dict[str, Any]]:
    stamp = now or datetime.now(timezone.utc).isoformat()
    endpoint = new_sub.get("endpoint")
    entry = {
        "endpoint": endpoint,
        "p256dh": new_sub.get("p256dh"),
        "auth": new_sub.get("auth"),
        "created_at": new_sub.get("created_at") or stamp,
    }
    rest = [s for s in current if s.get("endpoint") != endpoint]
    return ([entry] + rest)[:cap]


def remove_subscription(current: list[dict[str, Any]], endpoint: str) -> list[dict[str, Any]]:
    return [s for s in current if s.get("endpoint") != endpoint]


async def subscriptions_for_users(
    db: AsyncSession, user_ids: list[uuid.UUID]
) -> list[tuple[uuid.UUID, dict[str, Any]]]:
    if not user_ids:
        return []
    rows = (
        (await db.execute(select(UserPref).where(UserPref.user_id.in_(list(user_ids)))))
        .scalars()
        .all()
    )
    out: list[tuple[uuid.UUID, dict[str, Any]]] = []
    for pref in rows:
        subs = (pref.prefs or {}).get(SUBSCRIPTIONS_KEY) or []
        for s in subs:
            norm = _norm_subscription(s)
            if norm is not None:
                out.append((pref.user_id, norm))
    return out


async def _prune_endpoints(db: AsyncSession, to_prune: dict[uuid.UUID, set[str]]) -> int:
    if not to_prune:
        return 0
    rows = (
        (await db.execute(select(UserPref).where(UserPref.user_id.in_(list(to_prune.keys())))))
        .scalars()
        .all()
    )
    pruned = 0
    for pref in rows:
        bad = to_prune.get(pref.user_id) or set()
        if not bad:
            continue
        current = list((pref.prefs or {}).get(SUBSCRIPTIONS_KEY) or [])
        kept = [s for s in current if s.get("endpoint") not in bad]
        removed = len(current) - len(kept)
        if removed:
            pref.prefs = {**(pref.prefs or {}), SUBSCRIPTIONS_KEY: kept}
            pruned += removed
    await db.flush()
    return pruned


async def send_web_push(
    db: AsyncSession,
    *,
    user_ids: list[uuid.UUID],
    title: str,
    body: str,
    data: dict[str, Any] | None = None,
    transport: Transport | None = None,
) -> dict[str, int]:
    result = {"sent": 0, "failed": 0, "pruned": 0}
    if not user_ids:
        return result
    if transport is None and (not vapid_configured(settings)):
        return result
    payload = json.dumps({"title": title, "body": body, "data": data or {}})
    try:
        pairs = await subscriptions_for_users(db, list(user_ids))
    except Exception as exc:
        logger.warning("web_push.subscription_lookup_failed %s", str(exc)[:200])
        return result
    if not pairs:
        return result
    to_prune: dict[uuid.UUID, set[str]] = {}
    for user_id, sub_info in pairs:
        endpoint = sub_info.get("endpoint")
        try:
            if transport is not None:
                status = await transport(sub_info, payload)
                if status in (404, 410):
                    if endpoint:
                        to_prune.setdefault(user_id, set()).add(endpoint)
                elif 200 <= int(status) < 300:
                    result["sent"] += 1
                else:
                    result["failed"] += 1
            else:
                await asyncio.to_thread(
                    webpush,
                    subscription_info=sub_info,
                    data=payload,
                    vapid_private_key=getattr(settings, "vapid_private_key", ""),
                    vapid_claims={"sub": getattr(settings, "vapid_subject", "")},
                )
                result["sent"] += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in (404, 410):
                if endpoint:
                    to_prune.setdefault(user_id, set()).add(endpoint)
            else:
                result["failed"] += 1
            logger.warning("web_push.send_failed status=%s %s", status_code, str(exc)[:160])
        except Exception as exc:
            result["failed"] += 1
            logger.warning("web_push.send_error %s", str(exc)[:160])
    if to_prune:
        try:
            result["pruned"] = await _prune_endpoints(db, to_prune)
        except Exception as exc:
            logger.warning("web_push.prune_failed %s", str(exc)[:160])
    return result
