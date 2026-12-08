import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy import create_engine

from src.services.decision_support._reports import ReportsWorkflows


def test_revenue_keeps_currencies_and_workspaces_separate():
    org = uuid4()
    now = datetime.now(UTC)
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("ATTACH ':memory:' AS crm")
        connection.exec_driver_sql(
            "CREATE TABLE crm.stripe_invoices "
            "(id INTEGER, org_id TEXT, currency TEXT, amount_paid_cents INTEGER, "
            "paid_at TEXT, created_at_stripe TEXT, created_at TEXT)"
        )
        connection.exec_driver_sql(
            "INSERT INTO crm.stripe_invoices VALUES (?, ?, ?, ?, ?, NULL, NULL)",
            [
                (1, org.hex, "usd", 125, now.isoformat()),
                (2, org.hex, "eur", 200, now.isoformat()),
                (3, org.hex, "usd", 75, now.isoformat()),
                (4, uuid4().hex, "usd", 500, now.isoformat()),
                (5, org.hex, "usd", 500, (now - timedelta(days=40)).isoformat()),
            ],
        )

        async def execute(stmt):
            return connection.execute(stmt)

        scope = SimpleNamespace(db=SimpleNamespace(execute=execute), organization_id=org)
        assert asyncio.run(ReportsWorkflows(scope).revenue(30)) == {"totals": [
            {"currency": "eur", "invoice_count": 1, "amount_cents": 200},
            {"currency": "usd", "invoice_count": 2, "amount_cents": 200},
        ]}
    engine.dispose()
