"""本地工作台的 HTTP 入口。浏览器与协议客户端共用同一个工作区。"""

import json
import os
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from openai import OpenAIError
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .knowledge import SOURCE
from .operations import CopyRequest, Operations, Question
from .planning import Planner
from .router import ChatInput, Router
from .workspace import Conflict, Form, Proposal, Report, Workspace

ROOT = SOURCE.parents[1]
WEB = ROOT / "web"


class Reply(Form):
    answer_de: str = Field(min_length=2, max_length=1500)


class Review(Form):
    decision: Literal["approved", "rejected"]
    note: str = Field(default="", max_length=500)


def create_app(
    path: Path | None = None,
    *,
    port=8790,
    model=None,
    amqp_url=None,
    router_model=None,
    embedding_model: str = "",
    public_origin: str | None = None,
    catalog: dict | None = None,
):
    embedding_model = embedding_model.strip()
    if (model or router_model or embedding_model) and not os.getenv("OPENAI_API_KEY", "").strip():
        raise ValueError("启用模型需设置 OPENAI_API_KEY。")
    data = catalog if catalog is not None else json.loads(SOURCE.read_text("utf-8"))
    workspace = Workspace(path or ROOT / ".cupdesk" / "workspace.json", data)
    operations = Operations(workspace, model, embedding_model)
    planner = Planner(workspace, f"http://127.0.0.1:{port}", amqp_url)
    router = Router(operations, planner, router_model)
    app = FastAPI(title="Cupdesk", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.workspace = workspace
    app.state.executor = planner.executor
    if not public_origin:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
        app.router.routes.extend(planner.routes())

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        origin = request.headers.get("origin")
        if origin and origin != (public_origin or str(request.base_url).rstrip("/")):
            return JSONResponse({"error": "仅接受同源请求。"}, 403)
        if request.method == "POST":
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                return JSONResponse({"error": "请使用 JSON 请求。"}, 415)
            size = request.headers.get("content-length") or "0"
            if not size.isascii() or not size.isdecimal() or len(size) > 10 or int(size) > 65536:
                return JSONResponse({"error": "请求内容过长。"}, 413)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'",
            }
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        issue = exc.errors()[0]
        detail = issue.get("ctx", {}).get("error")
        message = (
            str(detail) if isinstance(detail, ValueError) else "请核对输入内容、长度和数值范围。"
        )
        return JSONResponse({"error": message}, 422)

    @app.exception_handler(ValueError)
    async def bad_request(request, exc):
        if isinstance(exc, Conflict):
            return JSONResponse({"error": str(exc)}, 409)
        return JSONResponse({"error": "输入或生成结果不符合约束，请核对资料。"}, 422)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"error": "记录不存在，请刷新后重试。"}, 404)

    @app.exception_handler(OpenAIError)
    async def model_error(request, exc):
        return JSONResponse({"error": "模型服务暂不可用，未保存候选稿。"}, 502)

    @app.get("/api/chat")
    async def threads():
        return {
            "product": workspace.catalog["product"],
            "capacity_ml": workspace.catalog["facts"]["FACT-VOL"]["capacity_ml"],
            "daily_limit": workspace.defaults["ads"]["daily_limit"],
            "router_model": bool(router_model),
            "embedding": bool(operations.index),
            "model": bool(model),
            "threads": [
                {
                    "id": t["id"],
                    "title": t["title"],
                    "count": len(t["turns"]),
                    "updated_at": t["turns"][-1]["created_at"],
                }
                for t in router.threads()
            ],
        }

    @app.get("/api/chat/{conversation_id}")
    async def conversation(conversation_id: UUID):
        return workspace.find({"threads": router.threads()}, "threads", "id", str(conversation_id))

    @app.post("/api/chat")
    async def chat(body: ChatInput, idempotency_key: Annotated[UUID | None, Header()] = None):
        return await router.send(body, idempotency_key)

    @app.get("/api/session")
    async def local_session():
        return {"local": True}

    @app.get("/api/state")
    async def state():
        return {
            **workspace.snapshot("copies", "tickets", "plans", "report"),
            **workspace.catalog,
            "report": workspace.metrics(),
            "budget": workspace.defaults["ads"],
            "original": workspace.defaults["content"]["original_de"],
            "embedding": bool(operations.index),
            "model": bool(model),
            "rabbitmq": bool(amqp_url),
        }

    @app.post("/api/copies")
    async def revise(body: CopyRequest, idempotency_key: Annotated[UUID | None, Header()] = None):
        if idempotency_key:
            return await operations.revise(body, request_id=f"direct:{idempotency_key}")
        return await operations.revise(body)

    @app.post("/api/questions")
    async def ask(body: Question, idempotency_key: Annotated[UUID | None, Header()] = None):
        try:
            if body.order_id:
                if not hasattr(workspace, "merch"):
                    raise ValueError("本机单人模式不支持查单。")
                return await operations.ask(
                    body.question,
                    order_id=body.order_id.upper(),
                    request_id=f"direct:{idempotency_key}" if idempotency_key else None,
                )
            if idempotency_key:
                return await operations.ask(body.question, request_id=f"direct:{idempotency_key}")
            return await operations.ask(body.question)
        except (RuntimeError, ExceptionGroup):
            return JSONResponse({"error": "资料查询失败，请稍后重试。"}, 503)

    @app.post("/api/questions/{ticket_id}/resolve")
    async def resolve(ticket_id: str, body: Reply):
        return workspace.resolve(ticket_id, body.answer_de)

    @app.post("/api/plans")
    async def propose(body: Proposal, idempotency_key: Annotated[UUID | None, Header()] = None):
        return await planner.submit(body, idempotency_key)

    @app.post("/api/plans/{plan_id}/retry")
    async def retry(plan_id: str):
        return await planner.executor.dispatch(plan_id)

    @app.post("/api/plans/{plan_id}/review")
    async def review(plan_id: str, body: Review):
        if body.decision == "rejected" and not body.note:
            raise ValueError("驳回时请记录原因。")
        return workspace.decide(plan_id, body.decision, body.note)

    @app.post("/api/report")
    async def report(body: Report):
        return workspace.save_report(body)

    @app.get("/api/plans/{plan_id}/export")
    async def export(plan_id: str):
        snapshot = workspace.snapshot()
        plan = workspace.find(snapshot, "plans", "plan_id", plan_id)
        if plan["status"] != "approved":
            raise Conflict("请先完成方案审核。")
        copy = workspace.find(snapshot, "copies", "copy_id", plan["copy_id"])
        return JSONResponse(
            {"plan": plan, "copy": copy},
            headers={"Content-Disposition": f'attachment; filename="{plan_id}.json"'},
        )

    @app.get("/")
    @app.get("/chat")
    @app.get("/content")
    @app.get("/support")
    @app.get("/ads")
    @app.get("/analytics")
    async def index():
        return FileResponse(WEB / "index.html")

    @app.get("/{asset}")
    async def static(asset: str):
        if asset not in {
            "styles.css",
            "app.css",
            "app.js",
            "chat.js",
            "chat.css",
            "service.css",
            "team.js",
        }:
            return JSONResponse({"error": "未找到资源。"}, 404)
        return FileResponse(WEB / asset)

    return app
