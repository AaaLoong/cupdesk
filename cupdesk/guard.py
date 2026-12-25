"""生产站点的浏览器边界。分块请求也必须遵守相同上限。"""

import secrets
import time
from collections import deque
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


class Guard:
    def __init__(self, app, origin, authority):
        self.app = app
        self.origin = origin
        self.authority = authority
        self.posts = deque()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        style_nonce = secrets.token_urlsafe(24)
        scope["state"]["style_nonce"] = style_nonce

        async def secured(message):
            if message["type"] == "http.response.start":
                response = MutableHeaders(scope=message)
                response.update(
                    {
                        "X-Request-Id": request_id,
                        "Cache-Control": "private, no-store",
                        "X-Content-Type-Options": "nosniff",
                        "Referrer-Policy": "no-referrer",
                        "X-Frame-Options": "DENY",
                        "Content-Security-Policy": (
                            f"default-src 'self'; style-src 'self' 'nonce-{style_nonce}'; "
                            "img-src 'self' data:; frame-ancestors 'none'; object-src 'none'; "
                            "base-uri 'none'; form-action 'self'"
                        ),
                    }
                )
            await send(message)

        async def error(code, text):
            return await JSONResponse({"error": text}, code)(scope, receive, secured)

        if headers.getlist("host") != [self.authority]:
            return await error(400, "无效的请求域名。")
        if scope["method"] in ("GET", "HEAD"):
            return await self.app(scope, receive, secured)
        if scope["method"] != "POST":
            return await error(405, "不支持该操作。")
        if headers.getlist("origin") != [self.origin]:
            return await error(403, "仅接受同源操作。")
        if headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
            return await error(415, "请使用 JSON 请求。")
        length = headers.get("content-length", "0")
        if not length.isascii() or not length.isdecimal() or len(length) > 10:
            return await error(400, "无效的请求长度。")
        if int(length) > 65536:
            return await error(413, "请求过长。")
        now = time.monotonic()
        while self.posts and self.posts[0] <= now - 60:
            self.posts.popleft()
        if len(self.posts) >= 300:
            return await error(429, "请求过多，请稍后重试。")
        self.posts.append(now)
        data = bytearray()
        while True:
            m = await receive()
            if m["type"] == "http.disconnect":
                return
            data.extend(m.get("body", b""))
            if len(data) > 65536:
                return await error(413, "请求过长。")
            if not m.get("more_body"):
                break

        consumed = False

        async def replay():
            nonlocal consumed
            if consumed:
                return await receive()
            consumed = True
            return {"type": "http.request", "body": bytes(data)}

        return await self.app(scope, replay, secured)
