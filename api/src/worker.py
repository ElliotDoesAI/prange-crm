from celery import Celery
from celery.schedules import crontab
from src.core.config import settings
from src.core.crypto import assert_secrets_encryption_ready
from src.core.observability import init_sentry

assert_secrets_encryption_ready()
init_sentry("worker")
celery_app = Celery("crm", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_track_started=True,
    result_expires=3600,
    imports=(
        "src.tasks.email_sync",
        "src.tasks.automations",
        "src.tasks.connectors",
        "src.tasks.ads",
        "src.tasks.hygiene",
        "src.tasks.onboarding",
        "src.tasks.no_show",
        "src.tasks.outcomes",
        "src.tasks.team_attachments",
    ),
)
celery_app.autodiscover_tasks(["src.tasks"])
EMAIL_POLL_INTERVAL_SECONDS = 120
AUTOMATIONS_DUE_INTERVAL_SECONDS = 60
JOBBER_RECONCILE_HOUR = 4
JOBBER_RECONCILE_MINUTE = 0
QBO_SYNC_INTERVAL_SECONDS = 15 * 60
DNC_SWEEP_INTERVAL_SECONDS = 300
OUTCOMES_RECONCILE_INTERVAL_SECONDS = 3600
ONBOARDING_NUDGE_HOUR = 15
ONBOARDING_NUDGE_MINUTE = 0
AUTO_NO_SHOW_INTERVAL_SECONDS = 3600
GEO_RUN_DAY_OF_MONTH = 1
GEO_RUN_HOUR = 3
GEO_RUN_MINUTE = 0
TEAM_RETENTION_HOUR = 4
TEAM_RETENTION_MINUTE = 7
celery_app.conf.beat_schedule = {
    "email-poll-inbound": {"task": "email.poll_inbound", "schedule": EMAIL_POLL_INTERVAL_SECONDS},
    "automations-run-due": {
        "task": "automations.run_due",
        "schedule": AUTOMATIONS_DUE_INTERVAL_SECONDS,
    },
    "automations-scan-inbound-messages": {
        "task": "automations.scan_inbound_messages",
        "schedule": AUTOMATIONS_DUE_INTERVAL_SECONDS,
    },
    "connectors-reconcile-jobber": {
        "task": "connectors.reconcile_jobber",
        "schedule": crontab(hour=JOBBER_RECONCILE_HOUR, minute=JOBBER_RECONCILE_MINUTE),
    },
    "connectors-minimize-webhook-payloads": {
        "task": "connectors.minimize_webhook_payloads",
        "schedule": crontab(hour=JOBBER_RECONCILE_HOUR, minute=45),
    },
    "connectors-retry-webhook-events": {"task": "connectors.retry_webhook_events", "schedule": 60},
    "connectors-sync-quickbooks": {
        "task": "connectors.sync_quickbooks",
        "schedule": QBO_SYNC_INTERVAL_SECONDS,
    },
    "connectors-health-check": {
        "task": "connectors.health_check_all",
        "schedule": crontab(minute=0, hour="*/6"),
    },
    "ads-publish-social-due": {"task": "ads.publish_social_due", "schedule": 60},
    "onboarding-nudge-due": {
        "task": "onboarding.nudge_due",
        "schedule": crontab(hour=ONBOARDING_NUDGE_HOUR, minute=ONBOARDING_NUDGE_MINUTE),
    },
    "appointments-auto-no-show": {
        "task": "appointments.auto_no_show",
        "schedule": AUTO_NO_SHOW_INTERVAL_SECONDS,
    },
    "outcomes-reconcile": {
        "task": "outcomes.reconcile",
        "schedule": OUTCOMES_RECONCILE_INTERVAL_SECONDS,
    },
    "team-attachments-expire": {
        "task": "team_attachments.expire",
        "schedule": crontab(hour=TEAM_RETENTION_HOUR, minute=TEAM_RETENTION_MINUTE),
    },
}
from celery.signals import worker_process_init, worker_ready

_RLS_PROBE_PIDS: set[int] = set()


def _worker_rls_visibility_probe(**_kwargs: object) -> None:
    import asyncio
    import os

    pid = os.getpid()
    if pid in _RLS_PROBE_PIDS:
        return
    from src.core.database import get_async_engine, run_worker_rls_probe

    get_async_engine()
    try:
        asyncio.run(run_worker_rls_probe())
    except Exception as exc:
        if isinstance(exc, RuntimeError) and "rls.probe.zero_match" in str(exc):
            raise
        import logging

        logging.getLogger(__name__).error("rls.probe.unavailable", exc_info=True)
        return
    _RLS_PROBE_PIDS.add(pid)


worker_process_init.connect(_worker_rls_visibility_probe)
worker_ready.connect(_worker_rls_visibility_probe)
