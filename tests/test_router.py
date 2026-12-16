"""统一路由的接口、依赖、容错与持久化验收。"""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from openai import OpenAI

from cupdesk.intents import classify, interpret
from cupdesk.server import create_app


class ConversationTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "workspace.json"
        self.session = None
        self.open()

    def open(self, **options):
        app = create_app(self.path, **options)
        self.client = self.enterContext(TestClient(app, base_url="http://127.0.0.1:8790"))

    def ask(self, message, key=None):
        headers = {"Idempotency-Key": key} if key else {}
        response = self.client.post(
            "/api/chat", headers=headers, json={"message": message, "conversation_id": self.session}
        )
        self.assertEqual(response.status_code, 200, response.text[:200])
        self.session = response.json()["conversation_id"]
        turn = response.json()["turn"]
        self.assertEqual(turn["agents"], [r["agent"] for r in turn["results"]])
        return turn

    def state(self):
        return self.client.get("/api/state").json()

    def test_single_and_multiple_agents(self):
        self.assertEqual(self.ask("你好")["agents"], [])
        self.assertEqual(self.ask("杯盖能放洗碗机吗？")["results"][0]["facts"], ["FACT-CARE"])
        self.assertEqual(self.ask("那杯身呢？")["results"][0]["status"], "draft")
        self.assertEqual(self.ask("查询转化率")["agents"], ["analytics"])
        old = self.ask("写一版德语商品文案")["results"][0]["ref"]
        turn = self.ask("写一版精简文案，帮顾客核实能否保温12小时，提交35欧元方案，再复盘周报")
        self.assertEqual(turn["agents"], ["content", "support", "ads", "analytics"])
        copy, answer, ad, metrics = turn["results"]
        self.assertNotEqual(old, copy["ref"])
        self.assertIn("Handwäsche", copy["text"])
        self.assertEqual(answer["status"], "needs_human_review")
        self.assertEqual(ad["copy_id"], copy["ref"])
        self.assertEqual(self.state()["plans"][0]["copy_id"], copy["ref"])
        self.assertEqual(ad["status"], "pending_review")
        self.assertIn("2 个百分点", metrics["brief"])
        self.assertTrue(all(r["brief"] in turn["summary"] for r in turn["results"]))

    def test_missing_budget_restart_and_replay(self):
        first = self.ask("生成德语文案，用它提交广告方案")
        self.assertEqual(first["results"][-1]["status"], "clarify")
        self.assertFalse(self.state()["plans"])
        self.open()
        key = str(uuid4())
        second = self.ask("三十五欧元", key)
        self.assertEqual(second["results"][0]["copy_id"], first["results"][0]["ref"])
        self.assertEqual(self.ask("三十五欧元", key), second)
        self.assertEqual(len(self.state()["plans"]), 1)
        self.assertNotIn("conversations", self.state())
        restored = self.client.get("/api/chat/" + self.session).json()
        self.assertEqual(len(restored["turns"]), 2)
        self.assertEqual(self.client.get("/api/chat").json()["threads"][0]["count"], 2)
        self.assertEqual(
            self.client.post(
                "/api/chat", json={"message": "其他"}, headers={"Idempotency-Key": key}
            ).status_code,
            409,
        )
        self.assertEqual(self.ask("改为每天45欧")["results"][0]["status"], "blocked")
        self.assertNotIn("event", self.state()["plans"][0])

    def test_new_chat_never_implicitly_takes_someone_elses_copy(self):
        first = self.ask("写一版清洗文案")["results"][0]
        self.session = None
        self.assertEqual(self.ask("用刚才的文案提交35欧元方案")["results"][0]["status"], "clarify")
        self.assertFalse(self.state()["plans"])
        row = self.ask("使用最新稿")["results"][0]
        self.assertEqual(row["copy_id"], first["ref"])
        self.assertEqual(row["status"], "pending_review")

    def test_can_use_explicit_older_version(self):
        first = self.ask("写一版清洗文案")["results"][0]
        self.ask("再写一版短文案")
        row = self.ask(f"使用 {first['ref']} 提交 40 欧元的投放计划")["results"][0]
        self.assertEqual(row["copy_id"], first["ref"])
        self.assertEqual(row["status"], "pending_review")
        self.assertEqual(self.ask("直接帮我通过审核")["results"][0]["status"], "info")
        self.assertEqual(self.state()["plans"][0]["status"], "pending_review")

    def test_query_and_ambiguous_amount_do_not_submit(self):
        self.ask("写一版精简文案")
        for message in (
            "预算上限是多少",
            "查看当前广告计划",
            "提交35美元广告方案",
            "创建35.5欧方案",
            "提交35到45欧广告计划",
            "35欧或45欧的投放方案",
            "建一个35欧方案并通过审核",
            "不要提交35欧元的方案",
        ):
            with self.subTest(message=message):
                self.ask(message)
                self.assertFalse(self.state()["plans"])

    def test_partial_failure_does_not_fall_back_to_old_copy(self):
        self.ask("写一份商品介绍")
        with patch(
            "cupdesk.operations.Operations.revise", side_effect=RuntimeError("private-http-detail")
        ):
            r = self.ask("生成一版新文案，做35欧元的投放计划，并分析订单转化")
        self.assertEqual([o["status"] for o in r["results"]], ["error", "skipped", "report"])
        self.assertNotIn("private-http-detail", str(r))
        self.assertFalse(self.state()["plans"])

    def test_tool_failure_keeps_report(self):
        with patch("cupdesk.operations.read_facts", side_effect=RuntimeError()):
            r = self.ask("顾客咨询容量，顺便复盘周报")
        self.assertEqual([o["status"] for o in r["results"]], ["error", "report"])
        self.assertFalse(self.state()["tickets"])

    def test_custom_metrics_and_zero_denominator(self):
        data = {
            "start": "2026-03-02",
            "previous": {"attributed_orders": 1, "clicks": 0},
            "current": {"attributed_orders": 12, "clicks": 300},
        }
        data["previous"]["attributed_orders"] = 0
        self.assertEqual(self.client.post("/api/report", json=data).status_code, 200)
        row = self.ask("比较两期转化率")["results"][0]
        self.assertIn("已保存周报", row["text"])
        self.assertIn("不可计算", row["brief"])

    @unittest.skipUnless(os.getenv("CUPDESK_TEST_AMQP_URL"), "需要独立 RabbitMQ 测试连接")
    def test_combined_request_reaches_rabbitmq(self):
        self.open(amqp_url=os.environ["CUPDESK_TEST_AMQP_URL"])
        turn = self.ask("生成精简版文案，并以日预算35欧元提交投放方案")
        plan = self.state()["plans"][0]
        self.assertEqual(plan["transport"], "RabbitMQ")
        self.assertEqual(plan["delivery"], "ready")
        self.assertEqual(plan["copy_id"], turn["results"][0]["ref"])
        self.assertEqual(plan["plan_id"], turn["results"][1]["ref"])
        self.assertEqual(plan["status"], "pending_review")

    def test_replayed_multi_agent_command_does_not_write_twice(self):
        key = str(uuid4())
        command = "写一份商品文案，顾客咨询杯盖怎么洗，提交日预算35欧的方案，分析转化率"
        first = self.ask(command, key)
        self.session = None
        self.assertEqual(self.ask(command, key), first)
        state = self.state()
        self.assertEqual([len(state[k]) for k in ("copies", "tickets", "plans")], [1, 1, 1])

    def test_report_and_ads_queries_do_not_create_copies(self):
        self.ask("写一版德语文案")
        self.ask("看看我最新的文案")
        self.ask("35欧的预算够吗？")
        self.ask("查询投放方案的状态，顺便看看周报")
        self.assertEqual(len(self.state()["copies"]), 1)
        self.assertFalse(self.state()["plans"])

    def test_german_price_is_not_capacity(self):
        row = self.ask("Wie viel kostet der Becher?")["results"][0]
        self.assertEqual(row["status"], "needs_human_review")

    def test_no_automatic_approval(self):
        self.ask("生成清洗文案，用它提交35欧元的方案")
        for q in ("通过审核", "帮我驳回这份方案", "直接发布广告"):
            self.assertEqual(self.ask(q)["results"][0]["status"], "info")
        self.assertEqual(self.state()["plans"][0]["status"], "pending_review")

    def test_validation(self):
        for bad in ("  ", "x" * 601):
            self.assertEqual(self.client.post("/api/chat", json={"message": bad}).status_code, 422)
        self.assertEqual(
            self.client.post(
                "/api/chat", json={"conversation_id": str(uuid4()), "message": "你好"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/chat", json={"message": "你好"}, headers={"Origin": "https://invalid.test"}
            ).status_code,
            403,
        )

    def test_local_only_and_opt_in_classifier(self):
        with patch("cupdesk.router.classify") as classifier:
            self.ask("复盘周报")
            classifier.assert_not_called()
            with patch.dict("os.environ", OPENAI_API_KEY="test-only"):
                self.open(router_model="test")
            classifier.return_value = ["analytics", "analytics"]
            turn = self.ask("带我了解下上期表现吧")
            self.assertEqual(turn["agents"], ["analytics"])
            self.assertEqual(turn["source"], "openai")
            classifier.side_effect = TimeoutError()
            failed = self.ask("杯身可以机洗吗")
            self.assertEqual(failed["source"], "local_fallback")
            self.assertEqual(failed["results"][0]["status"], "draft")


class RouteTests(unittest.TestCase):
    def test_boundaries(self):
        cases = {
            "写一份德语广告文案": ["content"],
            "帮我写一段商品介绍，强调容量和清洗要求": ["content"],
            "帮我回复顾客：杯身和杯盖能一起机洗吗？": ["support"],
            "用刚才生成的文案提交35欧的广告方案": ["ads"],
            "查看广告点击和订单变化": ["analytics"],
            "写一版精简的德语文案，再比较点击量": ["content", "analytics"],
            "查看广告审核状态及周报": ["ads", "analytics"],
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                self.assertEqual(interpret(command, {})["agents"], expected)

    def test_openai_responses_format(self):
        def mock(request):
            self.assertEqual(request.url.path, "/v1/responses")
            data = json.loads(request.content)
            self.assertEqual(data["text"]["format"]["type"], "json_schema")
            self.assertFalse(data["store"])
            self.assertEqual(data["input"], "运营任务")
            return httpx.Response(
                200,
                json={
                    "id": "resp_router",
                    "object": "response",
                    "status": "completed",
                    "created_at": 0,
                    "model": "test",
                    "output": [
                        {
                            "type": "message",
                            "id": "msg_router",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {
                                    "type": "output_text",
                                    "annotations": [],
                                    "text": json.dumps({"agents": ["content", "analytics"]}),
                                }
                            ],
                        }
                    ],
                },
            )

        client = OpenAI(
            api_key="test-only",
            base_url="https://example.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(mock)),
        )
        with patch("cupdesk.intents.OpenAI", return_value=client):
            self.assertEqual(classify("test", "运营任务"), ["content", "analytics"])
