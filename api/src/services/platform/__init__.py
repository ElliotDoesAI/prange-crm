from __future__ import annotations
from sqlalchemy.ext.asyncio import AsyncSession
from src.services.platform._health import HealthProbes

__all__ = ("health",)


def health() -> HealthProbes:
    return HealthProbes()
