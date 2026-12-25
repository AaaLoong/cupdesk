"""公开演示专用。只在私有临时目录中创建示例，绝不载入运营库和外部集成。"""

import asyncio
import csv
import io
import logging
import random
import secrets
import shutil
import tempfile
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .guard import Guard
from .merch import today
from .service import create_service

COOKIE = "__Host-cupdesk-demo"
IDLE_SECONDS = 3600
MAX_SPACES = 48
MAX_LOADED = 6
MAX_BYTES = 6 * 1024 * 1024


async def seed(app, origin):
    """通过与访客相同的业务入口生成演示订单，所有实例共用只读初始快照。"""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url=origin, headers={"Origin": origin}
    ) as c:

        async def post(path, **body):
            r = await c.post("/api/" + path, json=body)
            r.raise_for_status()
            return r.json()

        base = today()

        def day(n):
            return (base - timedelta(days=n)).isoformat()

        profile = await post(
            "profile",
            revision=0,
            name_de="Nord Reisebecher",
            price_cents=2490,
            unit_cost_cents=950,
            audience="德国城市通勤人群",
            facts=[
                {
                    "label": "保温时长",
                    "terms": ["保温", "warm", "heiß"],
                    "answer_de": "Hält Getränke bis zu 6 Stunden warm.",
                    "source": "演示资料 · 杯体测试记录 06",
                }
            ],
        )
        draft = await post(
            "creatives", channel="store", revision=1, fact_ids=[profile["facts"][0]["id"]]
        )
        plan = await post("plans", copy_id=draft["copy_id"], daily_budget=35)
        key = plan["plan_id"]
        await post(f"plans/{key}/review", decision="approved", note="已核对演示商品说明。")
        await post(
            "campaigns",
            plan_id=key,
            name="通勤随行杯 · 德国站",
            channel="newsletter",
            starts_on=day(30),
        )
        short = await post("creatives", channel="search", tone="compact", revision=1)
        await post("plans", copy_id=short["copy_id"], daily_budget=28)
        buf = io.StringIO()
        rows = csv.writer(buf)
        rows.writerow(
            [
                "order_id",
                "customer_ref",
                "paid_at",
                "status",
                "carrier",
                "tracking_no",
                "shipped_at",
                "delivered_at",
                "sku",
                "quantity",
                "unit_cents",
                "plan_id",
            ]
        )
        rng = random.Random(450)
        counts = [1, 2, 1, 1, 3, 2, 2, 4, 2] * 3
        rng.shuffle(counts)
        counts = [2, 1, 3, *counts]
        for n in range(29, -1, -1):
            await post(
                f"campaigns/{key}/daily",
                day=day(n),
                clicks=rng.randint(27, 84),
                impressions=rng.randint(720, 1600),
                spend_cents=rng.randint(850, 1990),
                revision=0,
            )
            status = "paid" if n == 0 else "shipped" if n <= 2 else "delivered"
            for j in range(counts[n]):
                idx = n * 10 + j
                rows.writerow(
                    [
                        f"DE-{1000 + idx}",
                        f"DEMO-{100 + idx}",
                        day(n),
                        status,
                        "DHL" if n else "",
                        f"DEMO-T{idx}" if n else "",
                        day(n - 1) if n else "",
                        day(n - 3) if n >= 3 else "",
                        "CUP-450",
                        rng.choice([1, 1, 1, 2, 2, 3]),
                        2490,
                        key if idx % 4 else "",
                    ]
                )
        result = await post("orders/import", csv=buf.getvalue())
        if not result.get("valid"):
            raise RuntimeError("演示订单未通过校验。")
        for n in (4, 8):
            case = await post(
                "returns",
                order_id=f"DE-{1000 + n * 10}",
                line_id=1,
                quantity=1,
                kind="refund",
                refund_cents=2490,
                reason="damaged",
                evidence="演示记录 · 杯盖运输途中损坏，照片已核实",
            )
            if n == 8:
                path = "returns/" + case["return_id"]
                await post(path + "/review", decision="approved", note="已核实破损情况")
                await post(path + "/complete", reference="DEMO-REFUND-1080")
        await post("questions", question="杯身和杯盖可以一起放进洗碗机吗？")
        await post("questions", question="请问能寄往瑞士吗？运费是多少？")
        await post("questions", question="请帮我查询包裹物流。", order_id="DE-1010")


@dataclass
class Sandbox:
    directory: Path
    used: float
    app: FastAPI | None = None
    active: int = 0


class Visitors:
    """历史工作区仅保存至临时目录，限制常驻图实例数和磁盘占用。"""

    def __init__(self, root, origin, console):
        self.root = root
        self.origin = origin
        self.console = console
        self.template = None
        self.front = None
        self.seed_day = None
        self.spaces: dict[str, Sandbox] = {}

    def build(self, path):
        return create_service(path, self.origin, console=self.console, _demo=True)

    async def refresh_example(self):
        # 每天为新访客滚动示例日期，不覆盖仍在使用的访客数据。
        day = today()
        if self.seed_day == day:
            return
        template = Path(tempfile.mkdtemp(dir=self.root))
        front = self.build(template)
        try:
            await seed(Guard(front, self.origin, urlsplit(self.origin).netloc), self.origin)
        except (ValueError, RuntimeError, httpx.HTTPError, OSError):
            shutil.rmtree(template)
            raise
        previous = self.template
        self.template, self.front, self.seed_day = template, front, day
        if previous:
            shutil.rmtree(previous)

    def purge(self):
        now = time.monotonic()
        for token, item in list(self.spaces.items()):
            if not item.active and now - item.used >= IDLE_SECONDS:
                self.drop(token)

    def drop(self, token):
        item = self.spaces.pop(token)
        shutil.rmtree(item.directory)

    def allocate(self, token):
        self.purge()
        if token not in self.spaces:
            if len(self.spaces) >= MAX_SPACES:
                idle = [key for key, s in self.spaces.items() if not s.active]
                if not idle:
                    return None
                self.drop(min(idle, key=lambda k: self.spaces[k].used))
            token = secrets.token_urlsafe(32)
            path = Path(tempfile.mkdtemp(dir=self.root))
            # 模板初始化结束后不再写入，SQLite 文件与其 WAL 一起复制。
            for file in self.template.glob("*.sqlite3*"):
                if not file.name.endswith("-shm"):
                    shutil.copyfile(file, path / file.name)
            self.spaces[token] = Sandbox(path, time.monotonic())
        space = self.spaces[token]
        if space.app is None:
            loaded = [v for v in self.spaces.values() if v.app is not None]
            if len(loaded) >= MAX_LOADED:
                inactive = [v for v in loaded if not v.active]
                if not inactive:
                    return None
                min(inactive, key=lambda v: v.used).app = None
            space.app = self.build(space.directory)
        space.used = time.monotonic()
        return token, space

    async def __call__(self, scope, receive, send):
        path = scope["path"].rstrip("/")
        if not path.startswith("/api/"):
            return await self.front(scope, receive, send)
        token = Request(scope).cookies.get(COOKIE)
        if path == "/api/demo/reset" and scope["method"] == "POST":
            if token in self.spaces:
                if self.spaces[token].active:
                    return await JSONResponse({"error": "仍有任务正在处理，请稍后再试。"}, 409)(
                        scope, receive, send
                    )
                self.drop(token)
            response = JSONResponse({"ok": True})
            response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="lax")
            return await response(scope, receive, send)
        if path.startswith(
            ("/api/users", "/api/password", "/api/login", "/api/logout", "/api/audit")
        ):
            return await JSONResponse({"error": "演示环境不开放账号管理。"}, 404)(
                scope, receive, send
            )
        self.purge()
        if (
            token not in self.spaces
            and scope["method"] != "GET"
            and not path.startswith("/api/public/")
        ):
            return await JSONResponse({"error": "演示会话已结束，刷新页面即可重新体验。"}, 409)(
                scope, receive, send
            )
        data = self.allocate(token)
        if not data:
            return await JSONResponse({"error": "正在接待其他访客，请稍后再试。"}, 503)(
                scope, receive, send
            )
        token, space = data
        if (
            scope["method"] == "POST"
            and sum(p.stat().st_size for p in space.directory.glob("*.sqlite3")) >= MAX_BYTES
        ):
            return await JSONResponse({"error": "演示空间已满，请重置演示。"}, 409)(
                scope, receive, send
            )
        cookie = Response()
        cookie.set_cookie(
            COOKIE, token, secure=True, httponly=True, samesite="lax", max_age=IDLE_SECONDS
        )

        async def visitor_send(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).append("set-cookie", cookie.headers["set-cookie"])
            await send(message)

        space.active += 1
        try:
            return await space.app(scope, receive, visitor_send)
        finally:
            space.active -= 1
            space.used = time.monotonic()


def create_demo(origin: str, console: Path):
    if not console.is_absolute() or not (console / "index.html").is_file():
        raise ValueError("请先构建并配置独立演示站前端。")
    authority = urlsplit(origin).netloc

    @asynccontextmanager
    async def lifecycle(app):
        with tempfile.TemporaryDirectory(prefix="cupdesk-demo-") as directory:
            pool = Visitors(Path(directory), origin, console)
            await pool.refresh_example()

            async def cleanup():
                while True:
                    await asyncio.sleep(300)
                    pool.purge()
                    try:
                        await pool.refresh_example()
                    except (OSError, ValueError, RuntimeError, httpx.HTTPError):
                        logging.getLogger(__name__).exception("示例更新失败，将保留原有示例")

            task = asyncio.create_task(cleanup())
            try:
                yield {"visitors": pool}
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    app = FastAPI(lifespan=lifecycle, docs_url=None, openapi_url=None, redoc_url=None)

    async def dispatch(scope, receive, send):
        await scope["state"]["visitors"](scope, receive, send)

    app.mount("/", dispatch)
    app.add_middleware(Guard, origin=origin, authority=authority)
    return app
