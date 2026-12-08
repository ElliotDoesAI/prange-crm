import hashlib
import hmac
import ipaddress
import os
import socket
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from src.core.database import get_db_public
from src.core.config import settings
from src.routes import public_checkout, unsubscribe
from src.services import automation_actions, url_guard, webhook_delivery


class PublicBoundary(unittest.IsolatedAsyncioTestCase):
    async def test_signs_exact_body_without_platform_credentials(self):
        key, platform = os.urandom(32).hex(), os.urandom(32).hex()
        send = AsyncMock(return_value=httpx.Response(200))
        with (patch.object(settings, "bridge_crm_shared_secret", platform),
              patch.object(webhook_delivery, "signing_key", new=AsyncMock(return_value=key)),
              patch.object(webhook_delivery, "safe_request", send),
              patch.object(automation_actions, "record", new=AsyncMock()),
              patch.object(automation_actions, "_receipt_open", new=AsyncMock()),
              patch.object(automation_actions, "_receipt_stamp", new=AsyncMock())):
            status = await automation_actions.act_webhook(None, tenant=SimpleNamespace(org_id=1, location_id="fixture"),
                                                        contact=None, url="https://example.com/hook")
        self.assertEqual(status, "sent")
        args = send.await_args.kwargs
        expected = hmac.new(key.encode(), args["content"], hashlib.sha256).hexdigest()
        self.assertTrue(args["headers"] == {"Content-Type": "application/json", "X-CRM-Signature": expected})
        self.assertTrue(all(v not in str(args) for v in (platform, key)))

    async def test_pins_addresses_for_each_redirect(self):
        real_client = httpx.AsyncClient
        seen = []
        ips = [str(ipaddress.IPv4Address(i)) for i in (0x08080404, 0x08080808)]
        def resolver(host, *args):
            return [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ips[len(seen)], 443))]
        def handle(request):
            seen.append((request.url.host, request.headers["host"], request.extensions["sni_hostname"]))
            return httpx.Response(302, headers={"location": "https://other.example.com/article"}) if len(seen) == 1 else httpx.Response(200, text="article")
        with (patch.object(url_guard.socket, "getaddrinfo", side_effect=resolver) as lookup,
              patch.object(url_guard.httpx, "AsyncClient", side_effect=lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))):
            res = await url_guard.safe_get("https://example.com/article")
        self.assertEqual(res.text, "article")
        self.assertEqual(lookup.call_count, 2)
        self.assertEqual(seen, [(ips[0], "example.com", "example.com"), (ips[1], "other.example.com", "other.example.com")])

    async def test_refuses_invalid_redirect_before_connection(self):
        real_client = httpx.AsyncClient
        addresses = [str(ipaddress.IPv4Address(i)) for i in (0x08080404, 1)]
        transport = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": "/moved"}))
        with (patch.object(url_guard.socket, "getaddrinfo", side_effect=[
                  [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443))] for ip in addresses]),
              patch.object(url_guard.httpx, "AsyncClient", side_effect=lambda **kwargs: real_client(transport=transport, **kwargs)) as clients,
              self.assertRaises(url_guard.UnsafeUrlError)):
            await url_guard.safe_get("https://example.com/article")
        self.assertEqual(clients.call_count, 1)

    async def test_unsubscribe_escapes_both_values(self):
        service = SimpleNamespace(apply=AsyncMock(return_value=("a&b@example.com", "<b>Example</b>")))
        with patch.object(unsubscribe, "unsubscribe_app", return_value=service):
            res = await unsubscribe.unsubscribe("fixture", None)
        self.assertIn(b"&lt;b&gt;Example&lt;/b&gt;", res.body)
        self.assertIn(b"a&amp;b@example.com", res.body)

    async def test_checkout_uses_body_credentials(self):
        app = FastAPI()
        app.include_router(public_checkout.router)
        app.dependency_overrides[get_db_public] = lambda: None
        complete = AsyncMock(return_value={"ok": True})
        headers = {"Authorization": "Bearer " + os.urandom(16).hex()}
        body = {"email": "test@example.com", "payment_method_id": "fixture"}
        with patch.object(public_checkout, "public_checkout_app", return_value=SimpleNamespace(complete=complete)):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://example.com") as client:
                missing = await client.post("/public/checkout/link/complete", json=body, headers=headers)
                self.assertEqual(missing.status_code, 422)
                complete.assert_not_awaited()
                body["password"] = os.urandom(16).hex()
                res = await client.post("/public/checkout/link/complete", json=body, headers=headers)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(complete.await_args.kwargs["password"] == body["password"])
        self.assertNotIn("authed_user", complete.await_args.kwargs)
