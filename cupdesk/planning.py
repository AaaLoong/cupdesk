"""A2A 方案任务与审核通知。任务完成和人工审批独立。"""

import asyncio
from uuid import UUID, uuid4
from weakref import WeakValueDictionary

from a2a.server.agent_execution import AgentExecutor
from a2a.server.context import ServerCallContext
from a2a.server.owner_resolver import resolve_user_scope
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskStore, TaskUpdater
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    Message,
    Part,
    Role,
    SendMessageRequest,
    Task,
    TaskState,
    TaskStatus,
)
from aio_pika.exceptions import AMQPException
from google.protobuf.json_format import MessageToDict, ParseDict
from google.protobuf.struct_pb2 import Value

from .agents import prepare_plan, review_event
from .rabbitmq import ReviewInbox, deliver
from .workspace import Conflict, Proposal, new_id, stamp


def part(payload):
    return Part(data=ParseDict(payload, Value()), media_type="application/json")


class SQLiteTaskStore(TaskStore):
    """持久化协议任务快照，沿用 SDK 的用户范围和分页规则。"""

    def __init__(self, store):
        self.store = store

    async def save(self, task, context):
        with self.store.transaction(write=True) as db:
            db.execute(
                """INSERT INTO tasks(owner,task_id,body) VALUES(?,?,?)
                   ON CONFLICT(owner,task_id) DO UPDATE SET body=excluded.body""",
                (resolve_user_scope(context), task.id, task.SerializeToString()),
            )

    async def get(self, task_id, context):
        with self.store.transaction() as db:
            row = db.execute(
                "SELECT body FROM tasks WHERE owner=? AND task_id=?",
                (resolve_user_scope(context), task_id),
            ).fetchone()
        return Task.FromString(row[0]) if row else None

    async def delete(self, task_id, context):
        with self.store.transaction(write=True) as db:
            db.execute(
                "DELETE FROM tasks WHERE owner=? AND task_id=?",
                (resolve_user_scope(context), task_id),
            )

    async def list(self, params, context):
        with self.store.transaction() as db:
            rows = db.execute(
                "SELECT body FROM tasks WHERE owner=?", (resolve_user_scope(context),)
            ).fetchall()
        view = InMemoryTaskStore(use_copying=False)
        for (raw,) in rows:
            await view.save(Task.FromString(raw), context)
        return await view.list(params, context)


class PlanExecutor(AgentExecutor):
    def __init__(self, workspace, url: str | None):
        self.workspace = workspace
        self.url = url
        self.lock = asyncio.Lock()
        self.inbox = ReviewInbox()

    def record(self, proposal, request_id, task_id):
        def write(state):
            for previous in state["plans"]:
                if previous["request_id"] == request_id:
                    if any(previous[k] != v for k, v in proposal.model_dump().items()):
                        raise Conflict("同一请求的内容已改变。")
                    return previous
            copy = self.workspace.find(state, "copies", "copy_id", proposal.copy_id)
            data = {**self.workspace.defaults["ads"], **proposal.model_dump()}
            if copy.get("revision"):
                data.update(
                    audience=copy["audience"],
                    channel={"store": "商品详情页", "email": "邮件推广", "search": "搜索推广"}[
                        copy["channel"]
                    ],
                )
            verdict = prepare_plan(data, copy)
            row = {
                **data,
                "plan_id": new_id("PLAN"),
                "task_id": task_id,
                "request_id": request_id,
                "status": verdict["status"],
                "created_at": stamp(),
                "delivery": "none",
            }
            if verdict["status"] == "blocked":
                row["reason"] = verdict["reason"]
            else:
                verdict.update(plan_id=row["plan_id"], event_id=new_id("EVT"))
                row["event"] = review_event(data, verdict)
                row["delivery"] = "queued" if self.url else "ready"
                row["transport"] = "RabbitMQ" if self.url else "local"
            state["plans"].insert(0, row)
            return row

        return self.workspace.update(
            write, only={"copies": proposal.copy_id}, requests={"plans": request_id}
        )

    async def dispatch(self, plan_id):
        row, _ = await self._dispatch(plan_id, scheduled=False)
        return row

    async def recover_pending(self, limit=10):
        """定时调用一次处理有限条到期通知，返回真实发送尝试次数。"""
        if not self.url or not self.workspace.store or limit <= 0:
            return 0
        count = 0
        for plan_id in self.workspace.store.due(limit):
            _, attempted = await self._dispatch(plan_id, scheduled=True)
            count += int(attempted)
        return count

    async def _dispatch(self, plan_id, *, scheduled):
        async with self.lock:
            store = self.workspace.store
            if store and self.url:
                row, owner = store.claim(plan_id, scheduled=scheduled)
                if not owner:
                    return row, False
            else:
                row = self.workspace.find(
                    self.workspace.snapshot("plans"), "plans", "plan_id", plan_id
                )
                if row["delivery"] not in ("queued", "retry"):
                    return row, False
                if not self.url:
                    raise Conflict("请启用 RabbitMQ 后重试通知。")
            try:
                await asyncio.wait_for(deliver(row["event"], self.url, self.inbox), timeout=15)
                status = "ready"
            except (TimeoutError, AMQPException, OSError, ValueError, RuntimeError):
                status = "retry"
            if store:
                return store.finish(plan_id, owner, status), True

            def finish(state):
                plan = self.workspace.find(state, "plans", "plan_id", plan_id)
                plan["delivery"] = status
                return plan

            return self.workspace.update(finish), True

    async def execute(self, context, event_queue):
        updater = TaskUpdater(event_queue, context.task_id, context.context_id)
        await event_queue.enqueue_event(
            Task(
                id=context.task_id,
                context_id=context.context_id,
                history=[context.message],
                status=TaskStatus(state=TaskState.TASK_STATE_SUBMITTED),
            )
        )
        await updater.start_work()
        try:
            parts = context.message.parts
            if len(parts) != 1 or not parts[0].HasField("data"):
                raise ValueError
            args = MessageToDict(parts[0].data)
            if not isinstance(args, dict):
                raise TypeError("方案参数必须是 JSON 对象。")
            amount = args.get("daily_budget")
            # A2A 的 protobuf Value 用双精度数承载 JSON 数字。
            if isinstance(amount, float) and amount.is_integer():
                args["daily_budget"] = int(amount)
            proposal = Proposal.model_validate(args)
            request_id = str(UUID(context.message.message_id))
            row = self.record(proposal, request_id, context.task_id)
            if row["delivery"] == "queued":
                row = await self.dispatch(row["plan_id"])
        except (KeyError, ValueError, TypeError):
            await updater.reject(
                message=updater.new_agent_message([Part(text="请检查候选稿、日预算和请求编号。")])
            )
            return
        await updater.add_artifact([part(row)], name="plan")
        await updater.complete()

    async def cancel(self, context, event_queue):
        from a2a.utils.errors import TaskNotCancelableError

        raise TaskNotCancelableError()


class Planner:
    def __init__(self, workspace, base_url, url=None):
        self.executor = PlanExecutor(workspace, url)
        self.submit_locks = WeakValueDictionary()
        self.card = AgentCard(
            name="Cupdesk 方案审核",
            description="核对候选稿与日预算，生成审核请求或超限判定。",
            version="1.0.0",
            capabilities=AgentCapabilities(),
            supported_interfaces=[
                AgentInterface(
                    url=base_url + "/a2a", protocol_binding="JSONRPC", protocol_version="1.0"
                )
            ],
            default_input_modes=["application/json"],
            default_output_modes=["application/json"],
            skills=[
                AgentSkill(
                    id="prepare_plan",
                    name="预算核验",
                    tags=["ads"],
                    description="提交 copy_id 与 daily_budget，使用 UUID 标识请求。",
                )
            ],
        )
        task_store = SQLiteTaskStore(workspace.store) if workspace.store else InMemoryTaskStore()
        self.handler = DefaultRequestHandler(
            agent_executor=self.executor, task_store=task_store, agent_card=self.card
        )

    def routes(self):
        return create_agent_card_routes(self.card) + create_jsonrpc_routes(self.handler, "/a2a")

    async def submit(self, proposal: Proposal, request_id: UUID | None):
        store = self.executor.workspace.store
        if not request_id or not store:
            return await self._submit(proposal, request_id)
        # 同一进程中的重试复用原协议任务。跨进程由 record() 的数据库事务兜底。
        async with self.submit_locks.setdefault(request_id, asyncio.Lock()):
            old = store.by_request("plans", str(request_id))
            if old:
                if any(old[k] != v for k, v in proposal.model_dump().items()):
                    raise Conflict("同一请求的内容已改变。")
                if old["delivery"] == "queued" and self.executor.url:
                    return await self.executor.dispatch(old["plan_id"])
                return old
            return await self._submit(proposal, request_id)

    async def _submit(self, proposal, request_id):
        message = Message(
            message_id=str(request_id or uuid4()),
            role=Role.ROLE_USER,
            parts=[part(proposal.model_dump())],
        )
        task = await self.handler.on_message_send(
            SendMessageRequest(message=message), ServerCallContext()
        )
        if task.status.state != TaskState.TASK_STATE_COMPLETED:
            raise Conflict("任务未受理，请核对候选稿与请求编号。")
        return MessageToDict(task.artifacts[0].parts[0].data)
