from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.dependencies import CurrentUser
from src.core.scope import Scope
from src.services.administration._billing import BillingHooks
from src.services.administration._feature_flags import FeatureFlagWorkflows, read_flags
from src.services.administration._domains import DomainWorkflows
from src.services.administration._orgs import OrgDirectory, OrgWorkflows
from src.services.administration._permissions import PermissionWorkflows, UserPrefWorkflows
from src.services.administration._provisioning import ProvisioningWorkflows
from src.services.administration._snapshots import SnapshotApply, SnapshotWorkflows
from src.services.administration._staff import StaffWorkflows

__all__ = (
    "billing_hooks",
    "domains",
    "feature_flags",
    "org_directory",
    "orgs",
    "permissions",
    "provisioning",
    "read_flags",
    "snapshots",
    "snapshot_apply",
    "staff",
    "user_prefs",
)


def feature_flags(scope: Scope) -> FeatureFlagWorkflows:
    return FeatureFlagWorkflows(scope)


def provisioning(db: AsyncSession) -> ProvisioningWorkflows:
    return ProvisioningWorkflows(db)


def snapshots(scope: Scope) -> SnapshotWorkflows:
    return SnapshotWorkflows(scope)


def snapshot_apply(db: AsyncSession) -> SnapshotApply:
    return SnapshotApply(db)


def staff(scope: Scope) -> StaffWorkflows:
    return StaffWorkflows(scope)


def permissions(scope: Scope) -> PermissionWorkflows:
    return PermissionWorkflows(scope)


def user_prefs(db: AsyncSession, user_id: object) -> UserPrefWorkflows:
    return UserPrefWorkflows(db, user_id)


def orgs(scope: Scope) -> OrgWorkflows:
    return OrgWorkflows(scope)


def org_directory(db: AsyncSession, user: CurrentUser) -> OrgDirectory:
    return OrgDirectory(db, user)


def domains(db: AsyncSession, user: CurrentUser) -> DomainWorkflows:
    return DomainWorkflows(db, user)


def billing_hooks(db: AsyncSession) -> BillingHooks:
    return BillingHooks(db)
