from __future__ import annotations
import logging
from src.core.config import settings

logger = logging.getLogger(__name__)
_initialized = False


def sentry_enabled() -> bool:
    return _initialized


def init_sentry(service: str) -> bool:
    global _initialized
    if _initialized:
        return True
    dsn = (settings.sentry_dsn or "").strip()
    if not dsn or not dsn.startswith("http"):
        return False
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN set but sentry-sdk not installed; Sentry disabled")
        return False
    sentry_sdk.init(
        dsn=dsn, environment=settings.app_env, traces_sample_rate=0.0, send_default_pii=False
    )
    sentry_sdk.set_tag("service", service)
    _initialized = True
    logger.info("sentry.initialized service=%s env=%s", service, settings.app_env)
    return True


def set_org_tag(org_id: str | None) -> None:
    if not _initialized or not org_id:
        return
    try:
        import sentry_sdk

        sentry_sdk.set_tag("org_id", org_id)
    except Exception:
        pass
