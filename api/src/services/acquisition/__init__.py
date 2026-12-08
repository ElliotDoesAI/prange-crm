from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.acquisition._ads import AdsOAuth, AdsWorkflows
from src.services.acquisition._connectors import ConnectorHooks, ConnectorOAuth, ConnectorWorkflows
from src.services.acquisition._trigger_links import TriggerLinkRedirect, TriggerLinkWorkflows

__all__ = (
    "ads",
    "ads_oauth",
    "connector_hooks",
    "connector_oauth",
    "connectors",
    "trigger_link_redirect",
    "trigger_links",
)


def ads(scope: Scope) -> AdsWorkflows:
    return AdsWorkflows(scope)


def ads_oauth(db: AsyncSession) -> AdsOAuth:
    return AdsOAuth(db)


def trigger_links(scope: Scope) -> TriggerLinkWorkflows:
    return TriggerLinkWorkflows(scope)


def trigger_link_redirect(db: AsyncSession) -> TriggerLinkRedirect:
    return TriggerLinkRedirect(db)


def connectors(scope: Scope) -> ConnectorWorkflows:
    return ConnectorWorkflows(scope)


def connector_oauth(db: AsyncSession) -> ConnectorOAuth:
    return ConnectorOAuth(db)


def connector_hooks(db: AsyncSession) -> ConnectorHooks:
    return ConnectorHooks(db)
