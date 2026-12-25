"""统一运营对话。条件边负责分派，defer 汇合不同长度的业务分支。"""

import asyncio
import logging
import operator
import re
from typing import Annotated, TypedDict
from uuid import UUID, uuid4

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from openai import OpenAIError
from pydantic import Field

from .intents import ORDER, classify, interpret
from .operations import TERMS, CopyRequest, Operations
from .planning import Planner
from .workspace import Conflict, Form, Proposal, stamp

logger = logging.getLogger(__name__)
NAMES = {"content": "内容创作", "support": "客户服务", "ads": "广告投放", "analytics": "数据分析"}
HINT = "我可以校对德语商品文案、回复顾客、核对广告预算，或比较两周转化。可以一次安排多项任务。"


class ChatInput(Form):
    message: str = Field(min_length=1, max_length=600)
    conversation_id: UUID | None = None


class Turn(TypedDict, total=False):
    message: str
    key: str
    previous: dict
    route: dict
    results: Annotated[list[dict], operator.add]
    summary: str
    context: dict


def result(agent, status, brief, text, ref=None, **extra):
    return {"agent": agent, "status": status, "brief": brief, "text": text, "ref": ref, **extra}


def percentage(n):
    return "不可计算" if n is None else f"{n:.2f}".rstrip("0").rstrip(".") + "%"


def dispatch(state: Turn):
    agents = state["route"]["agents"]
    # 组合任务中的投放由内容节点触发，严禁抢先读取旧稿。
    return [a for a in agents if a != "ads" or "content" not in agents] or ["aggregate"]


def after_content(state: Turn):
    return "ads" if "ads" in state["route"]["agents"] else "aggregate"


def aggregate(state: Turn):
    rows = sorted(state.get("results", []), key=lambda r: ORDER.index(r["agent"]))
    context = {}
    previous = state["previous"]
    if previous.get("copy_id") and "content" not in state["route"]["agents"]:
        context["copy_id"] = previous["copy_id"]
    for row in rows:
        if row.get("copy_id"):
            context["copy_id"] = row["copy_id"]
        if row["agent"] == "ads":
            if row.get("reset_copy"):
                context.pop("copy_id", None)
            if row["status"] == "clarify":
                context.update(waiting=True, budget=state["route"]["budget"])
            if row["status"] in ("pending_review", "blocked"):
                context["plan"] = True
        if row["agent"] == "support":
            context["topic"] = "support"
            context["fact_ids"] = row.get("facts", [])
            if row.get("order_id"):
                context["order_id"] = row["order_id"]
    return {
        "summary": "。".join(r["brief"] for r in rows) + "。" if rows else HINT,
        "context": context,
    }


class Router:
    def __init__(self, operations: Operations, planner: Planner, model: str | None = None):
        self.ops = operations
        self.workspace = operations.workspace
        self.planner = planner
        self.model = model
        self.lock = asyncio.Lock()
        graph = StateGraph(Turn)
        graph.add_node("router", self.route)
        for agent in ORDER:
            graph.add_node(agent, self.branch(agent))
        graph.add_node("aggregate", aggregate, defer=True)
        graph.add_edge(START, "router")
        graph.add_conditional_edges("router", dispatch, [*ORDER, "aggregate"])
        graph.add_conditional_edges("content", after_content, ["ads", "aggregate"])
        for name in ("support", "ads", "analytics"):
            graph.add_edge(name, "aggregate")
        graph.add_edge("aggregate", END)
        self.graph = graph.compile()

    async def route(self, state: Turn):
        store = self.workspace.store
        if store:
            saved = store.chat_route(state["key"])
            if saved:
                return {"route": saved}
        predicted = []
        source = "local"
        if self.model:
            try:
                predicted = await asyncio.to_thread(classify, self.model, state["message"])
                source = "openai"
            except (OpenAIError, ValueError, TimeoutError):
                source = "local_fallback"
        decision = interpret(state["message"], state["previous"], predicted)
        if getattr(self.workspace, "merch", None):
            text = state["message"]
            match = re.search(
                r"(?:订单(?:编号|号)?|单号|#|Bestellung)\s*[：:#]?\s*([A-Z0-9][A-Z0-9._-]{1,63})",
                text,
                re.IGNORECASE,
            )
            order = match[1].upper() if match else None
            if not order and re.search(r"这笔|这单|那单|它的物流|怎么退|能退吗", text):
                order = state["previous"].get("order_id")
            if order:
                decision.update(agents=["support"], question=text, order_id=order)
            elif re.search(
                r"销售额|退款额|毛利|营收|净销售|ROAS|销售情况|经营复盘|广告消耗",
                text,
                re.IGNORECASE,
            ):
                decision["actual"] = True
                if "analytics" not in decision["agents"]:
                    decision["agents"].append("analytics")
            elif not decision["agents"] and self.workspace.merch.question(
                self.workspace.catalog["product"]["sku"], text
            ):
                decision.update(agents=["support"], question=text)
        decision["source"] = source
        return {"route": store.chat_route(state["key"], decision) if store else decision}

    def branch(self, name):
        handler = getattr(self, name)

        async def execute(state: Turn):
            try:
                output = await handler(state)
            except (
                ValueError,
                KeyError,
                OpenAIError,
                OSError,
                TimeoutError,
                RuntimeError,
                ExceptionGroup,
            ) as exc:
                logger.warning("Agent %s: %s", name, type(exc).__name__)
                output = result(
                    name,
                    "error",
                    NAMES[name] + "未完成",
                    "本次处理未能确认结果。请检查业务页中的记录和服务配置后重试。",
                )
            return {"results": [output]}

        return execute

    async def content(self, state: Turn):
        text = state["message"]
        if state["route"]["read_copy"]:
            rows = self.workspace.snapshot("copies")["copies"]
            if not rows:
                return result(
                    "content", "info", "还没有已保存的候选稿", "发送“写一版德语商品文案”即可创建。"
                )
            row = rows[0]
            return result(
                "content",
                "candidate",
                "已找到最新候选稿",
                row["title_de"] + "\n" + row["description_de"],
                row["copy_id"],
                copy_id=row["copy_id"],
                facts=row["fact_ids"],
            )
        source = self.workspace.defaults["content"]["original_de"]
        # 显式引用的稿件优先。预算和其他任务不作为文案发往模型。
        quotes = re.findall(r'[“「"]([^”」"]+)[”」"]', text)
        for clause in quotes or re.split(r"[\n，；。]", text):
            if re.search(r"spül|spuel|reinig|wasch", clause.casefold()):
                source = clause.strip()
                break
        if (
            quotes
            and source not in quotes
            and not any(TERMS["FACT-CARE"].search(v.casefold()) for v in quotes)
        ):
            return result(
                "content",
                "clarify",
                "需要清洗说明原稿",
                "当前商品支持校对杯身与杯盖的德语清洗说明，请提供相关原文。",
            )
        tone = "compact" if state["route"]["compact"] else "standard"
        catalog = getattr(self.workspace, "merch", None)
        sku = self.workspace.catalog["product"]["sku"]
        profile = catalog.profile(sku) if catalog else None
        if (
            profile
            and profile["revision"]
            and not quotes
            and not re.search(r"校对|spül|spuel|reinig|wasch", text, re.IGNORECASE)
        ):
            from .merch import Brief

            channel = "email" if "邮件" in text else "search" if "广告" in text else "store"
            selected = [
                f for f in profile["facts"] if any(w in text.casefold() for w in f["terms"])
            ]
            brief = Brief(
                channel=channel,
                tone=tone,
                revision=profile["revision"],
                fact_ids=[f["id"] for f in (selected or profile["facts"])[:6]],
            )
            row = catalog.creative(sku, brief, "运营助手", "chat:" + state["key"])
        else:
            row = await self.ops.revise(
                CopyRequest(original_de=source, tone=tone), request_id=state["key"]
            )
        return result(
            "content",
            "candidate",
            "已保存德语候选稿",
            row["title_de"] + "\n" + row["description_de"],
            row["copy_id"],
            copy_id=row["copy_id"],
            facts=row["fact_ids"],
        )

    async def support(self, state: Turn):
        q = state["route"]["question"]
        if state["previous"].get("fact_ids") == ["FACT-CARE"] and re.fullmatch(
            r"(那|那么)?(杯盖|杯身|盖子)(呢|怎么处理)?[?？]?", q
        ):
            q = q.rstrip("?？") + "（清洗方式）"
        row = await self.ops.ask(
            q, request_id=state["key"], order_id=state["route"].get("order_id")
        )
        draft = row["status"] == "draft"
        return result(
            "support",
            row["status"],
            "已拟好德语答复" if draft else "顾客问题需人工核实",
            (row["answer_de"] + "\n" if draft else "") + row["explanation"],
            row["ticket_id"],
            facts=row["fact_ids"],
            retrieval=row["retrieval"],
            order_id=row.get("order_id"),
        )

    async def ads(self, state: Turn):
        route = state["route"]
        snapshot = self.workspace.snapshot("copies" if route["create"] else "plans")
        limit = self.workspace.defaults["ads"]["daily_limit"]
        if not route["create"]:
            pending = sum(p["status"] == "pending_review" for p in snapshot["plans"])
            advice = (
                "请在广告投放页核对原稿并手动审核。对话不会批准或投递广告。"
                if route["manual"]
                else "超出上限的方案会被拦截，预算内仍需人工审核。"
            )
            return result(
                "ads",
                "info",
                f"日预算上限为 {limit} 欧元",
                f"当前有 {pending} 份待审核方案。" + advice,
            )
        if "content" in route["agents"]:
            draft = next(r for r in state["results"] if r["agent"] == "content")
            copy_id = draft.get("copy_id")
            if not copy_id:
                return result(
                    "ads", "skipped", "未提交广告方案", "本轮未生成可用素材，未沿用其他版本。"
                )
        else:
            copy_id = route["copy_id"] or state["previous"].get("copy_id")
            if route["latest"] and snapshot["copies"] and not route["copy_id"]:
                copy_id = snapshot["copies"][0]["copy_id"]
        if route["ambiguous"] or (
            copy_id and not any(c["copy_id"] == copy_id for c in snapshot["copies"])
        ):
            return result(
                "ads",
                "clarify",
                "需要确认素材",
                "请提供一个已保存的 COPY 编号，或明确指定使用最新稿。",
                reset_copy=True,
            )
        if route["invalid_budget"]:
            return result(
                "ads",
                "clarify",
                "需要确认日预算",
                "请给出一个明确的正整数欧元日预算，例如 35 欧元。",
                copy_id=copy_id,
            )
        amount = route["budget"]
        if not copy_id:
            prompt = "请先回复「生成一版德语文案」，我会用新稿继续处理。"
            if snapshot["copies"]:
                prompt = "可以回复「使用最新稿」或提供 COPY 编号，也可以先让我生成一版德语文案。"
            return result("ads", "clarify", "需要指定候选稿", prompt)
        if amount is None:
            return result(
                "ads",
                "clarify",
                "还需补充日预算",
                f"已选 {copy_id}。请补充每日预算，例如 35 欧元。",
                copy_id=copy_id,
            )
        row = await self.planner.submit(
            Proposal(copy_id=copy_id, daily_budget=amount), UUID(state["key"])
        )
        blocked = row["status"] == "blocked"
        if blocked:
            brief = f"{amount} 欧元方案已拦截"
            detail = row["reason"]
        else:
            ready = row["delivery"] == "ready"
            brief = f"{amount} 欧元方案待审核" if ready else "方案已保存，通知待重试"
            detail = (
                "请在广告投放页完成人工审核。"
                if ready
                else "请检查消息服务，在方案详情中重试通知。"
            )
        return result(
            "ads",
            row["status"],
            brief,
            f"素材 {copy_id} · 日预算 €{amount} · 上限 €{limit}\n" + detail,
            row["plan_id"],
            copy_id=copy_id,
        )

    async def analytics(self, state: Turn):
        if state["route"].get("actual"):
            from .commerce import operating_window, performance

            sku = self.workspace.catalog["product"]["sku"]
            data = performance(
                self.workspace.merch.accounts, sku, *operating_window(state["message"])
            )
            m = data["summary"]
            roas = m["roas"] if m["roas"] is not None else "缺少消耗"
            margin = (
                f"€{m['margin_cents'] / 100:.2f}" if m["margin_cents"] is not None else "缺成本"
            )
            return result(
                "analytics",
                "report",
                f"{sku} · 净销售额 €{m['net_cents'] / 100:.2f}",
                f"{data['start']} 至 {data['end']} · {m['orders']} 笔付款订单\n"
                f"销售 €{m['gross_cents'] / 100:.2f}，已退 €{m['refund_cents'] / 100:.2f}，"
                f"广告消耗 €{m['spend_cents'] / 100:.2f}，ROAS {roas}，估算贡献 {margin}。",
                actual=True,
            )
        report = self.workspace.metrics()
        if report["source"] == "empty":
            return result(
                "analytics",
                "clarify",
                "等待录入周报",
                "此商品还没有报表。请先在数据分析页录入两周数据。",
            )
        a, b = report["weeks"]
        status = "示例数据" if report["source"] == "example" else "已保存周报"
        change = report["cvr_pp"]
        trend = (
            "转化率变化不可计算"
            if change is None
            else "转化率持平"
            if change == 0
            else f"转化率{'下降' if change < 0 else '上升'} {abs(change):g} 个百分点"
        )
        if (
            report["click_change"] is not None
            and report["click_change"] > 0
            and not report["order_change"]
            and change is not None
            and change < 0
        ):
            trend += "，点击增长被抵消，订单持平"
        lines = [f"{status} · {a['start']} 至 {b['end']}"]
        for label, week in zip(("前期", "本期"), (a, b)):
            lines.append(
                f"{label}　{week['clicks']} 次点击 · {week['attributed_orders']} 笔归因订单 · {percentage(week['cvr'])}"
            )
        return result("analytics", "report", trend, "\n".join(lines))

    def threads(self):
        return self.workspace.snapshot("conversations").get("conversations", [])

    def start_chat(self, body, token):
        supplied_id = str(body.conversation_id) if body.conversation_id else None
        if self.workspace.store:
            return self.workspace.store.start_chat(token, supplied_id, body.message)
        sessions = self.threads()
        for session in sessions:
            for old in session["turns"]:
                if old["id"] == token:
                    if body.message != old["message"] or (
                        supplied_id and supplied_id != session["id"]
                    ):
                        raise Conflict("该请求编号已用于其他消息。")
                    return session["id"], None, old
        thread = next((s for s in sessions if s["id"] == supplied_id), None)
        if supplied_id and thread is None:
            raise KeyError("会话不存在")
        prior = thread["turns"][-1]["context"] if thread else {}
        return supplied_id or str(uuid4()), prior, None

    async def send(self, body: ChatInput, key: UUID | None):
        token = str(key or uuid4())
        async with self.lock:
            thread_id, prior, old = self.start_chat(body, token)
            if old:
                return {"conversation_id": thread_id, "turn": old}
            with tracing_context(enabled=False):
                output = await self.graph.ainvoke(
                    {"message": body.message, "previous": prior, "key": token}
                )
            turn = {
                "id": token,
                "message": body.message,
                "created_at": stamp(),
                "source": output["route"]["source"],
                "agents": output["route"]["agents"],
                "results": sorted(output.get("results", []), key=lambda r: ORDER.index(r["agent"])),
                "summary": output["summary"],
                "context": output["context"],
            }

            def save(data):
                rows = data.setdefault("conversations", [])
                session = next((s for s in rows if s["id"] == thread_id), None)
                if session is None:
                    session = {
                        "id": thread_id,
                        "title": body.message[:30] + ("…" if len(body.message) > 30 else ""),
                        "turns": [],
                    }
                else:
                    for old in session["turns"]:
                        if old["id"] == token:
                            return {"conversation_id": thread_id, "turn": old}
                    rows.remove(session)
                session["turns"].append(turn)
                rows.insert(0, session)
                return {"conversation_id": thread_id, "turn": turn}

            return self.workspace.update(save, only={"conversations": thread_id})
