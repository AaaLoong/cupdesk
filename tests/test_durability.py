"""业务重试必须复用相同的记录和通知编号。"""

import asyncio
import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from a2a.server.context import ServerCallContext
from a2a.types import ListTasksRequest, TaskState

from cupdesk.knowledge import SOURCE
from cupdesk.operations import Operations
from cupdesk.planning import Planner, SQLiteTaskStore
from cupdesk.router import ChatInput, Router
from cupdesk.workspace import Conflict, Proposal, Workspace


class DurabilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "workspace.db"
        self.sample = json.loads(SOURCE.read_text("utf-8"))
        self.ws = Workspace(self.path, self.sample)
        self.ws.append("copies", {"copy_id": "COPY-1", "status": "candidate"})
        self.fields = Proposal(copy_id="COPY-1", daily_budget=25)

    def planner(self, url=None):
        return Planner(Workspace(self.path, self.sample), "http://localhost", url)

    def router(self):
        planner = self.planner()
        return Router(Operations(planner.executor.workspace, None), planner)

    async def test_concurrent_plans_and_task_restart(self):
        token = str(uuid4())
        executors = [self.planner().executor for _ in range(8)]
        with ThreadPoolExecutor(4) as pool:
            plans = list(
                pool.map(lambda ex: ex.record(self.fields, token, str(uuid4())), executors)
            )
        self.assertEqual(self.ws.snapshot()["plans"], [plans[0]])
        self.assertTrue(all(row == plans[0] for row in plans))
        with self.assertRaises(Conflict):
            executors[0].record(Proposal(copy_id="COPY-1", daily_budget=30), token, "other")
        planner, key = self.planner(), uuid4()
        row, replay = await asyncio.gather(
            planner.submit(self.fields, key), planner.submit(self.fields, key)
        )
        self.assertEqual(row, replay)
        tasks = SQLiteTaskStore(Workspace(self.path, self.sample).store)
        context = ServerCallContext()
        task = await tasks.get(row["task_id"], context)
        self.assertEqual(task.status.state, TaskState.TASK_STATE_COMPLETED)
        self.assertEqual((await tasks.list(ListTasksRequest(), context)).total_size, 1)
        await tasks.delete(task.id, context)
        self.assertIsNone(await tasks.get(task.id, context))

    async def test_concurrent_chat_and_restart(self):
        command = ChatInput(message="写一份商品文案，顾客咨询杯盖怎么洗，提交日预算35欧的方案")
        token = uuid4()
        a, b = await asyncio.gather(
            self.router().send(command, token), self.router().send(command, token)
        )
        self.assertEqual(a, b)
        self.assertEqual(await self.router().send(command, token), a)
        state = self.ws.snapshot()
        self.assertEqual([len(state[k]) for k in ("copies", "tickets", "plans")], [2, 1, 1])
        self.assertEqual(state["conversations"][0]["turns"], [a["turn"]])
        with self.assertRaises(Conflict):
            await self.router().send(ChatInput(message="别的消息"), token)

    async def test_crash_after_side_effects_before_turn(self):
        command = ChatInput(message="写一份商品文案，顾客咨询杯盖怎么洗，提交日预算35欧的方案")
        token = uuid4()
        router = self.router()
        update = router.workspace.update

        def crash(change, **kwargs):
            if "conversations" in kwargs.get("only", {}):
                raise OSError("模拟退出")
            return update(change, **kwargs)

        with (
            patch.object(router.workspace, "update", side_effect=crash),
            self.assertRaises(OSError),
        ):
            await router.send(command, token)
        before = self.ws.snapshot()
        self.assertEqual([len(before[k]) for k in ("copies", "tickets", "plans")], [2, 1, 1])
        with patch("cupdesk.operations.read_facts", side_effect=RuntimeError()) as lookup:
            result = await self.router().send(command, token)
            lookup.assert_not_called()
            self.assertNotIn("error", [item["status"] for item in result["turn"]["results"]])
        after = self.ws.snapshot()
        for collection in ("copies", "tickets", "plans"):
            self.assertEqual(before[collection], after[collection])

    async def test_notification_backoff_and_lease(self):
        url = "amqp://test.invalid/"
        first = self.planner(url).executor
        second = self.planner(url).executor
        plan = first.record(self.fields, str(uuid4()), "initial")
        with patch("cupdesk.planning.deliver", side_effect=OSError) as deliver:
            self.assertEqual(await first.recover_pending(), 1)
            self.assertEqual(await second.recover_pending(), 0)
            self.assertEqual(deliver.await_args.args[0], plan["event"])
        self.assertEqual(self.ws.snapshot()["plans"][0]["delivery"], "retry")
        with self.assertRaises(Conflict):
            self.ws.decide(plan["plan_id"], "approved", "")
        with patch("cupdesk.planning.deliver", new_callable=AsyncMock) as send:
            future = time.time() + 30
            with patch("cupdesk.storage.time.time", return_value=future):
                counts = await asyncio.gather(first.recover_pending(), second.recover_pending())
            self.assertEqual(sum(counts), 1)
            await second.dispatch(plan["plan_id"])
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[0], plan["event"])
        self.assertEqual(self.ws.snapshot()["plans"][0]["delivery"], "ready")

    async def test_expired_lease_cannot_overwrite_new_delivery(self):
        plan = self.planner("amqp://test.invalid/").executor.record(
            self.fields, str(uuid4()), "initial"
        )
        pid = plan["plan_id"]
        store = self.ws.store
        _, stale = store.claim(pid, scheduled=True)
        self.assertIsNone(store.claim(pid, scheduled=False)[1])
        with patch("cupdesk.storage.time.time", return_value=time.time() + 61):
            _, active = store.claim(pid, scheduled=True)
            store.finish(pid, active, "ready")
        self.assertEqual(store.finish(pid, stale, "retry")["delivery"], "ready")
