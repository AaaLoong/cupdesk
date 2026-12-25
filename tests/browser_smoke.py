"""在临时数据目录和回环 TLS 端口执行真实 Chromium 验收，不连接线上账号。"""

import json
import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from threading import Thread

import uvicorn
from playwright.sync_api import expect, sync_playwright

from cupdesk.accounts import Accounts
from cupdesk.service import create_service


def exercise(url, password):
    with sync_playwright() as pw:
        executable = os.environ.get("CUPDESK_TEST_CHROME")
        browser = pw.chromium.launch(executable_path=executable or None, headless=True)
        page = browser.new_page(ignore_https_errors=True, viewport={"width": 1280, "height": 820})
        page.set_default_timeout(10000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "console", lambda event: errors.append(event.text) if event.type == "error" else None
        )
        page.goto(url)
        expect(page).to_have_url(url + "/login")
        page.locator('[name="username"]').fill("testadmin")
        page.locator('[name="password"]').fill(password)
        page.get_by_role("button", name="登录").click()
        page.locator('[name="message"]').fill(
            "写一版德语清洗文案，回复顾客能否保温 12 小时，提交 35 欧元的投放方案，再复盘两周转化。"
        )
        page.locator('form.composer button[type="submit"]').click()
        expect(page.locator(".turns")).to_contain_text("待审核", timeout=16000)
        page.goto(url + "/ads")
        page.locator('[name="note"]').fill("已核实商品和限额")
        page.locator('button[value="approved"]').click()
        with page.expect_download() as download:
            page.locator("a[download]").click()
        plan = json.loads(download.value.path().read_text(encoding="utf-8"))["plan"]
        assert plan["status"] == "approved" and plan["daily_budget"] == 35
        page.goto(url + "/support")
        page.locator('[name="answer_de"]').fill("Die Angabe wird noch geprüft.")
        page.get_by_role("button", name="登记答复").click()
        expect(page.locator("#output")).to_contain_text("已登记")
        page.goto(url + "/analytics")
        page.locator('[name="current_clicks"]').fill("250")
        page.get_by_role("button", name="保存并复算").click()
        expect(page.locator("#app")).to_contain_text("4.8%")
        page.locator(".profile").click()
        page.locator('[data-tab="products"]').click()
        for key, value in {
            "sku": "CUP-900",
            "name": "大容量旅行杯",
            "capacity_ml": "900",
            "daily_limit": "24",
        }.items():
            page.locator(f'.team [name="{key}"]').fill(value)
        page.locator('[name="confirm_care"]').check()
        page.get_by_role("button", name="添加并切换商品").click()
        expect(page.locator(".context select")).to_have_value("CUP-900")
        page.goto(url + "/support")
        page.locator('[name="question"]').fill("这个杯子的容量是多少？")
        page.get_by_role("button", name="查询并拟答").click()
        expect(page.locator("#output")).to_contain_text("900 ml")
        page.set_viewport_size({"width": 390, "height": 844})
        for target in ["content", "ads", "support", "analytics", "chat"]:
            page.goto(url + "/" + target)
            page.locator(".profile").wait_for()
            page.locator(".product").first.wait_for()
            assert page.locator("body").evaluate(
                "b => document.documentElement.scrollWidth <= innerWidth + 1"
            ), target
        page.locator(".profile").click()
        page.locator('[data-tab="users"]').click()
        page.locator('.team [name="username"]').fill("operator")
        page.locator('.team [name="password"]').fill(secrets.token_urlsafe(24))
        page.get_by_role("button", name="添加成员").click()
        page.locator('[data-member="operator"]').click()
        expect(page.locator('[data-member="operator"]')).to_have_text("启用")
        page.locator('[data-tab="audit"]').click()
        expect(page.locator(".team-list")).to_contain_text("添加商品")
        page.locator('[data-tab="account"]').click()
        page.locator("[data-logout]").click()
        expect(page).to_have_url(url + "/login")
        assert not errors, errors[:4]
        browser.close()


def main(scenario=exercise, console=None, *, demo=False):
    with tempfile.TemporaryDirectory() as path, socket.socket() as sock:
        root = Path(path)
        sock.bind(("127.0.0.1", 0))
        origin = f"https://127.0.0.1:{sock.getsockname()[1]}"
        key, cert = root / "key.pem", root / "cert.pem"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-nodes",
                "-newkey",
                "rsa:2048",
                "-keyout",
                str(key),
                "-out",
                str(cert),
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
            ],
            check=True,
            capture_output=True,
        )
        password = secrets.token_urlsafe(24)
        if demo:
            from cupdesk.demo import create_demo

            app = create_demo(origin, console)
        else:
            Accounts(root).add("testadmin", password, "admin")
            app = create_service(root, origin, console=console)
        config = uvicorn.Config(
            app,
            ssl_keyfile=str(key),
            ssl_certfile=str(cert),
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(120):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            scenario(origin, password)
        finally:
            server.should_exit = True
            thread.join(10)
    print("PASS Chromium • demo" if demo else "PASS Chromium • authenticated team workspace")


if __name__ == "__main__":
    main()
