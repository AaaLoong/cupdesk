"""工作台验收。每个用例使用独立目录，不写入日常工作区。"""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from cupdesk.server import create_app
from cupdesk.workspace import Workspace


class Workbench(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "workspace.json"
        self.open()

    def open(self, url=None):
        if hasattr(self, "client"):
            self.client.close()
        self.client = TestClient(
            create_app(self.path, amqp_url=url), base_url="http://127.0.0.1:8790"
        )
        self.addCleanup(self.client.close)

    def state(self):
        return self.client.get("/api/state").json()

    def post(self, route, fields, code=200, **options):
        res = self.client.post(route, json=fields, **options)
        self.assertEqual(res.status_code, code, res.text[:200])
        return res.json()

    def copy(self, tone="standard"):
        return self.post("/api/copies", {"original_de": self.state()["original"], "tone": tone})

    def test_pages_and_local_access(self):
        for route in ("/", "/content", "/ads", "/support", "/analytics", "/app.js", "/app.css"):
            self.assertEqual(self.client.get(route).status_code, 200)
        self.assertEqual(self.client.get("/.cupdesk/workspace.json").status_code, 404)
        self.assertEqual(
            self.client.get("/api/state", headers={"Host": "invalid.test"}).status_code, 400
        )
        self.post("/api/copies", {}, 403, headers={"Origin": "https://other.invalid"})
        self.assertFalse(self.path.exists())

    def test_versioned_content_and_restart(self):
        early = self.copy()
        final = self.copy("compact")
        self.assertNotEqual(early["copy_id"], final["copy_id"])
        self.assertNotEqual(early["description_de"], final["description_de"])
        self.open()
        self.assertEqual(self.state()["copies"], [final, early])
        self.post("/api/copies", {"original_de": "Keine Angaben."}, 422)
        self.assertEqual(len(self.state()["copies"]), 2)

    def test_mcp_grounding_and_handoff(self):
        question = lambda q: self.post("/api/questions", {"question": q})
        self.assertEqual(question("杯盖怎么洗？")["fact_ids"], ["FACT-CARE"])
        self.assertIn("450 ml", question("Wie groß ist das Volumen?")["answer_de"])
        self.assertEqual(question("能机洗吗？密封如何？")["status"], "needs_human_review")
        row = question("Bleibt mein Kaffee zwölf Stunden heiß?")
        self.assertEqual(row["status"], "needs_human_review")
        self.assertFalse(row["answer_de"])
        endpoint = f"/api/questions/{row['ticket_id']}/resolve"
        reply = {"answer_de": "Zur Wärmedauer haben wir noch keine Angabe."}
        self.post(endpoint, reply)
        self.post(endpoint, reply, 409)
        self.open()
        self.assertEqual(self.state()["tickets"][0]["answer_de"], reply["answer_de"])

    def test_mcp_failure_does_not_create_a_guess(self):
        with patch("cupdesk.operations.read_facts", side_effect=RuntimeError()):
            self.post("/api/questions", {"question": "杯盖能机洗吗？"}, 503)
        self.assertFalse(self.state()["tickets"])

    def test_review_only_once_and_export(self):
        draft = self.copy()
        fields = {"copy_id": draft["copy_id"], "daily_budget": 40}
        hdr = {"Idempotency-Key": str(uuid4())}
        plan = self.post("/api/plans", fields, headers=hdr)
        self.assertEqual(plan["status"], "pending_review")
        self.open()
        retry = self.post("/api/plans", fields, headers=hdr)
        self.assertEqual(retry["event"], plan["event"])
        self.assertEqual(len(self.state()["plans"]), 1)
        self.post("/api/plans", {**fields, "daily_budget": 36}, 409, headers=hdr)
        route = f"/api/plans/{plan['plan_id']}"
        self.assertEqual(self.client.get(route + "/export").status_code, 409)
        self.post(route + "/review", {"decision": "approved"})
        self.post(route + "/review", {"decision": "rejected", "note": "重复操作"}, 409)
        self.open()
        self.assertEqual(self.client.get(route + "/export").json()["copy"], draft)

    def test_rejection_and_budget_guard(self):
        fields = {"copy_id": self.copy()["copy_id"], "daily_budget": 35}
        self.post("/api/plans", {**fields, "daily_limit": 80}, 422)
        self.post("/api/plans", {**fields, "daily_budget": True}, 422)
        self.post("/api/plans", {**fields, "copy_id": "unknown"}, 409)
        over = self.post("/api/plans", {**fields, "daily_budget": 45})
        self.assertNotIn("event", over)
        self.post(f"/api/plans/{over['plan_id']}/review", {"decision": "approved"}, 409)
        target = self.post("/api/plans", fields)
        url = f"/api/plans/{target['plan_id']}/review"
        self.post(url, {"decision": "rejected"}, 422)
        self.assertEqual(
            self.post(url, {"decision": "rejected", "note": "需修改素材"})["status"], "rejected"
        )

    def test_a2a_jsonrpc_card_and_result(self):
        self.assertIn("prepare_plan", self.client.get("/.well-known/agent-card.json").text)

        def rpc(method, params):
            payload = {"id": 1, "jsonrpc": "2.0", "method": method, "params": params}
            return self.post("/a2a", payload, headers={"A2A-Version": "1.0"})["result"]

        data = {"copy_id": self.copy()["copy_id"], "daily_budget": 35}
        task = rpc(
            "SendMessage",
            {
                "message": {
                    "messageId": str(uuid4()),
                    "role": "ROLE_USER",
                    "parts": [{"mediaType": "application/json", "data": data}],
                }
            },
        )["task"]
        record = rpc("GetTask", {"id": task["id"]})
        self.assertEqual(record["status"]["state"], "TASK_STATE_COMPLETED")
        result = record["artifacts"][0]["parts"][0]["data"]
        self.assertEqual(result["status"], "pending_review")
        self.assertEqual(result["task_id"], task["id"])

    def test_failed_delivery_retry_uses_same_event(self):
        self.open("amqp://test.invalid/")
        fields = {"copy_id": self.copy()["copy_id"], "daily_budget": 35}
        with patch("cupdesk.planning.deliver", side_effect=OSError()):
            plan = self.post("/api/plans", fields)
        self.assertEqual(plan["delivery"], "retry")
        url = f"/api/plans/{plan['plan_id']}"
        self.post(url + "/review", {"decision": "approved"}, 409)
        self.open("amqp://test.invalid/")
        with patch("cupdesk.planning.deliver", new_callable=AsyncMock) as send:
            row = self.post(url + "/retry", {})
            self.assertEqual(row["event"], plan["event"])
            self.assertEqual(row["delivery"], "ready")
            self.post(url + "/retry", {})
            send.assert_awaited_once()

    @unittest.skipUnless(os.getenv("CUPDESK_TEST_AMQP_URL"), "需要独立 RabbitMQ 测试连接")
    def test_live_notification_and_approval(self):
        self.open(os.environ["CUPDESK_TEST_AMQP_URL"])
        plan = self.post("/api/plans", {"copy_id": self.copy()["copy_id"], "daily_budget": 35})
        self.assertEqual(plan["transport"], "RabbitMQ")
        self.assertEqual(plan["delivery"], "ready")
        row = self.post(f"/api/plans/{plan['plan_id']}/review", {"decision": "approved"})
        self.assertEqual(row["status"], "approved")

    def test_metrics_update_and_window_checks(self):
        body = {
            "start": "2026-03-02",
            "previous": {"clicks": 200, "attributed_orders": 13},
            "current": {"clicks": 300, "attributed_orders": 12},
        }
        report = self.post("/api/report", body)
        self.assertEqual(report["cvr_pp"], -2.5)
        self.post("/api/report", {**body, "start": "2026-03-03"}, 422)
        body["current"]["clicks"] = 0
        self.post("/api/report", body, 422)
        body["current"]["attributed_orders"] = 0
        self.assertIsNone(self.post("/api/report", body)["cvr_pp"])
        self.open()
        self.assertEqual(self.state()["report"]["weeks"][1]["clicks"], 0)

    def test_atomic_writes_and_rollback(self):
        self.copy()
        ws = Workspace(
            self.path,
            {
                "product": {},
                "facts": {},
                "ads": {"input": {}},
                "content": {"input": {}},
                "analytics": {"input": {}},
            },
        )
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda n: ws.append("tickets", {"num": n}), range(12)))
        self.assertEqual(len(self.state()["tickets"]), 0)
        self.open()
        self.assertEqual(len(self.state()["tickets"]), 12)
        with (
            patch("cupdesk.workspace.os.replace", side_effect=OSError()),
            self.assertRaises(OSError),
        ):
            ws.append("tickets", {"num": 999})
        self.assertEqual(len(ws.snapshot()["tickets"]), 12)
        self.open()
        self.assertEqual(len(self.state()["tickets"]), 12)
