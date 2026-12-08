from __future__ import annotations
from src.core.config import settings as product_settings
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from src.core.config import settings as app_settings
from src.core.models.organization import Organization
from src.services.onboarding_settings import merged_onboarding_settings

logger = logging.getLogger(__name__)


def _dashboard_url() -> str:
    return app_settings.checkout_landing_url


def render_welcome_template(template: str, *, business_name: str, dashboard_url: str) -> str:
    return template.replace("{{business_name}}", business_name).replace(
        "{{dashboard_url}}", dashboard_url
    )


async def send_welcome_email(db: AsyncSession, org: Organization, recipient: str) -> str:
    try:
        recipient = (recipient or "").strip()
        if not recipient:
            return "skipped"
        cfg = merged_onboarding_settings(org.settings)["welcome_email"]
        if not cfg.get("enabled"):
            logger.info("welcome_email.disabled org=%s", org.id)
            return "disabled"
        business_name = org.name or f"{product_settings.app_name}"
        dashboard_url = _dashboard_url()
        subject = render_welcome_template(
            str(cfg.get("subject") or ""), business_name=business_name, dashboard_url=dashboard_url
        )
        body = render_welcome_template(
            str(cfg.get("body") or ""), business_name=business_name, dashboard_url=dashboard_url
        )
        from src.services.lead_alerts import send_internal_email

        result = await send_internal_email(
            db, org=org, recipients=[recipient], subject=subject, body=body
        )
        logger.info("welcome_email.result org=%s result=%s", org.id, result)
        return result
    except Exception:
        logger.warning("welcome_email.unexpected org=%s", getattr(org, "id", None))
        return "error"
