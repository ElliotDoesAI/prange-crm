from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.collaboration._device_tokens import DeviceTokenWorkflows
from src.services.collaboration._notifications import HealthNudges, NotificationWorkflows
from src.services.collaboration._push import PushWorkflows
from src.services.collaboration._team import TeamWorkflows
from src.services.collaboration._team_bot import TeamBotHooks, extract_hook_text
from src.services.collaboration._unsubscribe import Unsubscribe

__all__ = (
    "device_tokens",
    "extract_hook_text",
    "health_nudges",
    "notifications",
    "push",
    "team",
    "team_bot",
    "unsubscribe",
)


def unsubscribe(db: AsyncSession) -> Unsubscribe:
    return Unsubscribe(db)


def device_tokens(scope: Scope) -> DeviceTokenWorkflows:
    return DeviceTokenWorkflows(scope)


def push(db: AsyncSession, user_id: uuid.UUID) -> PushWorkflows:
    return PushWorkflows(db, user_id)


def notifications(scope: Scope) -> NotificationWorkflows:
    return NotificationWorkflows(scope)


def health_nudges(db: AsyncSession) -> HealthNudges:
    return HealthNudges(db)


def team_bot(db: AsyncSession) -> TeamBotHooks:
    return TeamBotHooks(db)


def team(db: AsyncSession, team_org: uuid.UUID) -> TeamWorkflows:
    return TeamWorkflows(db, team_org)
