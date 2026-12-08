from __future__ import annotations
import logging
import uuid
from typing import Any
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.models.activity import Snapshot
from src.core.models.organization import Organization, OrgMember
from src.core.models.permissions import ADMIN_MEMBER_ROLES
from src.core.permissions import audit
from src.core.scope import Scope
from src.services import snapshot_bundle
from src.services._errors import Forbidden, NotFound
from src.services.provision import provision_org

logger = logging.getLogger(__name__)


def _require_admin(role: str) -> None:
    if role not in ADMIN_MEMBER_ROLES:
        raise Forbidden("owner/admin only")


def _counts(payload: dict[str, Any]) -> dict[str, Any]:
    return snapshot_bundle.counts(payload)


def snapshot_view(snap: Snapshot) -> dict[str, Any]:
    payload = snap.payload or {}
    return {
        "id": snap.id,
        "org_id": snap.org_id,
        "name": snap.name,
        "created_at": snap.created_at,
        "schema_version": int(payload.get("schema_version") or 1),
        "counts": _counts(payload),
    }


class SnapshotWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def create(self, name: str) -> dict[str, Any]:
        _require_admin(self.scope.viewer.role)
        payload = await snapshot_bundle.capture_bundle(self.db, self.scope.organization_id)
        snap = Snapshot(org_id=self.scope.organization_id, name=name, payload=payload)
        self.db.add(snap)
        await self.db.flush()
        return snapshot_view(snap)

    async def list(self) -> list[dict[str, Any]]:
        visible_ids = [self.scope.organization_id]
        parent_id = self.scope.organization.parent_org_id
        if parent_id:
            visible_ids.append(parent_id)
        snaps = (
            (
                await self.db.execute(
                    select(Snapshot)
                    .where(or_(*[Snapshot.org_id == oid for oid in visible_ids]))
                    .order_by(Snapshot.created_at.desc())
                )
            )
            .scalars()
            .all()
        )
        return [snapshot_view(snap) for snap in snaps]

    async def delete(self, snapshot_id: uuid.UUID) -> dict[str, Any]:
        _require_admin(self.scope.viewer.role)
        snap = (
            await self.db.execute(
                select(Snapshot).where(
                    Snapshot.id == snapshot_id, Snapshot.org_id == self.scope.organization_id
                )
            )
        ).scalar_one_or_none()
        if snap is None:
            raise NotFound("snapshot not found")
        await self.db.delete(snap)
        await self.db.flush()
        await audit(
            self.db,
            org_id=self.scope.organization_id,
            actor_user_id=self.scope.user_id,
            action="snapshot_deleted",
            impersonated=self.scope.impersonating,
            target_type="snapshot",
            target_id=str(snapshot_id),
        )
        return {"deleted": True, "id": str(snapshot_id)}


class SnapshotApply:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def apply(
        self,
        snapshot_id: uuid.UUID,
        *,
        user_id: uuid.UUID,
        target_org_id: uuid.UUID,
        strategies: dict[str, str],
        default_strategy: str,
    ) -> dict[str, Any]:
        snap = (
            await self.db.execute(select(Snapshot).where(Snapshot.id == snapshot_id))
        ).scalar_one_or_none()
        if snap is None:
            raise NotFound("Snapshot not found")
        target_member = (
            await self.db.execute(
                select(OrgMember).where(
                    OrgMember.org_id == target_org_id, OrgMember.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if target_member is None:
            raise Forbidden("not a member of the target org")
        target = (
            await self.db.execute(select(Organization).where(Organization.id == target_org_id))
        ).scalar_one_or_none()
        if target is None:
            raise NotFound("Target org not found")
        allowed_source_org_ids = {target.id}
        if target.parent_org_id:
            allowed_source_org_ids.add(target.parent_org_id)
        if snap.org_id not in allowed_source_org_ids:
            raise NotFound("Snapshot not found")
        _require_admin(target_member.role)
        await provision_org(self.db, org_id=target.id)
        payload = snap.payload or {}
        normalized = snapshot_bundle.normalize_strategies(strategies, default=default_strategy)
        report = await snapshot_bundle.apply_bundle(
            self.db, target_org_id=target.id, payload=payload, strategies=normalized
        )
        logger.info(
            "snapshots.applied snap=%s target=%s by_user=%s report=%s",
            snap.id,
            target.id,
            user_id,
            report,
        )
        return {
            "applied": True,
            "snapshot_id": str(snap.id),
            "target_org_id": str(target.id),
            "schema_version": int(payload.get("schema_version") or 1),
            "report": report,
        }
