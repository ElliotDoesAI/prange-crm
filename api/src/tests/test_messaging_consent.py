from datetime import UTC, datetime
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from src.services.automation_actions import execute_action
from src.services.forms import _consent_for_submission
from src.services.suppression import messaging_allowed, record_consent, InvalidSuppressionValue


class MessagingConsentTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.tenant = SimpleNamespace(org_id=uuid4())
        self.contact = SimpleNamespace(
            org_id=self.tenant.org_id,
            id=uuid4(),
            phone="+12025550123",
            email="recipient@example.com",
            custom={"sms_consent": True, "email_consent": True},
            dnc=False,
        )
        self.db = AsyncMock()
        self.db.add = Mock()

    def grant(self, **changes):
        attrs = dict(
            source="staff",
            created_at=datetime.now(UTC),
            actor=f"user:{uuid4()}",
            status="granted",
            meta={"destination": self.contact.phone, "method": "Signed request"},
        )
        return SimpleNamespace(**{**attrs, **changes})

    async def test_editable_and_imported_custom_flags_do_not_authorize_workflows(self):
        for channel in ("sms", "email"):
            for event in (
                None,
                self.grant(status="revoked"),
                self.grant(source=None),
                self.grant(created_at=None),
                self.grant(actor="system"),
            ):
                self.db.scalar.return_value = event
                self.assertEqual(
                    await execute_action(
                        self.db,
                        tenant=self.tenant,
                        contact=self.contact,
                        action={"type": f"send_{channel}"},
                    ),
                    "skipped",
                )

    async def test_proof_is_bound_to_destination_and_suppression_wins(self):
        self.db.scalar.return_value = self.grant()
        with patch("src.services.suppression.resolve_hits", new_callable=AsyncMock) as hits:
            hits.return_value = []
            self.assertTrue(await messaging_allowed(self.db, self.tenant, self.contact, "sms"))
            hits.return_value = [{"store": "contact"}]
            self.assertFalse(await messaging_allowed(self.db, self.tenant, self.contact, "sms"))
            hits.return_value = []
            self.contact.phone = "+12025550124"
            self.assertFalse(await messaging_allowed(self.db, self.tenant, self.contact, "sms"))

    async def test_cross_org_and_dnc_skip_before_lookup(self):
        self.contact.dnc = True
        self.assertFalse(await messaging_allowed(self.db, self.tenant, self.contact, "email"))
        self.contact.dnc = False
        self.contact.org_id = uuid4()
        self.assertFalse(await messaging_allowed(self.db, self.tenant, self.contact, "sms"))
        self.db.scalar.assert_not_awaited()

    async def test_widget_only_permits_checked_reply_to_same_number(self):
        proof = {
            "destination": self.contact.phone,
            "activity_id": str(uuid4()),
            "wording": "Example consent",
        }
        with patch("src.services.suppression.resolve_hits", AsyncMock(return_value=[])):
            for widget, expected in [
                (self.grant(source="chat_widget", meta=proof), True),
                (self.grant(meta={**proof, "destination": "different"}), False),
                (self.grant(status="denied", meta=proof), False),
                (None, False),
            ]:
                self.db.scalar.side_effect = [None, widget]
                self.assertEqual(
                    await messaging_allowed(
                        self.db, self.tenant, self.contact, "sms", webchat_thread=uuid4()
                    ),
                    expected,
                )
            self.db.scalar.side_effect = [None]
            self.assertFalse(await messaging_allowed(self.db, self.tenant, self.contact, "sms"))
            self.db.scalar.side_effect = [self.grant(status="revoked")]
            self.assertFalse(
                await messaging_allowed(
                    self.db, self.tenant, self.contact, "sms", webchat_thread=uuid4()
                )
            )

    async def test_manual_grant_requires_authenticated_actor_and_method(self):
        self.db.scalar.return_value = self.contact
        params = dict(
            org_id=self.tenant.org_id,
            contact_id=self.contact.id,
            channel="email",
            status="granted",
            actor=f"user:{uuid4()}",
        )
        with self.assertRaises(InvalidSuppressionValue):
            await record_consent(self.db, source="  ", **params)
        with self.assertRaises(InvalidSuppressionValue):
            await record_consent(self.db, source="Signed request", **{**params, "actor": "system"})
        await record_consent(self.db, source="Signed request", **params)
        row = self.db.add.call_args.args[0]
        self.assertEqual((row.actor, row.source), (params["actor"], "staff"))
        self.assertEqual(row.meta, {"method": "Signed request", "destination": self.contact.email})

    def test_forms_require_visible_checked_channel_specific_consent(self):
        field = {"type": "consent", "key": "agree", "consent_channel": "email"}
        email = {"type": "email", "key": "email"}
        form = SimpleNamespace(
            id=uuid4(), org_id=self.tenant.org_id, schema={"steps": [{"fields": [email, field]}]}
        )
        submission = SimpleNamespace(id=uuid4())
        values = {"email": self.contact.email, "agree": "true", "sms_consent": True}

        def rows(v, hidden=()):
            return list(_consent_for_submission(form, submission, self.contact, v, hidden))

        (row,) = rows(values)
        self.assertEqual(
            (row.channel, row.source, row.meta["submission_id"]),
            ("email", "form", str(submission.id)),
        )
        self.assertEqual(row.meta["destination"], self.contact.email)
        self.assertFalse(rows(values, {"agree"}))
        self.assertFalse(rows(values, {"email"}))
        self.assertFalse(rows({**values, "agree": "false"}))
        self.assertFalse(rows({**values, "email": "elsewhere@example.com"}))
        field.pop("consent_channel")
        self.assertFalse(rows(values))
