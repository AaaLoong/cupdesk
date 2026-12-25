"""用两套无登录浏览器环境验证演示访问与访客隔离。"""

import os
from pathlib import Path

from browser_smoke import main
from playwright.sync_api import expect, sync_playwright


def exercise(origin, _):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CUPDESK_TEST_CHROME") or None, headless=True
        )
        pages = [
            browser.new_page(ignore_https_errors=True, viewport={"width": w, "height": h})
            for w, h in ((1440, 940), (390, 844))
        ]
        desktop, mobile = pages
        errors = []
        folder = os.getenv("CUPDESK_CAPTURE")
        for p in pages:
            p.set_default_timeout(8000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.on("console", lambda m: errors.append(m.text[:160]) if m.type == "error" else None)
            p.goto(origin + "/")
            expect(p).to_have_url(origin + "/")
            expect(p.locator(".kpis")).to_be_visible()
            expect(p.get_by_role("button", name="重置演示")).to_be_visible()
            expect(
                p.locator("input[type=password],a[href='/settings'],[aria-label='退出登录']")
            ).to_have_count(0)
            assert p.locator("body").evaluate(
                "b=>document.documentElement.scrollWidth<=innerWidth+1"
            )
            if folder:
                p.screenshot(
                    path=str(Path(folder) / ("demo-" + str(p.viewport_size["width"]) + ".png")),
                    animations="disabled",
                )
        desktop.goto(origin + "/login")
        expect(desktop).to_have_url(origin + "/")
        desktop.goto(origin + "/support")
        question = desktop.locator("textarea[name=question]")
        desktop.get_by_role("button", name="登记咨询", exact=True).click()
        question.fill("演示问题 A：杯盖可以放进洗碗机吗？")
        desktop.get_by_role("button", name="查询并拟答").click()
        expect(desktop.locator("body")).to_contain_text("演示问题 A")
        desktop.reload()
        expect(desktop.locator("body")).to_contain_text("演示问题 A")
        mobile.goto(origin + "/support")
        expect(mobile.locator("body")).to_contain_text("瑞士")
        expect(mobile.locator("body")).not_to_contain_text("演示问题 A")
        desktop.once("dialog", lambda dialog: dialog.accept())
        desktop.get_by_role("button", name="重置演示").click()
        expect(desktop).to_have_url(origin + "/")
        desktop.goto(origin + "/support")
        expect(desktop.locator("body")).to_contain_text("瑞士")
        expect(desktop.locator("body")).not_to_contain_text("演示问题 A")
        assert not errors, errors[:4]
        browser.close()


if __name__ == "__main__":
    main(exercise, Path(__file__).resolve().parents[1] / "frontend/dist", demo=True)
