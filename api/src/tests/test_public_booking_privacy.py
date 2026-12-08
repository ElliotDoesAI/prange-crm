from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

from src.core.models.suppression import ConsentRecord
from src.services import booking, jobs
from src.services.scheduling._public import PublicScheduling
from src.services.suppression import messaging_allowed
from src.services._errors import InvalidInput


class PublicBookingPrivacy(IsolatedAsyncioTestCase):
    async def test_geocoder_is_off_by_default_and_does_not_log_addresses(self):
        with patch.object(jobs.settings, "dispatch_geocoder_url", ""), patch.object(jobs.http.client, "HTTPSConnection") as connect:
            self.assertIsNone(jobs.geocode_address("test location"))
            connect.assert_not_called()
        with patch.object(jobs.settings, "dispatch_geocoder_url", "https://example.com/search"), patch.object(jobs.http.client, "HTTPSConnection") as connect:
            connect.return_value.getresponse.return_value.status = 503
            with self.assertLogs(jobs.logger, level="INFO") as captured:
                self.assertIsNone(jobs.geocode_address("test location"))
            self.assertNotIn("test location", str(captured.output))
            self.assertIn("503", str(captured.output))

    async def test_booking_validates_checkbox_wording_and_destination(self):
        db = AsyncMock()
        db.get.return_value = SimpleNamespace(name="Example workspace")
        service = PublicScheduling(db)
        calendar = SimpleNamespace(org_id=uuid4())
        service._event_type = AsyncMock(return_value=(calendar, MagicMock()))
        service._resources_flag = AsyncMock(return_value=False)
        now = datetime.now(UTC)
        contact = SimpleNamespace(phone="+12025550100")
        result = SimpleNamespace(id=uuid4(), start_utc=now, end_utc=now, reschedule_token=None, cancel_token=None)
        args = dict(start=now, name="Guest", email=None, phone=contact.phone, timezone_name="UTC", form_data={})
        wording = await service._consent_text(calendar.org_id)
        self.assertIn("Example workspace", wording)
        with patch.object(booking, "resolve_or_create_contact", AsyncMock(return_value=contact)), patch.object(booking, "create_booking", AsyncMock(return_value=result)) as create:
            await service.book("calendar", "event", **args)
            self.assertIsNone(create.await_args.kwargs["sms_consent_wording"])
            with self.assertRaises(InvalidInput):
                await service.book("calendar", "event", **args, sms_consent=True, sms_consent_text="old wording")
            with self.assertRaises(InvalidInput):
                await service.book("calendar", "event", **{**args, "phone": "+12025550101"}, sms_consent=True, sms_consent_text=wording)
            await service.book("calendar", "event", **args, sms_consent=True, sms_consent_text=wording)
            self.assertEqual(create.await_args.kwargs["sms_consent_wording"], wording)

    async def test_consent_event_is_scoped_to_the_booking(self):
        db = MagicMock()
        db.flush = AsyncMock()
        org_id, booking_id = uuid4(), uuid4()
        contact = SimpleNamespace(id=uuid4(), org_id=org_id, phone="+12025550100", email=None, dnc=False)
        cal = SimpleNamespace(id=uuid4())
        event = SimpleNamespace(id=uuid4(), duration_min=30, name="Visit")
        start = datetime.now(UTC) + timedelta(days=1)
        def assign_id(row):
            if isinstance(row, booking.Booking):
                row.id = booking_id
        db.add.side_effect = assign_id
        with (patch.object(booking, "_is_slot_free", AsyncMock(return_value=True)),
              patch.object(booking, "org_display_tz", AsyncMock(return_value="UTC")),
              patch.object(booking, "_appointment_activity_meta", AsyncMock(side_effect=RuntimeError("end fixture"))),
              self.assertRaisesRegex(RuntimeError, "end fixture")):
            await booking.create_booking(db, org_id=org_id, cal=cal, event_type=event, contact=contact,
                                         start=start, timezone_name="UTC", member_id=uuid4(), source="public",
                                         sms_consent_wording="Example booking consent")
        events = [c.args[0] for c in db.add.call_args_list if isinstance(c.args[0], ConsentRecord)]
        self.assertEqual(len(events), 1)
        grant = events[0]
        self.assertEqual((grant.actor, grant.channel, grant.source), ("contact", "sms", "public_booking"))
        self.assertEqual(grant.meta, {"booking_id": str(booking_id), "destination": contact.phone,
                                      "wording": "Example booking consent"})
        grant.created_at = start
        tenant = SimpleNamespace(org_id=org_id)
        with patch("src.services.suppression.resolve_hits", AsyncMock(return_value=[])):
            db.scalar = AsyncMock(side_effect=[None, grant])
            self.assertTrue(await messaging_allowed(db, tenant, contact, "sms", booking_id=booking_id))
            db.scalar = AsyncMock(side_effect=[None, grant])
            self.assertFalse(await messaging_allowed(db, tenant, contact, "sms", booking_id=uuid4()))
            db.scalar = AsyncMock(return_value=grant)
            self.assertFalse(await messaging_allowed(db, tenant, contact, "sms"))
