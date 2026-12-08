from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import Select, select

ORG_TYPE_PLATFORM = "platform"
ORG_TYPE_AGENCY = "agency"
ORG_TYPE_CLIENT = "client"
RESELLER_ORG_TYPES = frozenset({ORG_TYPE_PLATFORM, ORG_TYPE_AGENCY})


def org_type_of(org: Any) -> str:
    return getattr(org, "org_type", None) or ORG_TYPE_CLIENT


def is_reseller(org: Any) -> bool:
    return org_type_of(org) in RESELLER_ORG_TYPES


def org_row_visible(actor_org: Any, target_org: Any) -> bool:
    return target_org.id == actor_org.id


def org_in_rollup_scope(actor_org: Any, target_org: Any) -> bool:
    if target_org.id == actor_org.id:
        return True
    parent = getattr(target_org, "parent_org_id", None)
    return bool(parent) and parent == actor_org.id


def org_in_scope(actor_org: Any, target_org: Any) -> bool:
    return org_in_rollup_scope(actor_org, target_org)


def base_query(model: Any, org: Any) -> Select:
    return select(model).where(model.org_id == org_id_of(org))


def org_id_of(org: Any) -> uuid.UUID:
    inner = getattr(org, "org", None)
    if inner is not None and hasattr(inner, "id"):
        return inner.id
    if hasattr(org, "id"):
        return org.id
    if isinstance(org, uuid.UUID):
        return org
    raise TypeError(f"base_query: cannot resolve org_id from {type(org)!r}")
