import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from src.core.config import settings
from src.services.creative._onboarding_media import OnboardingWorkflows


class IntakeFunnel(unittest.IsolatedAsyncioTestCase):
    async def submit(self, enabled):
        db = MagicMock(flush=AsyncMock(), refresh=AsyncMock())
        flow = OnboardingWorkflows(
            SimpleNamespace(
                db=db,
                user_id=uuid4(),
                organization_id=uuid4(),
                organization=SimpleNamespace(parent_org_id=None),
            )
        )
        flow._get_row = AsyncMock(return_value=None)
        flow._enqueue_funnel_job = AsyncMock(
            side_effect=None if enabled else AssertionError("funnel unavailable")
        )
        with (
            patch(
                "src.services.intake_form_defs.active_form_version", new=AsyncMock(return_value=7)
            ),
            patch("src.services.automation_actions.cancel_scheduled_by_key", new=AsyncMock()),
            patch("src.services.automations.emit_event", new=AsyncMock()),
        ):
            result = await flow.submit_media(
                {"answer": "sample", "domainPassword": "omit"}, is_client=True
            )
        (row,) = db.add.call_args.args
        self.assertEqual(row.org_id, flow.scope.organization_id)
        self.assertTrue(row.submitted)
        self.assertIsNotNone(row.submitted_at)
        self.assertEqual(
            result, {"data": row.data, "submitted": True, "updated_at": row.updated_at}
        )
        self.assertEqual(row.data["answer"], "sample")
        self.assertNotIn("domainPassword", row.data)
        self.assertEqual(row.data["_meta"]["form_version"], 7)
        if enabled:
            flow._enqueue_funnel_job.assert_awaited_once_with({"answer": "sample"})
        else:
            flow._enqueue_funnel_job.assert_not_awaited()

    async def test_submit_without_funnel_storage(self):
        await self.submit(False)

    async def test_explicit_funnel_build(self):
        with patch.object(settings, "onboarding_funnel_build_enabled", True):
            await self.submit(True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
