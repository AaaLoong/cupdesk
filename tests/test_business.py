"""真实商品证据到售后净收入的 HTTP 验收。"""

import secrets
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from cupdesk.accounts import Accounts
from cupdesk.service import create_service

BASE = "https://ops.example.test"
TODAY = datetime.now(ZoneInfo("Europe/Berlin")).date()
DAY = TODAY.isoformat()
PRODUCT = {
    "name_de": "Nord Reisebecher",
    "price_cents": 2490,
    "unit_cost_cents": 950,
    "audience": "Büro und Reise",
    "facts": [
        {
            "label": "保温时长",
            "terms": ["保温", "warm", "heiß"],
            "answer_de": "Hält Getränke bis zu 6 Stunden warm.",
            "source": "内部测试记录 #6",
        }
    ],
    "revision": 0,
}


class Business(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.secret = secrets.token_urlsafe(20)
        Accounts(self.root).add("staff", self.secret, "admin")
        self.app = create_service(self.root, BASE)
        self.c = self.new()
        self.post("/api/login", {"username": "staff", "password": self.secret})

    def new(self):
        return self.enterContext(
            TestClient(self.app, base_url=BASE, headers={"Origin": BASE}, follow_redirects=False)
        )

    def post(self, path, data, status=200, client=None, token=None):
        r = (client or self.c).post(
            path, json=data, headers={"Idempotency-Key": token or str(uuid4())}
        )
        self.assertEqual(r.status_code, status, r.text[:350])
        return r.json()

    def test_information_changes_both_drafts_and_help(self):
        self.post("/api/profile", PRODUCT)
        self.post("/api/profile", PRODUCT, 409)
        fact = self.c.get("/api/profile").json()["facts"][0]
        q = self.post("/api/questions", {"question": "能保温多久？"})
        self.assertIn("6 Stunden", q["answer_de"])
        self.assertEqual(q["source_notes"], ["内部测试记录 #6"])
        self.assertEqual(
            self.post("/api/questions", {"question": "能保温多久，运费是多少？"})["status"],
            "needs_human_review",
        )
        draft = self.post(
            "/api/creatives", {"channel": "search", "fact_ids": [fact["id"]], "revision": 1}
        )
        self.assertIn("6 Stunden", draft["description_de"])
        self.assertEqual(draft["price_cents"], 2490)
        self.post("/api/profile", {**PRODUCT, "revision": 1, "price_cents": 2990, "facts": []})
        self.assertEqual(
            self.post("/api/questions", {"question": "能保温多久？"})["status"],
            "needs_human_review",
        )
        self.assertEqual(self.c.get("/api/state").json()["copies"][0]["price_cents"], 2490)
        self.post(
            "/api/creatives", {"channel": "search", "fact_ids": [fact["id"]], "revision": 1}, 409
        )

    def plan(self):
        profile = self.post("/api/profile", PRODUCT)
        facts = [profile["facts"][0]["id"]]
        draft = self.post("/api/creatives", {"channel": "search", "fact_ids": facts, "revision": 1})
        return self.post("/api/plans", {"copy_id": draft["copy_id"], "daily_budget": 20})["plan_id"]

    def launch(self, plan):
        self.post(
            "/api/plans/" + plan + "/review", {"decision": "approved", "note": "Preis geprüft"}
        )
        return self.post(
            "/api/campaigns",
            {"plan_id": plan, "starts_on": DAY, "channel": "newsletter", "name": "Winter"},
        )

    def test_public_offer_and_ticket_hold_snapshots_and_stop(self):
        p = self.plan()
        self.post(
            "/api/campaigns",
            {"plan_id": p, "starts_on": DAY, "channel": "newsletter", "name": "Winter"},
            409,
        )
        flight = self.launch(p)
        anon = self.new()
        url = "/api/public/offer/" + flight["slug"]
        details = anon.get(url).json()
        self.assertIn("6 Stunden", details["description_de"])
        self.assertNotIn("source", str(details))
        self.assertNotIn("unit_cost_cents", details)
        self.assertNotIn("staff", str(details))
        ticket = self.post(
            url + "/questions", {"question": "Wann kann ich bestellen?"}, client=anon
        )
        self.assertEqual(anon.get("/api/state").status_code, 401)
        state = self.c.get("/api/state").json()
        self.assertEqual(state["tickets"][0]["plan_id"], p)
        answer = "Wir sind Montag bis Freitag erreichbar."
        self.post(
            "/api/questions/" + state["tickets"][0]["ticket_id"] + "/resolve", {"answer_de": answer}
        )
        self.assertEqual(
            self.post("/api/public/reply", {"receipt": ticket["receipt"]}, client=anon)[
                "answer_de"
            ],
            answer,
        )
        self.post(
            "/api/campaigns/" + p + "/daily",
            {"day": DAY, "impressions": 100, "clicks": 22, "spend_cents": 2220, "revision": 0},
        )
        self.assertEqual(anon.get(url).status_code, 404)
        self.assertEqual(
            self.post("/api/public/reply", {"receipt": ticket["receipt"]}, client=anon)[
                "answer_de"
            ],
            answer,
        )
        self.post(
            "/api/campaigns/" + p + "/daily",
            {"day": DAY, "impressions": 100, "clicks": 2, "spend_cents": 1200, "revision": 0},
            409,
        )

    def test_attributed_sales_refund_and_real_chat_tools(self):
        plan = self.plan()
        self.launch(plan)
        self.post(
            "/api/campaigns/" + plan + "/daily",
            {"day": DAY, "impressions": 500, "clicks": 25, "spend_cents": 1500, "revision": 0},
        )
        order = {
            "order_id": "DE-1006",
            "status": "delivered",
            "paid_at": DAY,
            "shipped_at": DAY,
            "tracking_no": "DHL12345",
            "carrier": "DHL",
            "delivered_at": DAY,
            "lines": [{"sku": "CUP-450", "quantity": 2, "unit_cents": 2490, "plan_id": plan}],
        }
        r = self.c.post("/api/orders", json=order)
        self.assertIn(r.status_code, (200, 201), r.text)

        def summary():
            return self.c.get(f"/api/performance?start={DAY}&end={DAY}").json()["summary"]

        self.assertEqual(summary()["net_cents"], 4980)
        inquiry = self.post(
            "/api/questions", {"question": "订单 DE-1006 物流到哪了？", "order_id": "DE-1006"}
        )
        self.assertIn("DHL12345", inquiry["answer_de"])
        chat = self.post("/api/chat", {"message": "查订单 DE-1006 的物流"})
        self.assertIn("DHL12345", str(chat))
        follow = self.post(
            "/api/chat", {"message": "这笔能退吗？", "conversation_id": chat["conversation_id"]}
        )
        self.assertIn("DE-1006", str(follow["turn"]["results"]))
        after = self.c.post(
            "/api/returns",
            json={
                "order_id": "DE-1006",
                "quantity": 1,
                "line_id": 1,
                "reason": "damaged",
                "kind": "refund",
                "evidence": "杯盖开裂，已核实照片",
                "refund_cents": 2490,
            },
        )
        self.assertIn(after.status_code, (200, 201), after.text)
        url = "/api/returns/" + after.json()["return_id"]
        self.post(url + "/review", {"decision": "approved", "note": "检查通过"})
        self.assertEqual(summary()["net_cents"], 4980)
        self.post(url + "/complete", {"reference": "EXT-R-101"})
        m = summary()
        self.assertEqual(m["orders"], 1)
        self.assertEqual(m["net_cents"], 2490)
        self.assertEqual(m["margin_cents"], 40)
        self.assertEqual(m["roas"], 1.66)
        self.assertEqual(m["conversion_pct"], 4.0)
        self.assertIn("24.90", str(self.post("/api/chat", {"message": "最近7天的销售额和退款"})))
        self.assertEqual(
            self.c.get(f"/api/performance/export?start={DAY}&end={DAY}").status_code, 200
        )

    def test_production_ui_protects_pages_separately_from_public_offers(self):
        self.assertEqual(self.new().get("/orders").status_code, 303)
        self.assertEqual(self.new().get("/api/orders").status_code, 401)
        self.assertEqual(self.new().get("/api/public/offer/" + "a" * 22).status_code, 404)
        ui = self.root / "compiled"
        (ui / "assets").mkdir(parents=True)
        (ui / "index.html").write_text("<title>Cupdesk</title>", encoding="utf-8")
        (ui / "assets" / "app.js").write_text("ok", encoding="utf-8")
        self.app = create_service(self.root, BASE, console=ui)
        visitor = self.new()
        for path in ["/login", "/offer/" + "a" * 22, "/reply", "/assets/app.js"]:
            self.assertEqual(visitor.get(path).status_code, 200, path)
        self.assertEqual(visitor.get("/api/profile").status_code, 401)
        self.login_again(visitor)
        self.assertEqual(visitor.get("/orders").status_code, 200)
        self.assertEqual(visitor.get("/returns").status_code, 200)

    def login_again(self, client):
        self.post("/api/login", {"username": "staff", "password": self.secret}, client=client)

    def test_agent_with_product_produces_usable_creative_and_checks_scope(self):
        self.post("/api/profile", PRODUCT)
        turn = self.post(
            "/api/chat",
            {
                "message": "写一版德语商品文案，用新稿提交 18 欧元的广告方案，再复盘最近7天净销售额。"
            },
        )["turn"]
        self.assertEqual({r["agent"] for r in turn["results"]}, {"analytics", "ads", "content"})
        state = self.c.get("/api/state").json()
        self.assertEqual(state["copies"][0]["price_cents"], 2490)
        self.assertIn("6 Stunden", state["copies"][0]["description_de"])
        self.assertEqual(state["plans"][0]["audience"], PRODUCT["audience"])
        self.assertEqual(state["plans"][0]["copy_id"], state["copies"][0]["copy_id"])
        self.assertTrue(next(r for r in turn["results"] if r["agent"] == "analytics")["actual"])

    def test_an_inquiry_can_be_linked_only_to_its_own_active_product_source(self):
        key = self.plan()
        offer = self.launch(key)
        self.post(
            "/api/public/offer/" + offer["slug"] + "/questions",
            {"question": "Lieferzeit?"},
            client=self.new(),
        )
        ticket = self.c.get("/api/state").json()["tickets"][0]["ticket_id"]
        order = {
            "order_id": "B-1",
            "paid_at": DAY,
            "source_ticket_id": ticket,
            "lines": [{"sku": "CUP-450", "quantity": 1, "unit_cents": 2490}],
        }
        self.post("/api/orders", order, 422)
        order["lines"][0]["plan_id"] = key
        res = self.post("/api/orders", order)
        self.assertEqual(res["source_ticket_id"], ticket)
        linked = self.c.get("/api/links/" + ticket).json()
        self.assertEqual(linked["orders"][0]["order_id"], "B-1")
        self.post("/api/profile", {**PRODUCT, "revision": 1})
        self.assertEqual(self.new().get("/api/public/offer/" + offer["slug"]).status_code, 404)
