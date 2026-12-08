import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from pydantic import ValidationError
from src.core.config import Settings
from src.services import checkout, welcome_email


class CheckoutLanding(unittest.IsolatedAsyncioTestCase):
    async def check_destination(self, path, browser, email):
        env = {"APP_BASE_URL": "https://example.com/", "CHECKOUT_LANDING_PATH": path}
        with patch.dict(os.environ, env):
            config = Settings(_env_file=None)
        link = SimpleNamespace(status="paid", provisioned_org_id=None, meta={"supabase_user_id": "fixture"})
        with (
            patch.object(checkout, "_password_grant", new=AsyncMock(return_value={"user": {"id": "fixture"}})),
            patch.object(checkout, "settings", config),
            patch.object(welcome_email, "app_settings", config),
            patch.object(checkout, "resolve_link", new=AsyncMock(return_value=link)),
            patch.object(
                checkout, "StripeBilling", side_effect=AssertionError("unexpected provider")
            ),
        ):
            result = await checkout.complete_checkout(
                None, token="fixture", payment_method_id=None, agency_org_id=None, email="test@example.com", password=os.urandom(12).hex()
            )
            self.assertEqual(result["dashboard_url"], browser)
            self.assertEqual(welcome_email._dashboard_url(), email)

    async def test_configured_intake_path(self):
        await self.check_destination(
            "/client/intake", "/client/intake", "https://example.com/client/intake"
        )

    async def test_unchanged_default(self):
        old = "https://example.com/dashboard/get-started"
        await self.check_destination("", old, old)

    def test_outside_origin_not_accepted(self):
        for bad in ("//outside.invalid", "https://outside.invalid", "/\\outside.invalid"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                Settings(_env_file=None, checkout_landing_path=bad)


if __name__ == "__main__":
    unittest.main(verbosity=2)
