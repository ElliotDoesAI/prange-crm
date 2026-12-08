import os
import unittest
from unittest.mock import MagicMock, patch
from src.services import automation_actions, automations, team_chat_notify


class SecurityFailurePaths(unittest.IsolatedAsyncioTestCase):
    async def test_refusal_error_stops_post(self):
        from src.services import url_guard
        with patch.object(url_guard, "_public_address", side_effect=url_guard.UnsafeUrlError), \
             patch.object(url_guard.httpx, "AsyncClient") as client:
            await automations._post("https://example.com/hook", {"event": "test"}, os.urandom(32).hex())
        client.assert_not_called()

    def assert_safe_log(self, captured, code, body):
        self.assertEqual(len(captured.records), 1)
        line = captured.output[0]
        self.assertNotIn(body, line)
        self.assertIn("type=RuntimeError", line)
        self.assertIn(f"code={code}", line)
        self.assertIsNone(captured.records[0].exc_info)

    async def test_chat_write_failure_log(self):
        body = "synthetic message sentinel"
        with (
            patch.object(team_chat_notify, "get_db_context", return_value=MagicMock()),
            patch.object(team_chat_notify, "post_message", side_effect=RuntimeError(body)) as write,
            self.assertLogs(team_chat_notify.log) as captured,
        ):
            await team_chat_notify.notify_team(text=body)
        write.assert_awaited_once()
        self.assert_safe_log(captured, "chat_write", body)


if __name__ == "__main__":
    unittest.main()
