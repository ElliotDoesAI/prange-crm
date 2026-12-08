from __future__ import annotations
import uuid
from datetime import UTC, datetime
from typing import Any
from sqlalchemy import select
from src.core.models.organization import Organization
from src.core.scope import Scope
from src.core.scoping import ORG_TYPE_PLATFORM, is_reseller, org_in_scope, org_type_of
from src.services import feature_flags as ff
from src.services._errors import Forbidden, InvalidInput, NotFound


def writable_flag_keys(org: Any) -> tuple[str, ...]:
    if not is_reseller(org):
        return ()
    if org_type_of(org) == ORG_TYPE_PLATFORM:
        return ff.known_flags()
    platform_managed = ff.SURFACE_FLAGS - ff.TENANT_SELF_SERVE_SURFACES
    return tuple(sorted(set(ff.known_flags()) - platform_managed))


def read_flags(org: Any) -> dict[str, Any]:
    blob = getattr(org, "settings", None) or {}
    return {
        "flags": ff.resolve_flags(blob),
        "overrides": blob.get(ff.SETTINGS_KEY) or {},
        "defaults": ff.FLAG_DEFAULTS,
        "self_serve_flags": list(writable_flag_keys(org)),
    }


class FeatureFlagWorkflows:
    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.db = scope.db

    async def put_overrides(
        self, overrides: dict[str, bool], target_org_id: uuid.UUID | None
    ) -> dict[str, Any]:
        if self.scope.viewer.is_client:
            raise Forbidden("Staff membership required.")
        actor = self.scope.organization
        if not is_reseller(actor):
            raise Forbidden("A managing workspace is required to change feature settings.")
        try:
            clean = ff.validate_overrides(overrides)
        except ValueError as exc:
            raise InvalidInput(str(exc)) from exc
        writable = set(writable_flag_keys(actor))
        blocked = sorted((k for k in clean if k not in writable))
        if blocked:
            raise Forbidden("these flags are platform-managed: " + ", ".join(blocked))
        target = actor
        if target_org_id and target_org_id != self.scope.organization_id:
            found = (
                await self.db.execute(select(Organization).where(Organization.id == target_org_id))
            ).scalar_one_or_none()
            manages_every_org = org_type_of(actor) == ORG_TYPE_PLATFORM
            if found is not None and (manages_every_org or org_in_scope(actor, found)):
                target = found
            elif manages_every_org:
                raise NotFound("target org not found")
            else:
                raise Forbidden("The workspace is outside your management scope.")
        settings_obj = dict(target.settings or {})
        stored = settings_obj.get(ff.SETTINGS_KEY)
        if isinstance(stored, dict):
            for key, value in stored.items():
                if key in ff.SURFACE_FLAGS and isinstance(value, bool) and (key not in clean):
                    clean[key] = value
        settings_obj[ff.SETTINGS_KEY] = clean
        settings_obj[f"{ff.SETTINGS_KEY}_updated_at"] = datetime.now(UTC).isoformat()
        target.settings = settings_obj
        await self.db.flush()
        return {
            "flags": ff.resolve_flags(settings_obj),
            "overrides": clean,
            "target_org_id": str(target.id),
        }
