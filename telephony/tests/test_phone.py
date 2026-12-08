"""Exercise the phone service with signed synthetic events and an in-memory provider."""

import base64
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from src import app as service


class PhoneTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.key = Ed25519PrivateKey.generate()
        pub = self.key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        env = {
            "PHONE_DATABASE": str(Path(self.temp.name) / "phone.sqlite3"),
            "TELNYX_PUBLIC_KEY": base64.b64encode(pub).decode(),
            "TELNYX_MESSAGING_PROFILE_ID": "example-profile",
            "TELNYX_CONNECTION_ID": "example-connection",
            "INBOUND_STAFF_NUMBER": "", "INBOUND_ASSISTANT_ID": "",
        }
        self.enterContext(patch.dict(os.environ, env))
        self.provider = self.enterContext(patch.object(service.provider, "request", new_callable=AsyncMock))
        service.app.dependency_overrides[service.member] = lambda: {
            "user_id": "staff-fixture", "phone_role": "admin", "phone_callback": "+12025550102",
        }
        self.addCleanup(service.app.dependency_overrides.clear)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=service.app), base_url="https://example.com")
        self.addAsyncCleanup(self.client.aclose)

    async def event(self, kind, payload, event_id=None):
        raw = json.dumps({"data": {"id": event_id or uuid4().hex, "event_type": kind, "payload": payload}}).encode()
        ts = str(int(time.time()))
        headers = {"telnyx-timestamp": ts, "telnyx-signature-ed25519": base64.b64encode(
            self.key.sign(ts.encode() + b"|" + raw)).decode()}
        response = await self.client.post("/webhooks/provider", content=raw, headers=headers)
        self.assertEqual(response.status_code, 200)

    async def incoming(self, body, event_id=None):
        await self.event("message.received", {
            "messaging_profile_id": "example-profile", "from": {"phone_number": "+12025550100"},
            "to": [{"phone_number": "+12025550101"}], "text": body,
        }, event_id)

    async def voice(self, kind, **data):
        await self.event("call." + kind, {
            "connection_id": "example-connection", "call_control_id": "inbound-leg", **data,
        })

    async def test_reply_and_opt_out(self):
        self.assertEqual((await self.client.post("/webhooks/provider", content=b"{}")).status_code, 403)
        event_id = uuid4().hex
        await self.incoming("Can you help?", event_id)
        await self.incoming("Can you help?", event_id)
        rows = (await self.client.get("/conversations")).json()["conversations"]
        self.assertEqual(len(rows), 1)
        path = "/conversations/" + rows[0]["id"] + "/messages"
        self.assertEqual(len((await self.client.get(path)).json()), 1)
        self.provider.return_value = {"id": uuid4().hex}
        self.assertEqual((await self.client.post(path, json={"body": "Yes."})).status_code, 200)
        self.assertEqual(self.provider.await_args.kwargs["body"]["to"], "+12025550100")
        event = uuid4().hex
        await self.incoming("STOP", event)
        self.assertIn("opted out", self.provider.await_args.kwargs["body"]["text"])
        await self.incoming("STOP", event)
        self.assertEqual((await self.client.post(path, json={"body": "Another reply"})).status_code, 409)
        self.assertEqual(self.provider.await_count, 2)
        with patch.dict(os.environ, {"APP_NAME": "Example workspace"}):
            for keyword in ("HELP", "INFO"):
                await self.incoming(keyword)
                text = self.provider.await_args.kwargs["body"]["text"]
                self.assertIn("Example workspace", text)
                self.assertIn("STOP", text)
        self.assertEqual(self.provider.await_count, 4)
        self.assertEqual((await self.client.post(path, json={"body": "Still blocked"})).status_code, 409)
        await self.incoming("START")
        self.assertEqual((await self.client.post(path, json={"body": "Reply"})).status_code, 200)

    async def test_manual_bridge(self):
        await self.incoming("Please call me")
        thread = (await self.client.get("/conversations")).json()["conversations"][0]["id"]
        path = f"/conversations/{thread}"
        self.assertEqual((await self.client.post(path + "/bridge")).status_code, 409)
        invalid = await self.client.post(path + "/call-consent", json={"granted": True, "method": "other"})
        self.assertEqual(invalid.status_code, 422)
        decision = await self.client.post(path + "/call-consent", json={"granted": True, "method": "In person"})
        self.assertEqual(decision.status_code, 200)
        with service.database() as db:
            row = db.execute("SELECT actor, method FROM call_consent WHERE thread=?", (thread,)).fetchone()
        self.assertEqual(tuple(row), ("staff-fixture", "In person"))
        self.assertEqual((await self.client.post(path + "/bridge")).status_code, 200)
        leg = self.provider.await_args.kwargs["body"]
        self.assertEqual(leg["to"], "+12025550102")
        await self.voice("answered", client_state=leg["client_state"])
        self.assertEqual(self.provider.await_args.kwargs["body"]["to"], "+12025550100")
        self.assertTrue(self.provider.await_args.args[1].endswith("/transfer"))

    async def test_withdrawal_before_staff_answer_blocks_transfer(self):
        await self.incoming("Example")
        thread = (await self.client.get("/conversations")).json()["conversations"][0]["id"]
        path = f"/conversations/{thread}"
        await self.client.post(path + "/call-consent", json={"granted": True, "method": "In person"})
        self.assertEqual((await self.client.post(path + "/bridge")).status_code, 200)
        marker = self.provider.await_args.kwargs["body"]["client_state"]
        await self.client.post(path + "/call-consent", json={"granted": False, "method": "In person"})
        await self.voice("answered", client_state=marker)
        self.assertTrue(self.provider.await_args.args[1].endswith("/hangup"))

    async def test_inbound_voicemail(self):
        await self.voice("initiated", direction="incoming", **{"from": "+12025550100", "to": "+12025550101"})
        await self.voice("answered")
        self.assertTrue(self.provider.await_args.args[1].endswith("/speak"))
        await self.voice("speak.ended")
        self.assertTrue(self.provider.await_args.args[1].endswith("/transcription_start"))
        await self.voice("hangup")
        await self.voice("transcription", transcription_data={"is_final": True, "transcript": "Test voicemail"})
        rows = (await self.client.get("/conversations")).json()["conversations"]
        history = (await self.client.get("/conversations/" + rows[0]["id"] + "/messages")).json()
        self.assertEqual(history[0]["kind"], "voicemail")
        response = await self.client.post("/conversations/" + rows[0]["id"] + "/messages", json={"body": "Test"})
        self.assertEqual(response.status_code, 409)

    async def test_staff_fallback_to_assistant(self):
        with patch.dict(os.environ, {"INBOUND_STAFF_NUMBER": "+12025550102", "INBOUND_ASSISTANT_ID": "example"}):
            await self.voice("initiated", direction="incoming", **{"from": "+12025550100", "to": "+12025550101"})
            await self.voice("answered")
            leg = self.provider.await_args.kwargs["body"]
            self.assertEqual(leg["to"], "+12025550102")
            await self.voice("hangup", call_control_id="staff-leg", client_state=leg["client_state"])
            self.assertTrue(self.provider.await_args.args[1].endswith("/speak"))
            self.assertIn("automated assistant", self.provider.await_args.kwargs["body"]["payload"])
            await self.voice("speak.ended")
            self.assertTrue(self.provider.await_args.args[1].endswith("/ai_assistant_start"))

    async def test_empty_disclosure_uses_voicemail(self):
        with patch.dict(os.environ, {"INBOUND_ASSISTANT_ID": "example", "INBOUND_ASSISTANT_DISCLOSURE": ""}):
            await self.voice("initiated", direction="incoming", **{"from": "+12025550100", "to": "+12025550101"})
            await self.voice("answered")
            await self.voice("speak.ended")
            self.assertTrue(self.provider.await_args.args[1].endswith("/transcription_start"))
            self.assertFalse(any(call.args[1].endswith("/ai_assistant_start") for call in self.provider.await_args_list))

    async def test_number_management(self):
        self.provider.return_value = []
        self.assertEqual((await self.client.get("/numbers/search?area_code=202")).status_code, 200)
        self.assertEqual(self.provider.await_args.args, ("GET", "available_phone_numbers"))
        self.provider.return_value = {"id": "example"}
        self.assertEqual((await self.client.post("/numbers", json={"phone_number": "+12025550101"})).status_code, 200)
        self.assertEqual(self.provider.await_args.args, ("POST", "number_orders"))
        self.assertEqual((await self.client.delete("/numbers/example")).status_code, 200)
        self.assertEqual(self.provider.await_args.args, ("DELETE", "phone_numbers/example"))
        service.app.dependency_overrides[service.member] = lambda: {"phone_role": "member"}
        self.assertEqual((await self.client.delete("/numbers/example")).status_code, 403)
        service.app.dependency_overrides.clear()
        self.assertEqual((await self.client.get("/conversations")).status_code, 401)
