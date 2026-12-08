from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.scope import Scope
from src.services.customer_engagement._conversations import ConversationWorkflows, InboundSms
from src.services.customer_engagement._email import (
    EmailOAuth,
    EmailWorkflows,
    render_contact_tokens,
    send_email_in_conversation,
)
from src.services.customer_engagement._webhooks import IntegrationWebhooks

__all__ = (
    "conversations",
    "email",
    "email_oauth",
    "inbound_sms",
    "integrations",
    "render_contact_tokens",
    "send_email_in_conversation",
    "EmailOAuth",
)


def conversations(scope: Scope) -> ConversationWorkflows:
    return ConversationWorkflows(scope)


def email(scope: Scope) -> EmailWorkflows:
    return EmailWorkflows(scope)


def email_oauth(db: AsyncSession) -> EmailOAuth:
    return EmailOAuth(db)


def inbound_sms(db: AsyncSession) -> InboundSms:
    return InboundSms(db)


def integrations(db: AsyncSession) -> IntegrationWebhooks:
    return IntegrationWebhooks(db)
