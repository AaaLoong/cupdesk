"""新控制台的隔离验收。测试数据仅写入临时目录。"""

import os
from pathlib import Path

from browser_smoke import main
from playwright.sync_api import expect, sync_playwright


def exercise(url, password):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.environ.get("CUPDESK_TEST_CHROME") or None, headless=True
        )
        desk = browser.new_page(ignore_https_errors=True, viewport={"width": 1440, "height": 942})
        guest = browser.new_page(ignore_https_errors=True, viewport={"width": 390, "height": 844})
        errors = []
        output = os.environ.get("CUPDESK_CAPTURE")

        def snap(page, name):
            if output:
                page.screenshot(
                    path=str(Path(output) / (name + ".png")), animations="disabled", full_page=True
                )

        for p in [desk, guest]:
            p.set_default_timeout(7000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.on("console", lambda e: errors.append(e.text[:120]) if e.type == "error" else None)

        def click(label, p=desk):
            p.get_by_role("button", name=label, exact=True).first.click()

        def fill(name, value, p=desk):
            p.locator('[name="' + name + '"]').first.fill(value)

        def goto(path):
            desk.goto(url + path)
            desk.locator(".rail").wait_for()

        try:
            desk.goto(url)
            desk.locator("input[name=username]").wait_for()
            snap(desk, "login")
            fill("username", "testadmin")
            fill("password", password)
            click("登录")
            expect(desk.locator("h1")).to_have_text("经营总览")
            desk.locator(".kpis").wait_for()
            snap(desk, "home")
            click("完善商品资料")
            fill("name_de", "Nord Reisebecher")
            fill("price_cents", "24.90")
            fill("unit_cost_cents", "9.50")
            click("添加资料")
            for prompt, value in [
                ("保温时长", "保温时长"),
                ("保温, warm, heiß", "保温,warm,heiß"),
                ("仅填写有依据的表述", "Hält Kaffee bis zu 6 Stunden warm."),
                ("说明书页码、检测报告编号等", "备查 #17"),
            ]:
                desk.get_by_placeholder(prompt, exact=True).fill(value)
            click("保存商品档案")
            desk.get_by_text("v1", exact=True).wait_for()
            click("制作内容")
            desk.get_by_role("checkbox").check()
            click("生成素材版本")
            expect(desk.locator(".copy-preview")).to_contain_text("6 Stunden")
            click("用于推广")
            fill("daily_budget", "20")
            click("提交方案")
            fill("note", "依据与原件一致")
            click("审核通过")
            fill("name", "Nord Frühjahr")
            click("确认发布商品页")
            link = desk.get_by_role("link", name="查看商品页")
            offer = link.get_attribute("href")
            plan = desk.locator(".panel h2").filter(has_text="PLAN-").inner_text()
            fill("impressions", "500")
            fill("clicks", "25")
            fill("spend", "15")
            click("登记消耗")
            expect(desk.locator(".publish table")).to_contain_text("500")
            snap(desk, "ad")
            guest.goto(offer)
            guest.locator("textarea").fill("Wie lange bleibt mein Kaffee warm?")
            click("Frage senden", guest)
            guest.get_by_text("Ihre Anfrage", exact=True).wait_for()
            goto("/support")
            expect(desk.locator("textarea[name=answer_de]")).to_have_value(
                "Hält Kaffee bis zu 6 Stunden warm."
            )
            click("确认回复顾客")
            desk.get_by_text("已发送到回执页", exact=True).wait_for()
            click("Aktualisieren", guest)
            expect(guest.locator(".reply")).to_contain_text("6 Stunden")
            click("关联已付款订单")
            fill("order_id", "DE-1006")
            fill("customer_ref", "JULI-01")
            desk.get_by_label("履约状态").select_option("delivered")
            fill("carrier", "DHL")
            fill("tracking_no", "DHL12345")
            desk.get_by_label("件数", exact=True).fill("2")
            expect(desk.get_by_placeholder("选择或输入 PLAN 编号")).to_have_value(plan)
            click("保存订单")
            desk.get_by_text("DHL12345", exact=False).first.wait_for()
            snap(desk, "order")
            goto("/support?order=DE-1006")
            fill("question", "杯盖坏了，能退款吗？")
            click("查询并拟答")
            click("发起售后")
            fill("amount", "24.90")
            fill("evidence", "核实随货照片和凭证")
            click("提交申请")
            click("审核售后")
            desk.locator("select[name=decision]").select_option("approved")
            fill("note", "已核对")
            click("确认审核")
            click("登记退款回执")
            fill("reference", "REF-TEST-1006")
            click("确认登记")
            desk.get_by_text("REF-TEST-1006", exact=False).first.wait_for()
            goto("/analytics")
            expect(desk.locator(".kpis")).to_contain_text("1.66")
            expect(desk.locator(".body")).to_contain_text("0,40")
            snap(desk, "analytics")
            goto("/chat")
            fill("message", "查订单 DE-1006 的物流")
            click("发送")
            expect(desk.locator(".turns")).to_contain_text("DHL12345")
            goto("/")
            desk.locator(".kpis").wait_for()
            snap(desk, "overview")
            desk.set_viewport_size({"width": 390, "height": 844})
            for path, wait in [
                ("/", ".kpis"),
                ("/products", ".art-card"),
                ("/content", ".copy-preview"),
                ("/ads", ".publish"),
                ("/orders", ".od-ui"),
                ("/support", ".inquiry"),
                ("/returns", ".od-ui"),
                ("/analytics", ".kpis"),
                ("/chat", ".starters"),
                ("/settings", "form"),
            ]:
                desk.goto(url + path)
                desk.locator(wait).first.wait_for()
                width = desk.locator("body").evaluate("b=>document.documentElement.scrollWidth")
                print("mobile", path, width)
                if path in ("/", "/orders", "/analytics"):
                    snap(desk, "mobile" + (path[1:] or "home"))
                assert width <= 391, path
            click("退出登录")
            desk.get_by_text("登录运营工作台").wait_for()
            assert not errors, errors[:5]
        except Exception:
            print("url", desk.url, "errors", errors[:5])
            print("visible", desk.locator("body").inner_text()[-480:])
            snap(desk, "failure")
            raise
        finally:
            browser.close()
        print(
            "PASS storefront, CRM, publication, orders, after-sales, net attribution, chat and mobile"
        )


if __name__ == "__main__":
    main(exercise, Path(__file__).resolve().parents[1] / "frontend/dist")
