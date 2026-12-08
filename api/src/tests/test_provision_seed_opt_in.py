import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from src.core.models.crm import Pipeline, Stage, Tag
from src.services import provision


class ProvisionSeeds(unittest.IsolatedAsyncioTestCase):
    async def provision(self, enabled):
        org = uuid4()
        db = MagicMock(flush=AsyncMock(), execute=AsyncMock(return_value=MagicMock()))
        db.execute.return_value.scalar_one_or_none.return_value = None
        with (
            patch(
                "src.core.permissions.ensure_default_sets", new_callable=AsyncMock
            ) as permissions,
            patch.object(provision, "_ensure_default_calendar", new_callable=AsyncMock) as calendar,
            patch.object(
                provision, "_ensure_default_custom_fields", new_callable=AsyncMock
            ) as fields,
        ):
            opts = {"include_legacy_seeds": True} if enabled else {}
            tenant = await provision.provision_org(db, org_id=org, **opts)
            permissions.assert_awaited_once_with(db, org)
            records = [args.args[0] for args in db.add.call_args_list]
            self.assertIn(tenant, records)
            self.assertTrue(all((row.org_id == org for row in records)))
            self.assertEqual([p.name for p in records if isinstance(p, Pipeline)], ["Sales"])
            self.assertEqual(
                [s.name for s in records if isinstance(s, Stage)], provision.DEFAULT_STAGES
            )
            self.assertEqual(
                [t.name for t in records if isinstance(t, Tag)],
                [t[0] for t in provision.DEFAULT_TAGS],
            )
            for leg, arg in ((calendar, org), (fields, org)):
                if enabled:
                    leg.assert_awaited_once_with(db, arg)
                else:
                    leg.assert_not_awaited()

    async def test_default_keeps_only_core_seeds(self):
        await self.provision(False)

    async def test_opt_in_restores_optional_seeds(self):
        await self.provision(True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
