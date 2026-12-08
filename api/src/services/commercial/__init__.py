from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.commercial._checkout_admin import CheckoutAdminWorkflows
from src.services.commercial._proposals import ProposalWebhook, ProposalWorkflows, checkout_token
from src.services.commercial._public import PublicCheckout

__all__ = ("checkout_admin", "proposals", "public_checkout", "proposal_webhook", "checkout_token")


def checkout_admin(scope: Scope) -> CheckoutAdminWorkflows:
    return CheckoutAdminWorkflows(scope)


def proposals(scope: Scope) -> ProposalWorkflows:
    return ProposalWorkflows(scope)


def public_checkout(db: AsyncSession) -> PublicCheckout:
    return PublicCheckout(db)


def proposal_webhook(db: AsyncSession) -> ProposalWebhook:
    return ProposalWebhook(db)
