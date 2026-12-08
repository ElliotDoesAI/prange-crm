import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from src.core.client_window import enforce_client_window
from src.core.config import settings
from src.core.crypto import assert_jwt_ready, assert_secrets_encryption_ready
from src.core.database import close_db
from src.core.observability import init_sentry, set_org_tag
from src.routes.activities import router as activities_router
from src.routes.action_grants import router as action_grants_router
from src.routes.ads import router as ads_router
from src.routes.automation import router as automation_router
from src.routes.automation import rules_router as automation_rules_router
from src.routes.calendar import router as calendar_router
from src.routes.calendar import webhooks_bridge_router as calendar_webhooks_router
from src.routes.calendar_connect import callback_router as calendar_connect_callback_router
from src.routes.calendar_connect import router as calendar_connect_router
from src.routes.billing import router as billing_router
from src.routes.checkout_admin import router as checkout_admin_router
from src.routes.public_branding import router as public_branding_router
from src.routes.public_chat import router as public_chat_router
from src.routes.public_checkout import router as public_checkout_router
from src.routes.provisioning import router as provisioning_router
from src.routes.onboarding_media import router as onboarding_media_router
from src.routes.calls import router as calls_router
from src.routes.contacts import router as contacts_router
from src.routes.connectors import router as connectors_router
from src.routes.connectors import webhooks_bridge_router as connectors_webhooks_router
from src.routes.feature_flags import router as feature_flags_router
from src.routes.conversations import router as conversations_router
from src.routes.conversations import webhooks_bridge_router as conversations_webhooks_router
from src.routes.custom_objects import router as custom_objects_router
from src.routes.customization import router as customization_router
from src.routes.device_tokens import router as device_tokens_router
from src.routes.email import router as email_router
from src.routes.forms import public_router as forms_public_router
from src.routes.forms import router as forms_router
from src.routes.reputation import router as reputation_router
from src.routes.associations import router as associations_router
from src.routes.notifications import router as notifications_router
from src.routes.geo import router as geo_router
from src.routes.health import router as health_router
from src.routes.kb import router as kb_router
from src.routes.job_costing import router as job_costing_router
from src.routes.lean_fsm import router as lean_fsm_router
from src.routes.orgs import router as orgs_router
from src.routes.permissions import router as permissions_router
from src.routes.pipelines import router as pipelines_router
from src.routes.pm import router as pm_router
from src.routes.properties import router as properties_router
from src.routes.funnels import public_router as funnels_public_router
from src.routes.funnels import router as funnels_router
from src.routes.reports import router as reports_router
from src.routes.proposals import docuseal_webhook_router, proposals_router
from src.routes.internal_scheduling import router as internal_scheduling_router
from src.routes.scheduling import public_router as scheduling_public_router
from src.routes.scheduling import router as scheduling_router
from src.routes.snapshots import router as snapshots_router
from src.routes.staff import router as staff_router
from src.routes.suppression import router as suppression_router
from src.routes.team import router as team_router
from src.routes.trigger_links import redirect_router as trigger_links_redirect_router
from src.routes.trigger_links import router as trigger_links_router
from src.routes.unsubscribe import router as unsubscribe_router
from src.routes.push import router as push_router
from src.routes.agent_governance import router as agent_governance_router
from src.routes.webhooks_integrations import router as integrations_router
from src.routes.sentry_webhook import router as sentry_webhook_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )
    # Request URLs can contain provider credentials or contact details.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    assert_secrets_encryption_ready()
    assert_jwt_ready()
    yield
    await close_db()


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return response


class SentryOrgMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        set_org_tag(request.headers.get("X-Org-Id"))
        return await call_next(request)


class PublicRateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method == "POST" and request.url.path.startswith("/api/v1/public/"):
            from src.core.rate_limit import check_rate_limit, client_ip

            ip = client_ip(
                request.client.host if request.client else None,
                request.headers.get("x-forwarded-for"),
            )
            allowed, retry_after = await check_rate_limit(
                f"rl:public:{ip}", limit=30, window_seconds=60, redis_url=settings.redis_url
            )
            if not allowed:
                return Response(
                    content='{"detail":"rate limited"}',
                    status_code=429,
                    media_type="application/json",
                    headers={"Retry-After": str(retry_after)},
                )
        return await call_next(request)


class PublicCorsPreflightMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        if request.method == "OPTIONS" and request.url.path.startswith("/api/v1/public/"):
            return Response(
                status_code=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                    "Access-Control-Allow-Headers": "Content-Type",
                    "Access-Control-Max-Age": "86400",
                    "Vary": "Origin",
                },
            )
        return await call_next(request)


def create_app() -> FastAPI:
    init_sentry("api")
    _expose_docs = settings.app_env != "production"
    app = FastAPI(
        title=settings.app_name,
        description="Customer relationship management API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if _expose_docs else None,
        redoc_url="/redoc" if _expose_docs else None,
        openapi_url="/openapi.json" if _expose_docs else None,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_origin_regex="^https?://(localhost|127\\.0\\.0\\.1)(:\\d+)?$" if settings.app_env == "development" else None,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(SentryOrgMiddleware)
    app.add_middleware(PublicRateLimitMiddleware)
    app.add_middleware(PublicCorsPreflightMiddleware)
    API, ROOT = ("/api/v1", "")
    _orig_include_router = app.include_router

    def _include_router(router, **kwargs):
        enforce_client_window(router)
        return _orig_include_router(router, **kwargs)

    app.include_router = _include_router
    app.include_router(health_router, prefix=API, tags=["health"])
    mounts = (
        (contacts_router, API),
        (activities_router, API),
        (action_grants_router, API),
        (ads_router, API),
        (automation_router, API),
        (automation_rules_router, API),
        (calendar_router, API),
        (calendar_webhooks_router, API),
        (calendar_connect_callback_router, API),
        (calendar_connect_router, API),
        (calls_router, API),
        (connectors_router, API),
        (connectors_webhooks_router, API),
        (conversations_router, API),
        (conversations_webhooks_router, API),
        (pipelines_router, API),
        (pm_router, API),
        (properties_router, API),
        (funnels_router, API),
        (funnels_public_router, API),
        (forms_router, API),
        (forms_public_router, API),
        (reports_router, API),
        (geo_router, API),
        (customization_router, API),
        (custom_objects_router, API),
        (associations_router, API),
        (feature_flags_router, API),
        (device_tokens_router, API),
        (permissions_router, API),
        (staff_router, API),
        (orgs_router, API),
        (snapshots_router, API),
        (email_router, API),
        (reputation_router, API),
        (notifications_router, API),
        (billing_router, API),
        (checkout_admin_router, API),
        (public_checkout_router, API),
        (provisioning_router, API),
        (onboarding_media_router, API),
        (suppression_router, API),
        (integrations_router, API),
        (kb_router, API),
        (lean_fsm_router, API),
        (job_costing_router, API),
        (proposals_router, API),
        (docuseal_webhook_router, API),
        (scheduling_router, API),
        (scheduling_public_router, API),
        (internal_scheduling_router, API),
        (public_branding_router, API),
        (public_chat_router, API),
        (sentry_webhook_router, API),
        (team_router, API),
        (push_router, API),
        (agent_governance_router, API),
        (trigger_links_router, API),
        (trigger_links_redirect_router, ROOT),
        (unsubscribe_router, ROOT),
    )
    for router, prefix in mounts:
        app.include_router(router, prefix=prefix)
    return app


app = create_app()
