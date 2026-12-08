from __future__ import annotations
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from src.services._errors import Conflict, Forbidden, InvalidInput, NotFound
from src.services.actor import for_user
from src.services.authority._policy import (
    ACTION_GRANT_POLICY_VERSION,
    ADMIN_MEMBER_ROLES,
    ATTESTATION_WINDOW,
    MODE_RANK,
    V1_ACTION_CLASS,
    V1_CONNECTION,
    V1_DOMAIN,
    V1_KIND,
)
from src.services.authority._predicates import client_owner, platform_admin, platform_owner


def _kinds(value: Any) -> list[str]:
    if value is None:
        return [V1_KIND]
    if isinstance(value, (set, frozenset, tuple, list)):
        return sorted((str(item) for item in value))
    return [str(value)]


def _require_v1_shape(*, action_class: int, domain: str, kinds: list[str]) -> None:
    if action_class != V1_ACTION_CLASS:
        raise InvalidInput("v1 adapter accepts action_class=2 only")
    if domain != V1_DOMAIN:
        raise InvalidInput("v1 adapter accepts domain=customer-engagement only")
    if set(kinds) != {V1_KIND}:
        raise InvalidInput("v1 adapter accepts kinds={sms} only")


def _refuse_amount_fields(**fields: Any) -> None:
    for name, value in fields.items():
        if value is not None:
            raise InvalidInput(f"{name} is not stored on this adapter")


async def _require_admin(
    db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID, actor_role: str
) -> None:
    if actor_role not in ADMIN_MEMBER_ROLES:
        raise Forbidden("permission denied: admin member role required")
    role = (
        await db.execute(
            text("SELECT role FROM crm.org_members WHERE org_id = :org AND user_id = :actor"),
            {"org": org_id, "actor": actor_id},
        )
    ).scalar()
    if role not in ADMIN_MEMBER_ROLES:
        raise Forbidden("permission denied: admin member role required")


async def _load_mutable(db: AsyncSession, org_id: uuid.UUID, grant_id: uuid.UUID):
    row = (
        (
            await db.execute(
                text(
                    "\n                SELECT id, org_id, domain, action_class, kinds, mode, scope,\n                       daily_volume_limit, expires_at, policy_version,\n                       required_connections, paused_at, revoked_at, activated_at\n                FROM crm.action_grants\n                WHERE org_id = :org AND id = :gid\n                "
                ),
                {"org": org_id, "gid": grant_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise NotFound("grant not found")
    return row


async def _write_event(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    event_type: str,
    actor_id: uuid.UUID,
    from_mode: str | None = None,
    to_mode: str | None = None,
    authority_role: str | None = None,
    payload: dict | None = None,
) -> None:
    import json

    await db.execute(
        text(
            "\n            INSERT INTO crm.action_grant_events (\n                org_id, grant_id, event_type, from_mode, to_mode,\n                authority_role, actor, audit_actor_id, acting_org_id, payload\n            ) VALUES (\n                :org, :gid, :etype, :frm, :to,\n                :arole, :actor, :audit, :org, CAST(:payload AS jsonb)\n            )\n            "
        ),
        {
            "org": org_id,
            "gid": grant_id,
            "etype": event_type,
            "frm": from_mode,
            "to": to_mode,
            "arole": authority_role,
            "actor": for_user(actor_id),
            "audit": actor_id,
            "payload": json.dumps(payload or {}),
        },
    )


async def prepare_grant(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
    mode: str = "draft",
    action_class: int = V1_ACTION_CLASS,
    domain: str = V1_DOMAIN,
    kinds: Any = None,
    daily_volume_limit: int | None = None,
    expires_at: datetime | None = None,
    rate_per_minute: int | None = None,
    per_action_amount_cents: int | None = None,
    aggregate_amount_cents: int | None = None,
) -> uuid.UUID:
    await _require_admin(db, org_id, actor_id, actor_role)
    if mode not in {"off", "draft"}:
        raise InvalidInput("prepare_grant creates only off or draft")
    kind_list = _kinds(kinds)
    _require_v1_shape(action_class=action_class, domain=domain, kinds=kind_list)
    _refuse_amount_fields(
        rate_per_minute=rate_per_minute,
        per_action_amount_cents=per_action_amount_cents,
        aggregate_amount_cents=aggregate_amount_cents,
    )
    try:
        grant_id = (
            await db.execute(
                text(
                    "\n                    INSERT INTO crm.action_grants (\n                        org_id, domain, action_class, kinds, mode, scope,\n                        daily_volume_limit, expires_at, policy_version,\n                        required_connections\n                    ) VALUES (\n                        :org, :domain, :cls, :kinds, :mode, '{}'::jsonb,\n                        :limit, :exp, :pv, :conn\n                    )\n                    RETURNING id\n                    "
                ),
                {
                    "org": org_id,
                    "domain": domain,
                    "cls": action_class,
                    "kinds": kind_list,
                    "mode": mode,
                    "limit": daily_volume_limit,
                    "exp": expires_at,
                    "pv": ACTION_GRANT_POLICY_VERSION,
                    "conn": [V1_CONNECTION],
                },
            )
        ).scalar()
    except IntegrityError as exc:
        raise Conflict("grant already exists for this org, domain, and class") from exc
    if grant_id is None:
        raise Conflict("grant already exists for this org, domain, and class")
    await _write_event(
        db, org_id=org_id, grant_id=grant_id, event_type="created", actor_id=actor_id, to_mode=mode
    )
    await db.flush()
    return grant_id


async def set_mode(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
    mode: str,
) -> None:
    await _require_admin(db, org_id, actor_id, actor_role)
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    if mode == "auto":
        raise InvalidInput("raising to auto requires activate")
    if mode not in MODE_RANK:
        raise InvalidInput("unknown mode")
    await db.execute(
        text(
            "UPDATE crm.action_grants SET mode = :mode, updated_at = now() WHERE org_id = :org AND id = :gid"
        ),
        {"mode": mode, "org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="mode_changed",
        actor_id=actor_id,
        from_mode=row["mode"],
        to_mode=mode,
    )
    await db.flush()


async def set_limits(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
    daily_volume_limit: int | None = ...,
    expires_at: datetime | None = ...,
    kinds: Any = ...,
    rate_per_minute: int | None = None,
    per_action_amount_cents: int | None = None,
    aggregate_amount_cents: int | None = None,
) -> None:
    await _require_admin(db, org_id, actor_id, actor_role)
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    _refuse_amount_fields(
        rate_per_minute=rate_per_minute,
        per_action_amount_cents=per_action_amount_cents,
        aggregate_amount_cents=aggregate_amount_cents,
    )
    new_limit = row["daily_volume_limit"]
    new_exp = row["expires_at"]
    if daily_volume_limit is not ...:
        current = row["daily_volume_limit"]
        if daily_volume_limit is None:
            if current is not None:
                raise InvalidInput("set_limits cannot clear a volume limit")
        elif current is not None and int(daily_volume_limit) > int(current):
            raise InvalidInput("set_limits cannot increase a volume limit")
        new_limit = daily_volume_limit
    if expires_at is not ...:
        current_exp = row["expires_at"]
        if expires_at is None:
            if current_exp is not None:
                raise InvalidInput("set_limits cannot clear expiry")
        elif current_exp is not None:
            incoming = expires_at
            existing = current_exp
            if incoming.tzinfo is None:
                incoming = incoming.replace(tzinfo=timezone.utc)
            if existing.tzinfo is None:
                existing = existing.replace(tzinfo=timezone.utc)
            if incoming > existing:
                raise InvalidInput("set_limits cannot extend expiry")
        new_exp = expires_at
    if kinds is not ...:
        incoming_kinds = set(_kinds(kinds))
        current_kinds = set(row["kinds"] or [])
        if incoming_kinds != current_kinds:
            if not incoming_kinds.issubset(current_kinds):
                raise InvalidInput("set_limits cannot add a kind")
            raise InvalidInput("changing kinds is a raise; use activate")
    await db.execute(
        text(
            "\n            UPDATE crm.action_grants\n            SET daily_volume_limit = :limit, expires_at = :exp, updated_at = now()\n            WHERE org_id = :org AND id = :gid\n            "
        ),
        {"limit": new_limit, "exp": new_exp, "org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="limits_changed",
        actor_id=actor_id,
        payload={"daily_volume_limit": new_limit},
    )
    await db.flush()


async def pause(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await _require_admin(db, org_id, actor_id, actor_role)
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    await db.execute(
        text(
            "UPDATE crm.action_grants SET paused_at = now(), updated_at = now() WHERE org_id = :org AND id = :gid"
        ),
        {"org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="paused",
        actor_id=actor_id,
        from_mode=row["mode"],
        to_mode=row["mode"],
    )
    await db.flush()


async def resume(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await _require_admin(db, org_id, actor_id, actor_role)
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    if row["revoked_at"] is not None:
        raise InvalidInput("resume after revoke refuses; grant is terminal")
    expires = row["expires_at"]
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= datetime.now(timezone.utc):
            raise InvalidInput("resume refuses an expired grant")
    await db.execute(
        text(
            "UPDATE crm.action_grants SET paused_at = NULL, updated_at = now() WHERE org_id = :org AND id = :gid"
        ),
        {"org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="resumed",
        actor_id=actor_id,
        from_mode=row["mode"],
        to_mode=row["mode"],
    )
    await db.flush()


async def revoke(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    actor_role: str,
) -> None:
    await _require_admin(db, org_id, actor_id, actor_role)
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    await db.execute(
        text(
            "\n            UPDATE crm.action_grants\n            SET revoked_at = now(), mode = 'off', paused_at = NULL, updated_at = now()\n            WHERE org_id = :org AND id = :gid\n            "
        ),
        {"org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="revoked",
        actor_id=actor_id,
        from_mode=row["mode"],
        to_mode="off",
    )
    await db.flush()


async def record_authorization(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    authority_role: str,
    target_mode: str,
    sessionmaker: Any,
) -> None:
    row = await _load_mutable(db, org_id, grant_id)
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    if authority_role == "client_owner":
        if not await client_owner(db, org_id, actor_id):
            raise Forbidden("actor is not client_owner")
    elif authority_role == "platform_admin":
        if not await platform_admin(sessionmaker, actor_id):
            raise Forbidden("actor is not platform_admin")
    elif authority_role == "platform_owner":
        if not await platform_owner(db, org_id, actor_id):
            raise Forbidden("actor is not platform_owner")
    else:
        raise InvalidInput("unknown authority_role")
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="authorization",
        actor_id=actor_id,
        authority_role=authority_role,
        to_mode=target_mode,
        payload={"target_mode": target_mode},
    )
    await db.flush()


async def _live_authorizations(
    db: AsyncSession, org_id: uuid.UUID, grant_id: uuid.UUID, target_mode: str
) -> list[Any]:
    cutoff = datetime.now(timezone.utc) - ATTESTATION_WINDOW
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT authority_role, audit_actor_id, created_at, payload\n                FROM crm.action_grant_events\n                WHERE grant_id = :gid\n                  AND org_id = :org\n                  AND event_type = 'authorization'\n                  AND created_at > :cutoff\n                "
                ),
                {"gid": grant_id, "org": org_id, "cutoff": cutoff},
            )
        )
        .mappings()
        .all()
    )
    live = []
    for item in rows:
        payload = item["payload"] or {}
        if isinstance(payload, str):
            import json

            payload = json.loads(payload)
        if payload.get("target_mode", target_mode) != target_mode:
            continue
        live.append(item)
    return live


def _quorum_met(rows: list[Any]) -> bool:
    for i, left in enumerate(rows):
        for right in rows[i + 1 :]:
            if (
                left["authority_role"] != right["authority_role"]
                and left["audit_actor_id"] != right["audit_actor_id"]
            ):
                return True
    return False


async def activate(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    grant_id: uuid.UUID,
    actor_id: uuid.UUID,
    sessionmaker: Any,
) -> None:
    row = await _load_mutable(db, org_id, grant_id)
    if int(row["action_class"]) == 6:
        raise InvalidInput("class 6 never reaches auto")
    _require_v1_shape(
        action_class=int(row["action_class"]), domain=row["domain"], kinds=list(row["kinds"] or [])
    )
    org_type = (
        await db.execute(
            text("SELECT org_type FROM crm.organizations WHERE id = :org"), {"org": org_id}
        )
    ).scalar()
    if org_type == "platform":
        if not await platform_owner(db, org_id, actor_id):
            raise Forbidden("platform shortcut requires role=owner of the platform org")
        await _write_event(
            db,
            org_id=org_id,
            grant_id=grant_id,
            event_type="authorization",
            actor_id=actor_id,
            authority_role="platform_owner",
            to_mode="auto",
            payload={"target_mode": "auto"},
        )
    else:
        live = await _live_authorizations(db, org_id, grant_id, "auto")
        if not _quorum_met(live):
            raise Forbidden("client-org activate requires two distinct attestations")
    await db.execute(
        text(
            "\n            UPDATE crm.action_grants\n            SET mode = 'auto', activated_at = now(), paused_at = NULL,\n                policy_version = :pv, updated_at = now()\n            WHERE org_id = :org AND id = :gid\n            "
        ),
        {"pv": ACTION_GRANT_POLICY_VERSION, "org": org_id, "gid": grant_id},
    )
    await _write_event(
        db,
        org_id=org_id,
        grant_id=grant_id,
        event_type="activated",
        actor_id=actor_id,
        from_mode=row["mode"],
        to_mode="auto",
    )
    await db.flush()


async def list_grants(db: AsyncSession, org_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = (
        (
            await db.execute(
                text(
                    "\n                SELECT id, org_id, domain, action_class, kinds, mode,\n                       daily_volume_limit, expires_at, policy_version,\n                       required_connections, paused_at, revoked_at, activated_at\n                FROM crm.action_grants\n                WHERE org_id = :org\n                ORDER BY created_at\n                "
                ),
                {"org": org_id},
            )
        )
        .mappings()
        .all()
    )
    return [dict(row) for row in rows]


async def get_grant(db: AsyncSession, org_id: uuid.UUID, grant_id: uuid.UUID) -> dict[str, Any]:
    row = await _load_mutable(db, org_id, grant_id)
    return dict(row)
