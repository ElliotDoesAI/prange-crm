import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4
from sqlalchemy import select
from src.core.config import settings
from src.core.models.agent_governance import AgentActionLog, AgentProposal
from src.services import agent_governance as engine
from src.services._errors import Conflict, Forbidden
from src.services.work_control._agent_governance import AgentGovernance

CHAT = "src.services.team_chat"


class AgentOptionalChat(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.org = uuid4()
        self.user = uuid4()
        self.rows = []
        self.db = MagicMock(
            flush=AsyncMock(), refresh=AsyncMock(), execute=AsyncMock(side_effect=self.query)
        )
        self.db.add.side_effect = self.add_row
        self.workflow = AgentGovernance(
            SimpleNamespace(
                db=self.db,
                organization_id=self.org,
                viewer=SimpleNamespace(role="admin", restricts_assigned_data=False),
                select=lambda model: select(model).where(model.org_id == self.org),
            )
        )

    def add_row(self, row):
        row.id = uuid4()
        self.rows.append(row)

    @property
    def logs(self):
        return [row for row in self.rows if isinstance(row, AgentActionLog)]

    async def query(self, stmt, params=None):
        sql = str(stmt)
        res = MagicMock()
        if "FROM crm.agent_action_log" in sql:
            res.scalar.return_value = self.logs[-1].hash if self.logs else None
        elif "pg_advisory_xact_lock" in sql:
            self.assertEqual(params["key"], f"crm.agent_action_log:{self.org}")
        elif "SELECT settings FROM" in sql:
            self.assertEqual(params["o"], str(self.org))
            res.scalar.return_value = {"agent_proposal_spend_limit": 10}
        elif "SELECT payload, provenance" in sql:
            self.assertEqual(params["o"], str(self.org))
            res.all.return_value = [({"spend_amount": 4}, {})]
        elif "FROM crm.agent_proposals" in sql:
            res.scalar_one_or_none.return_value = next(
                (r for r in self.rows if isinstance(r, AgentProposal))
            )
        else:
            self.fail(f"unexpected SQL: {sql}")
        return res

    async def create(self, amount=6):
        return await engine.create_proposal(
            self.db,
            org_id=self.org,
            agent="agent:example",
            kind="lead_action",
            title="Wait",
            summary="Test",
            payload={"action": "wait", "spend_amount": amount},
        )

    async def decide(self, approve):
        with patch.dict(sys.modules, {CHAT: None}):
            row = await self.create()
            self.assertEqual(row.log_id, self.logs[0].id)
            self.assertIsNone(row.team_message_id)
            row.team_channel, row.team_message_id = ("old", uuid4())
            if approve:
                result = await self.workflow.approve(
                    row.id, user_id=self.user, email=None, version=1
                )
                self.assertTrue(result["result"]["dry_run"])
            else:
                await self.workflow.reject(
                    row.id, user_id=self.user, email=None, reason="not needed"
                )
                self.assertEqual(row.applied_result, {"reject_reason": "not needed"})
            with self.assertRaises(Conflict):
                await self.workflow.reject(row.id, user_id=self.user, email=None, reason=None)
        self.assertEqual(row.version, 2)
        self.assertEqual(row.status, "applied" if approve else "rejected")
        start, end = self.logs
        self.assertEqual((start.org_id, end.org_id), (self.org, self.org))
        self.assertEqual(start.status, "proposed")
        self.assertEqual(end.status, row.status)
        self.assertEqual(end.actor, f"user:{self.user}")
        self.assertEqual(end.approval["by"], row.decided_by)
        self.assertEqual(end.prev_hash, start.hash)
        self.db.begin_nested.assert_not_called()
        self.assertFalse(
            any(("crm.team_" in str(c.args[0]) for c in self.db.execute.await_args_list))
        )

    async def test_approval_at_limit_records_actor_and_chain(self):
        await self.decide(True)

    async def test_rejection_records_reason_and_chain(self):
        await self.decide(False)

    async def test_over_limit_stays_pending(self):
        row = await self.create(amount=7)
        with self.assertRaisesRegex(Forbidden, "spend cap exceeded"):
            await self.workflow.approve(row.id, user_id=self.user, email=None)
        self.assertEqual(row.status, "pending")
        self.assertEqual([r.status for r in self.logs], ["proposed"])

    async def test_brief_and_both_escalations_skip_chat_not_events(self):
        from src.services import agent_brief, agent_producers, agent_runtime

        chat = MagicMock(post_message=AsyncMock())
        result = MagicMock()
        goal = dict(
            id=uuid4(),
            org_id=self.org,
            contact_id=None,
            goal="sample",
            status="active",
            step=agent_runtime.MAX_STEPS,
            state={},
            deadline=None,
        )
        result.mappings.return_value.first.return_value = goal
        db = MagicMock(execute=AsyncMock(return_value=result), flush=AsyncMock())
        with (
            patch.dict(sys.modules, {CHAT: chat}),
            patch.object(agent_runtime, "emit_event", new_callable=AsyncMock) as runtime_event,
            patch.object(agent_producers, "emit_event", new_callable=AsyncMock) as producer_event,
            patch.object(agent_brief, "_default_assignee", new=AsyncMock(return_value=None)),
            patch.object(agent_brief, "_hot_unclaimed", new=AsyncMock(return_value=[])),
            patch.object(agent_brief, "_cold_deals", new=AsyncMock(return_value=[])),
        ):
            self.assertFalse((await agent_brief.operator_brief(db, self.org))["posted"])
            status = await agent_runtime.run_goal_step(db, goal["id"])
            self.assertEqual(status["status"], "escalated")
            await agent_producers._terminal_goal(db, goal, status="escalated", reason="sample")
        for emit in (runtime_event, producer_event):
            emit.assert_awaited_once()
            self.assertEqual(emit.await_args.args[1:3], (self.org, "goal_escalated"))
        chat.post_message.assert_not_awaited()

    async def test_enabled_posts_card_and_reply_in_savepoints(self):
        chat = MagicMock(ensure_channel=AsyncMock(), post_message=AsyncMock())
        root = uuid4()
        chat.post_message.return_value.id = root
        with (
            patch.object(settings, "agent_team_chat_enabled", True),
            patch.dict(sys.modules, {CHAT: chat}),
        ):
            row = await self.create()
            self.assertEqual(row.team_message_id, root)
            await self.workflow.reject(row.id, user_id=self.user, email=None, reason=None)
        chat.ensure_channel.assert_awaited_once()
        self.assertEqual(chat.post_message.await_count, 2)
        self.assertEqual(chat.post_message.await_args.kwargs["thread_root_id"], root)
        self.assertEqual(self.db.begin_nested.call_count, 2)

    async def test_enabled_broken_notifier_exits_savepoint_with_error(self):
        chat = MagicMock(ensure_channel=AsyncMock(side_effect=RuntimeError("missing table")))
        with (
            patch.object(settings, "agent_team_chat_enabled", True),
            patch.dict(sys.modules, {CHAT: chat}),
        ):
            row = await self.create()
        self.assertEqual(
            self.db.begin_nested.return_value.__aexit__.await_args.args[0], RuntimeError
        )
        self.assertIsNone(row.team_message_id)
        self.assertEqual(row.log_id, self.logs[0].id)


if __name__ == "__main__":
    unittest.main(verbosity=2)
