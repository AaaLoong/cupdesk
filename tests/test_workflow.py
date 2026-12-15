import asyncio
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI

from cupdesk.model import generate_copy
from cupdesk.rabbitmq import ReviewInbox, deliver
from cupdesk.workflow import run

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def read_sample(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.sample = read_sample("cup-450.json")
        self.event = read_sample("review-requested.v1.json")

    def test_offline_from_inputs_only(self):
        expected = {
            name: self.sample[name].pop("output")
            for name in ("content", "support", "ads", "analytics")
        }
        del self.sample["ads"]["counterexample"]
        with patch("cupdesk.model.OpenAI") as model, patch("aio_pika.connect") as broker:
            self.assertEqual(run(self.sample), {**expected, "review": self.event})
            model.assert_not_called()
            broker.assert_not_called()

    def test_fact_and_question_propagate(self):
        self.sample["facts"]["FACT-VOL"]["capacity_ml"] = 500
        question = "Bleibt der Tee zwölf Stunden heiß?"
        self.sample["support"]["input"]["follow_up_de"] = question
        result = run(self.sample)
        self.assertIn("500 ml", result["content"]["title_de"])
        self.assertEqual(result["support"]["follow_up"]["handoff"]["question_de"], question)
        self.assertEqual(result["support"]["follow_up"]["status"], "needs_human_review")

    def test_changed_evidence_fails_closed(self):
        del self.sample["facts"]["FACT-CARE"]["lid"]
        with self.assertRaisesRegex(ValueError, "清洗依据"):
            run(self.sample)

    def test_approval_boundary_and_no_event_when_blocked(self):
        self.assertEqual(run(self.sample, budget=40)["review"], self.event)
        blocked = run(self.sample, budget=45)
        self.assertNotIn("review", blocked)
        self.assertEqual(blocked["ads"], self.sample["ads"]["counterexample"])
        self.assertEqual(self.sample["ads"]["input"]["daily_budget"], 35)

    def test_wrong_reference(self):
        self.sample["ads"]["input"]["copy_id"] = "OTHER"
        with self.assertRaisesRegex(ValueError, "候选稿"):
            run(self.sample)

    def test_recomputes_metrics(self):
        self.sample["analytics"]["input"]["weeks"][1]["attributed_orders"] = 18
        metrics = run(self.sample)["analytics"]
        self.assertEqual(metrics["order_change"], 6)
        self.assertEqual(metrics["current_cvr_pct"], 6)
        self.assertEqual(metrics["cvr_change_pp"], 0)
        self.assertNotIn("抵消", metrics["conclusion"])

    def test_zero_clicks_and_open_window(self):
        data = self.sample["analytics"]["input"]
        data["windows_closed"] = False
        with self.assertRaisesRegex(ValueError, "观察窗"):
            run(self.sample)
        data["windows_closed"] = True
        data["weeks"][1]["clicks"] = 0
        with self.assertRaisesRegex(ValueError, "点击数"):
            run(self.sample)

    def test_inbox_replay_and_conflict(self):
        inbox = ReviewInbox()
        inbox.accept(self.event)
        inbox.accept(dict(self.event))
        self.assertEqual(len(inbox.records), 1)
        with self.assertRaises(ValueError):
            inbox.accept({**self.event, "plan_id": "OTHER"})

    @unittest.skipUnless(os.getenv("CUPDESK_TEST_AMQP_URL"), "需要独立 RabbitMQ 测试连接")
    def test_rabbitmq_round_trip(self):
        inbox = ReviewInbox()
        for _ in range(2):
            asyncio.run(deliver(self.event, os.environ["CUPDESK_TEST_AMQP_URL"], inbox))
        self.assertEqual(inbox.records, {self.event["event_id"]: self.event})


class ResponsesTests(unittest.TestCase):
    def request(self, content):
        def respond(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(request.url.path, "/v1/responses")
            payload = json.loads(request.content)
            self.assertFalse(payload["store"])
            self.assertEqual(payload["model"], "test-model")
            self.assertEqual(payload["text"]["format"]["type"], "json_schema")
            self.assertTrue(payload["text"]["format"]["strict"])
            self.assertEqual(set(json.loads(payload["input"])), {"original_de", "facts"})
            return httpx.Response(
                200,
                json={
                    "id": "resp_test",
                    "object": "response",
                    "status": "completed",
                    "model": "test-model",
                    "created_at": 0,
                    "output": [
                        {
                            "id": "msg_test",
                            "type": "message",
                            "role": "assistant",
                            "status": "completed",
                            "content": [content],
                        }
                    ],
                },
            )

        sample = read_sample("cup-450.json")
        with OpenAI(
            api_key="test-only",
            base_url="https://example.invalid/v1",
            http_client=httpx.Client(transport=httpx.MockTransport(respond)),
        ) as client:
            return generate_copy(
                "test-model",
                sample["content"]["input"]["original_de"],
                sample["facts"]["FACT-CARE"],
                client=client,
            )

    def test_real_sdk_with_mock_transport(self):
        text = {
            "body": "Der Becherkörper darf in die Spülmaschine.",
            "lid": "Bitte spülen Sie den Deckel von Hand.",
        }
        result = self.request({"type": "output_text", "text": json.dumps(text), "annotations": []})
        self.assertEqual(result, f"{text['body']} {text['lid']}")

    def test_refused_call_cannot_generate_copy(self):
        with self.assertRaisesRegex(ValueError, "未返回完整"):
            self.request({"type": "refusal", "refusal": "No draft"})

    def test_unapproved_text_cannot_generate_copy(self):
        bad = {"body": "12 Stunden heiß", "lid": "Den Deckel bitte von Hand spülen."}
        with self.assertRaises(ValueError):
            self.request({"type": "output_text", "text": json.dumps(bad), "annotations": []})
