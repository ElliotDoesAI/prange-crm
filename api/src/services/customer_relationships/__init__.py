from __future__ import annotations
from src.core.scope import Scope
from src.services.customer_relationships._activities import ActivityWorkflows
from src.services.customer_relationships._associations import AssociationWorkflows
from src.services.customer_relationships._contacts import ContactWorkflows
from src.services.customer_relationships._custom_objects import CustomObjectWorkflows
from src.services.customer_relationships._customization import CustomizationWorkflows
from src.services.customer_relationships._pipelines import PipelineWorkflows

__all__ = ("activities", "associations", "contacts", "custom_objects", "customization", "pipelines")


def contacts(scope: Scope) -> ContactWorkflows:
    return ContactWorkflows(scope)


def activities(scope: Scope) -> ActivityWorkflows:
    return ActivityWorkflows(scope)


def customization(scope: Scope) -> CustomizationWorkflows:
    return CustomizationWorkflows(scope)


def custom_objects(scope: Scope) -> CustomObjectWorkflows:
    return CustomObjectWorkflows(scope)


def associations(scope: Scope) -> AssociationWorkflows:
    return AssociationWorkflows(scope)


def pipelines(scope: Scope) -> PipelineWorkflows:
    return PipelineWorkflows(scope)
