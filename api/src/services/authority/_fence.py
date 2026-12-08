from __future__ import annotations
import uuid
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.database import clear_bypass_and_set_org
from src.services.authority._connections import REQUIRED_CONNECTIONS
from src.services.authority._policy import (
    ACCEPTED_POLICY_VERSIONS,
    ACTION_GRANT_POLICY_VERSION,
    V1_DOMAIN,
)
from src.services.authority._types import (
    ActionGrantRefused,
    AuthorityContext,
    BoundaryReceipt,
    GrantDecision,
)

_MODE_REFUSAL = {"off": "mode_off", "draft": "mode_draft", "approval": "mode_approval"}


def _raise_refused(
    code: str, grant_id: uuid.UUID | None, action_class: int, kind: str, policy_version: int
) -> None:
    raise ActionGrantRefused(code, grant_id, action_class, kind, policy_version)


async def _org_today(session: AsyncSession, org_id: uuid.UUID):
    tz_name = (
        await session.execute(
            text("SELECT settings->>'timezone' FROM crm.organizations WHERE id = :org"),
            {"org": org_id},
        )
    ).scalar() or "UTC"
    try:
        zone = ZoneInfo(str(tz_name))
    except Exception:
        zone = ZoneInfo("UTC")
    return datetime.now(zone).date()


async def _load_grant(
    session: AsyncSession,
    org_id: uuid.UUID,
    action_class: int,
    *,
    grant_id: uuid.UUID | None = None,
    domain: str = V1_DOMAIN,
):
    if grant_id is not None:
        return (
            (
                await session.execute(
                    text(
                        "\n                    SELECT id, org_id, domain, action_class, kinds, mode, scope,\n                           daily_volume_limit, expires_at, policy_version,\n                           required_connections, paused_at, revoked_at\n                    FROM crm.action_grants\n                    WHERE org_id = :org AND id = :gid\n                    "
                    ),
                    {"org": org_id, "gid": grant_id},
                )
            )
            .mappings()
            .one_or_none()
        )
    return (
        (
            await session.execute(
                text(
                    "\n                SELECT id, org_id, domain, action_class, kinds, mode, scope,\n                       daily_volume_limit, expires_at, policy_version,\n                       required_connections, paused_at, revoked_at\n                FROM crm.action_grants\n                WHERE org_id = :org AND domain = :domain AND action_class = :cls\n                "
                ),
                {"org": org_id, "domain": domain, "cls": action_class},
            )
        )
        .mappings()
        .one_or_none()
    )


def _row_refusal(row, kind: str, *, now: datetime) -> str | None:
    if row["policy_version"] not in ACCEPTED_POLICY_VERSIONS:
        return "policy_version_retired"
    kinds = set(row["kinds"] or [])
    if kind not in kinds:
        return "kind_not_granted"
    if row["revoked_at"] is not None:
        return "revoked"
    if row["paused_at"] is not None:
        return "paused"
    expires = row["expires_at"]
    if expires is not None:
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if expires <= now:
            return "expired"
    mode = row["mode"]
    if mode != "auto":
        return _MODE_REFUSAL.get(mode, "mode_off")
    scope = row["scope"] or {}
    if isinstance(scope, str):
        import json

        scope = json.loads(scope)
    if scope:
        return "unknown_scope_key"
    return None


async def _connection_ok(session: AsyncSession, row, ctx: AuthorityContext) -> bool:
    required = list(row["required_connections"] or [])
    for name in required:
        predicate = REQUIRED_CONNECTIONS.get(name)
        if predicate is None:
            return False
        if name == "telephony":
            ok = await predicate(session, ctx.org_id, ctx.location_id)
        else:
            ok = await predicate(session, ctx.org_id, None)
        if not ok:
            return False
    return True


async def _volume_over(session: AsyncSession, row, org_id: uuid.UUID) -> bool:
    limit = row["daily_volume_limit"]
    if limit is None:
        return False
    today = await _org_today(session, org_id)
    count = (
        await session.execute(
            text(
                "SELECT sends_count FROM crm.action_grant_usage WHERE org_id = :org AND grant_id = :gid AND usage_date = :day"
            ),
            {"org": org_id, "gid": row["id"], "day": today},
        )
    ).scalar()
    return int(count or 0) >= int(limit)


async def resolve_grant(
    db: AsyncSession, org_id: uuid.UUID, action_class: int, kind: str, *, domain: str = V1_DOMAIN
) -> GrantDecision:
    row = await _load_grant(db, org_id, action_class, domain=domain)
    if row is None:
        return GrantDecision(None, None, ACTION_GRANT_POLICY_VERSION, None, "no_grant")
    now = datetime.now(timezone.utc)
    code = _row_refusal(row, kind, now=now)
    if code is None and await _volume_over(db, row, org_id):
        code = "over_volume"
    limits = {"daily_volume_limit": row["daily_volume_limit"]}
    return GrantDecision(row["mode"], row["id"], row["policy_version"], limits, code)


async def revalidate_at_boundary(ctx: AuthorityContext) -> BoundaryReceipt:
    factory = ctx.sessionmaker
    async with factory() as session:
        try:
            await session.execute(text("SET LOCAL ROLE crm_app"))
            await clear_bypass_and_set_org(session, ctx.org_id)
            row = await _load_grant(session, ctx.org_id, ctx.action_class, grant_id=ctx.grant_id)
            policy = ACTION_GRANT_POLICY_VERSION
            if row is None:
                _raise_refused("no_grant", None, ctx.action_class, ctx.kind, policy)
            assert row is not None
            policy = row["policy_version"]
            now = datetime.now(timezone.utc)
            code = _row_refusal(row, ctx.kind, now=now)
            if code is not None:
                _raise_refused(code, row["id"], ctx.action_class, ctx.kind, policy)
            if not await _connection_ok(session, row, ctx):
                _raise_refused(
                    "provider_unavailable", row["id"], ctx.action_class, ctx.kind, policy
                )
            today = await _org_today(session, ctx.org_id)
            reserved = (
                await session.execute(
                    text(
                        "\n                        INSERT INTO crm.action_grant_usage\n                            (org_id, grant_id, usage_date, sends_count)\n                        SELECT CAST(:org AS uuid), CAST(:grant AS uuid), CAST(:today AS date), 1\n                        WHERE (CAST(:limit AS int) IS NULL OR CAST(:limit AS int) > 0)\n                        ON CONFLICT (org_id, grant_id, usage_date)\n                        DO UPDATE SET\n                            sends_count = action_grant_usage.sends_count + 1\n                        WHERE (CAST(:limit AS int) IS NULL\n                               OR action_grant_usage.sends_count < CAST(:limit AS int))\n                        RETURNING sends_count\n                        "
                    ),
                    {
                        "org": ctx.org_id,
                        "grant": row["id"],
                        "today": today,
                        "limit": row["daily_volume_limit"],
                    },
                )
            ).scalar()
            if reserved is None:
                _raise_refused("over_volume", row["id"], ctx.action_class, ctx.kind, policy)
            principal = ctx.principal
            destination = ctx.destination
            await session.commit()
            return BoundaryReceipt(row["id"], int(policy), principal, destination)
        except ActionGrantRefused:
            await session.rollback()
            raise
        except Exception:
            await session.rollback()
            raise
