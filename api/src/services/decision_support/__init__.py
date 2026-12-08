from __future__ import annotations
from src.core.scope import Scope
from src.services.decision_support._reports import ReportsWorkflows
from src.services.decision_support._reputation import ReputationWorkflows

__all__ = ("reports", "reputation")


def reputation(scope: Scope) -> ReputationWorkflows:
    return ReputationWorkflows(scope)


def reports(scope: Scope) -> ReportsWorkflows:
    return ReportsWorkflows(scope)


from src.services.decision_support._geo import GeoWorkflows


def geo(scope: Scope) -> GeoWorkflows:
    return GeoWorkflows(scope)
