from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.creative._forms import FormPublic, FormWorkflows
from src.services.creative._funnels import FunnelPublic, FunnelWorkflows
from src.services.creative._kb import KbWorkflows
from src.services.creative._onboarding_media import OnboardingWorkflows

__all__ = ("form_public", "forms", "funnel_public", "funnels", "kb", "onboarding")


def forms(scope: Scope) -> FormWorkflows:
    return FormWorkflows(scope)


def form_public(db: AsyncSession) -> FormPublic:
    return FormPublic(db)


def funnels(scope: Scope) -> FunnelWorkflows:
    return FunnelWorkflows(scope)


def funnel_public(db: AsyncSession) -> FunnelPublic:
    return FunnelPublic(db)


def kb(scope: Scope) -> KbWorkflows:
    return KbWorkflows(scope)


def onboarding(scope: Scope) -> OnboardingWorkflows:
    return OnboardingWorkflows(scope)
