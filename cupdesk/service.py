"""单团队生产入口。仅允许通过配置的 HTTPS 域名使用浏览器工作台。"""

import asyncio
import logging
import os
import re
import sqlite3
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from .accounts import COOKIE, SESSION_SECONDS, Accounts, username
from .campaigns import install_campaigns
from .catalog import Catalog, Product
from .commerce import install_reports
from .guard import Guard
from .merch import install_merch
from .orders import install_orders
from .rabbitmq import review_queue
from .server import WEB
from .workspace import Conflict

LOG = logging.getLogger("cupdesk")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=40)
    password: str = Field(min_length=1, max_length=128, repr=False)


def fail(message, code):
    return JSONResponse({"error": message}, status_code=code)


class NewUser(Login):
    role: str


class Toggle(BaseModel):
    enabled: bool = Field(strict=True)


class Password(BaseModel):
    password: str = Field(max_length=128, repr=False)
    new_password: str = Field(max_length=128, repr=False)


def allowed(role, method, path):
    if re.fullmatch(r"/api/(orders|returns)(?:/.*)?", path):
        if method == "GET" or role == "admin":
            return True
        return (role == "reviewer") == path.endswith("/review")
    if path == "/api/campaigns" or path.startswith("/api/campaigns/"):
        return method == "GET" or role in ("admin", "operator")
    if path == "/api/profile" and method == "POST":
        return role == "admin"
    if path == "/api/creatives":
        return role in ("operator", "admin")
    if path == "/api/products" and method != "GET":
        return role == "admin"
    if path.startswith(("/api/users", "/api/audit")):
        return role == "admin"
    if method == "GET" or path in {"/api/logout", "/api/password"}:
        return True
    if role == "admin":
        return True
    if role == "reviewer":
        return bool(re.fullmatch("/api/plans/[^/]+/review", path))
    return bool(
        re.fullmatch(
            r"/api/(chat|copies|questions|plans|report|questions/[^/]+/resolve|plans/[^/]+/retry)",
            path,
        )
    )


PAGES = {
    "/",
    "/content",
    "/chat",
    "/ads",
    "/support",
    "/analytics",
    "/products",
    "/orders",
    "/returns",
    "/settings",
    "/reports",
}


def create_service(root: Path, origin: str, *, console: Path | None = None, _demo=False, **options):
    url = urlsplit(origin)
    if (
        url.scheme != "https"
        or not url.hostname
        or url.username
        or url.password
        or url.path
        or url.query
        or url.fragment
    ):
        raise ValueError("必须提供完整 HTTPS 来源，例如 https://shop.example.com")
    if options.get("amqp_url") and not review_queue():
        raise ValueError("生产消息发布必须指定 CUPDESK_REVIEW_QUEUE。")
    accounts = Accounts(root)
    if _demo and accounts.users():
        raise ValueError("禁止在含有团队账号的数据库上启动演示。")
    catalog = Catalog(root, accounts, origin, options)

    async def recover():
        while True:
            for core in tuple(catalog.apps.values()):
                try:
                    await core.state.executor.recover_pending(limit=10)
                except (OSError, sqlite3.Error, ValueError, RuntimeError) as error:
                    LOG.error("notification recovery failed: %s", type(error).__name__)
            await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(app):
        task = asyncio.create_task(recover()) if options.get("amqp_url") else None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    compute = asyncio.Semaphore(2)
    if console is not None:
        from fastapi.staticfiles import StaticFiles

        if not (console / "index.html").is_file():
            raise ValueError("未发现前端构建文件，请先运行 npm run build。")
        app.mount("/assets", StaticFiles(directory=console / "assets"), name="assets")

        from fastapi.responses import HTMLResponse

        template = (console / "index.html").read_text(encoding="utf-8")

        async def console_page(request: Request):
            return HTMLResponse(template.replace("__CUPDESK_NONCE__", request.state.style_nonce))

        for route in sorted(PAGES | {"/offer/{slug}", "/reply"}):
            app.add_api_route(route, console_page, methods=["GET"])

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        issue = exc.errors()[0]
        detail = issue.get("ctx", {}).get("error")
        if isinstance(detail, ValueError):
            return fail(str(detail), 422)
        if request.url.path.startswith("/api/public/"):
            return fail("Bitte prüfen Sie Ihre Eingabe.", 422)
        return fail("请核对必填内容、格式和数值范围。", 422)

    @app.exception_handler(ValueError)
    async def bad(request, exc):
        return fail(str(exc), 409 if isinstance(exc, Conflict) else 422)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return fail("记录不存在。", 404)

    @app.exception_handler(sqlite3.Error)
    async def database_failure(request, exc):
        LOG.error("storage failure %s %s", request.state.request_id, type(exc).__name__)
        return fail("数据暂不可用，请稍后重试。", 503)

    @app.middleware("http")
    async def access(request: Request, call_next):
        path = request.scope["path"]
        if _demo:
            if path.rstrip("/") in {"/login", "/settings"}:
                return RedirectResponse("/", 303)
            if path == "/login.js":
                return fail("演示环境不开放账号管理。", 404)
        actor = "-"
        request.state.sku = "CUP-450"
        if path.startswith(("/a2a", "/.well-known/")):
            return fail("未开放此接口。", 404)
        public = re.fullmatch(r"/api/public/(offer/[\w-]{22}(/questions)?|reply)", path)
        if (
            console
            and request.method == "GET"
            and (
                path.startswith("/assets/")
                or path == "/reply"
                or re.fullmatch(r"/offer/[\w-]{22}", path)
            )
        ):
            public = True
        if not public and path not in {
            "/login",
            "/api/login",
            "/healthz",
            "/readyz",
            "/login.js",
            "/service.css",
        }:
            user = (
                {"username": "演示访客", "role": "demo", "demo": True}
                if _demo
                else accounts.session(request.cookies.get(COOKIE))
            )
            if not user:
                if path in PAGES:
                    return RedirectResponse("/login", 303)
                return fail("登录已失效，请重新登录。", 401)
            request.state.user = user
            actor = user["username"]
            sku = request.headers.get("x-cupdesk-sku", request.query_params.get("sku", "CUP-450"))
            if sku not in catalog.apps:
                return fail("该 SKU 不存在，请重新选择商品。", 404)
            request.state.sku = sku
            if not _demo and not allowed(user["role"], request.method, path.rstrip("/")):
                accounts.record(
                    actor, request.method, "access-denied", "-", 403, request.state.request_id
                )
                return fail("当前角色没有此操作权限。", 403)
        response = await call_next(request)
        if request.method == "POST" or path.endswith("/export"):
            route = path if response.status_code not in (404, 405) else "unmatched"
            accounts.record(
                getattr(request.state, "actor", actor),
                request.method,
                route[:140],
                request.state.sku,
                response.status_code,
                request.state.request_id,
            )
        return response

    # 演示模式在选择临时工作区之前统一校验来源、请求体和速率。
    if not _demo:
        app.add_middleware(Guard, origin=origin, authority=url.netloc)

    @app.get("/login")
    async def signin(request: Request):
        if console:
            return await console_page(request)
        return FileResponse(WEB / "login.html")

    @app.get("/login.js")
    async def login_js():
        return FileResponse(WEB / "login.js")

    @app.get("/service.css")
    async def css():
        return FileResponse(WEB / "service.css")

    @app.get("/healthz")
    async def health():
        return {"status": "ok"}

    @app.get("/readyz")
    def ready():
        try:
            for core in tuple(catalog.apps.values()):
                core.state.workspace.check()
            if _demo or accounts.ready():
                return {"status": "ready"}
        except (OSError, sqlite3.Error):
            LOG.exception("工作区不可用")
        return fail("服务尚未就绪。", 503)

    @app.post("/api/login")
    async def login(request: Request, body: Login):
        try:
            async with compute:
                token = await run_in_threadpool(accounts.login, body.username, body.password)
        except BlockingIOError:
            return fail("登录尝试过多，请五分钟后再试。", 429)
        if not token:
            return fail("账号或密码不正确。", 401)
        request.state.actor = username(body.username)
        response = JSONResponse({"ok": True})
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return response

    @app.post("/api/logout")
    async def logout(request: Request):
        accounts.logout(request.cookies[COOKIE])
        response = JSONResponse({"ok": True})
        response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
        return response

    @app.get("/api/session")
    async def session(request: Request):
        return {**request.state.user, "products": catalog.items()}

    @app.get("/api/products")
    async def products():
        return {"items": catalog.items()}

    @app.post("/api/products", status_code=201)
    async def register(product: Product):
        if _demo and len(catalog.apps) >= 3:
            raise Conflict("每个演示工作区最多 3 个商品，请重置后继续体验。")
        catalog.add(product)
        app.state.merch.attach(product.sku)
        return product.model_dump(exclude={"confirm_care"})

    @app.get("/api/users")
    def members():
        return {"items": accounts.users()}

    @app.post("/api/users", status_code=201)
    async def provision(body: NewUser):
        async with compute:
            await run_in_threadpool(accounts.add, body.username, body.password, body.role)
        return {"username": username(body.username), "role": body.role}

    @app.post("/api/users/{name}/status")
    def change_user(name: str, body: Toggle, request: Request):
        name = username(name)
        if name == request.state.user["username"]:
            raise Conflict("不能停用当前账号。")
        accounts.enable(name, body.enabled)
        return {"enabled": body.enabled}

    @app.post("/api/password")
    async def password(body: Password, request: Request):
        async with compute:
            await run_in_threadpool(
                accounts.change_password,
                request.state.user["username"],
                body.password,
                body.new_password,
            )
        return {"ok": True}

    @app.get("/api/audit")
    def audit(before: int = 2**62):
        return {"items": accounts.events(min(before, 2**62))}

    merch = install_merch(app, accounts, catalog)
    install_campaigns(app, accounts, merch)
    install_orders(app, accounts, catalog)
    install_reports(app, accounts)
    app.mount("/", catalog)
    return app


def from_env():
    origin = os.environ.get("CUPDESK_ORIGIN", "").strip()
    if os.getenv("CUPDESK_DEMO") == "1":
        from .demo import create_demo

        return create_demo(origin, Path(os.environ["CUPDESK_CONSOLE"]))
    data = os.environ.get("CUPDESK_DATA", "").strip()
    if not origin or not Path(data).is_absolute():
        raise ValueError("请设置 CUPDESK_ORIGIN 和绝对路径 CUPDESK_DATA。")
    return create_service(
        Path(data),
        origin,
        console=Path(os.environ["CUPDESK_CONSOLE"]) if os.getenv("CUPDESK_CONSOLE") else None,
        model=os.getenv("CUPDESK_MODEL") or None,
        router_model=os.getenv("CUPDESK_ROUTER_MODEL") or None,
        embedding_model=os.getenv("CUPDESK_EMBEDDING_MODEL", ""),
        amqp_url=os.getenv("CUPDESK_AMQP_URL") or None,
    )
