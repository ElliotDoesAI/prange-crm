from __future__ import annotations
from src.connectors.base import Connector, ConnectorError, TokenBundle
from src.connectors.jobber import JobberConnector
from src.connectors.models import ConnectorAccount, ConnectorRevenue, ConnectorWebhookEvent
from src.connectors.quickbooks import QuickBooksConnector

REGISTRY: dict[str, type[Connector]] = {
    JobberConnector.provider: JobberConnector,
    QuickBooksConnector.provider: QuickBooksConnector,
}


def get_connector(provider: str) -> type[Connector] | None:
    return REGISTRY.get((provider or "").strip().lower())


__all__ = [
    "Connector",
    "ConnectorError",
    "TokenBundle",
    "JobberConnector",
    "QuickBooksConnector",
    "ConnectorAccount",
    "ConnectorRevenue",
    "ConnectorWebhookEvent",
    "REGISTRY",
    "get_connector",
]
