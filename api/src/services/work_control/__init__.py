from __future__ import annotations
import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.work_control._agent_governance import AgentGovernance
from src.services.work_control._automation import AutomationHooks, AutomationWorkflows
from src.services.work_control._pm import PmTicketTasks, PmWorkflows

__all__ = ("agent_governance", "automation", "automation_hooks", "pm", "pm_ticket_tasks")


def agent_governance(scope: Scope) -> AgentGovernance:
    return AgentGovernance(scope)


def automation(scope: Scope) -> AutomationWorkflows:
    return AutomationWorkflows(scope)


def automation_hooks(db: AsyncSession) -> AutomationHooks:
    return AutomationHooks(db)


def pm(scope: Scope) -> PmWorkflows:
    return PmWorkflows(scope)


def pm_ticket_tasks(
    db: AsyncSession,
    *,
    org_id: uuid.UUID,
    user_id: uuid.UUID,
    actor: str,
    impersonating: bool,
    envelope: object | None = None,
    restricts_assigned_data: bool = False,
    actor_id: uuid.UUID | None = None,
) -> PmTicketTasks:
    return PmTicketTasks(
        db,
        org_id=org_id,
        user_id=user_id,
        actor=actor,
        impersonating=impersonating,
        envelope=envelope,
        restricts_assigned_data=restricts_assigned_data,
        actor_id=actor_id,
    )
