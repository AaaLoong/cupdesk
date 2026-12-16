"""使用真实 SDK 和本地 HTTP 传输校验向量检索，不发送外部请求。"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from openai import AsyncOpenAI

from cupdesk.knowledge import SOURCE
from cupdesk.server import create_app
from cupdesk.vectors import FactIndex


class FactIndexTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalidates_when_facts_or_sku_change(self):
        facts = json.loads(SOURCE.read_text("utf-8"))["facts"]
        index = FactIndex("test-embedding")
        batch = [[1.0, 0.0], [0.0, 1.0], [1.0, 0.0]]
        with patch("cupdesk.vectors._embed", side_effect=[batch, batch, batch]) as embed:
            for sku, ml in [("A", 450), ("A", 500), ("B", 500)]:
                facts["FACT-VOL"]["capacity_ml"] = ml
                self.assertEqual(await index.search(sku, facts, "能装几口？"), "FACT-VOL")
                texts = embed.await_args.args[1]
                self.assertEqual(len(texts), 3)
                self.assertIn(str(ml), texts[0])


class VectorApiTests(unittest.TestCase):
    question = "这只杯子能盛下多少饮料？"

    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(root) / "workspace.json"
        self.calls = []
        self.rows = [[3, 0, 0], [0, 5, 0], [7, 0, 0]]
        self.enterContext(patch.dict(os.environ, {"OPENAI_API_KEY": "test-only"}))
        self.sdk = self.enterContext(patch("cupdesk.vectors.AsyncOpenAI", side_effect=self.client))

    def client(self, **opts):
        return AsyncOpenAI(
            **opts,
            api_key="test-only",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.respond)),
        )

    def respond(self, request):
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.url.path, "/v1/embeddings")
        self.assertEqual(request.headers["Authorization"], "Bearer test-only")
        payload = json.loads(request.content)
        self.assertEqual(payload["model"], "test-embedding")
        self.assertEqual(payload["encoding_format"], "float")
        self.calls.append(payload["input"])
        # 故意打乱顺序，防止按数组位置把证据与问题错配。
        return httpx.Response(
            200,
            json={
                "object": "list",
                "model": "test-embedding",
                "data": [
                    {"object": "embedding", "index": i, "embedding": v}
                    for i, v in reversed(list(enumerate(self.rows)))
                ],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            },
        )

    def start(self, model="test-embedding"):
        app = create_app(self.path, embedding_model=model)
        return self.enterContext(TestClient(app, base_url="http://127.0.0.1:8790"))

    def ask(self, c, q=None):
        reply = c.post("/api/questions", json={"question": q or self.question})
        self.assertEqual(reply.status_code, 200)
        return reply.json()

    def test_blank_is_off_even_if_key_exists(self):
        c = self.start(" ")
        self.assertFalse(c.get("/api/chat").json()["embedding"])
        self.assertEqual(self.ask(c)["status"], "needs_human_review")
        self.assertEqual(self.ask(c, "容量是多少？")["status"], "draft")
        self.sdk.assert_not_called()

    def test_missing_credential(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": ""}),
            self.assertRaisesRegex(ValueError, "OPENAI_API_KEY"),
        ):
            create_app(self.path, embedding_model="test-embedding")

    def test_exact_and_unsupported_questions_do_not_call_embeddings(self):
        c = self.start()
        self.assertEqual(self.ask(c, "杯盖怎么洗？")["retrieval"], "keyword")
        for text in ("能保温12小时吗？", "Wie viel kostet der Becher?", "能机洗吗，能保冷吗？"):
            reply = self.ask(c, text)
            self.assertEqual(reply["status"], "needs_human_review")
            self.assertFalse(reply["answer_de"])
        self.sdk.assert_not_called()

    def test_cold_and_warm_retrieval(self):
        c = self.start()
        self.assertTrue(c.get("/api/state").json()["embedding"])
        first = self.ask(c)
        self.assertEqual(first["fact_ids"], ["FACT-VOL"])
        self.assertIn("450 ml", first["answer_de"])
        self.assertEqual(first["retrieval"], "vector")
        self.assertEqual(len(self.calls[0]), 3)
        self.assertEqual(self.calls[0][-1], self.question)
        self.rows = [[0, 8, 0]]
        second = self.ask(c, "如何打理这个随行杯？")
        self.assertEqual(second["fact_ids"], ["FACT-CARE"])
        self.assertIn("von Hand", second["answer_de"])
        self.assertEqual(self.calls[1], ["如何打理这个随行杯？"])
        self.assertNotIn("embedding", self.path.read_text("utf-8"))

    def test_weak_or_ambiguous_evidence(self):
        c = self.start()
        self.rows[-1] = [0, 0, 1]
        self.assertEqual(self.ask(c)["status"], "needs_human_review")
        self.rows = [[1, 1, 0]]
        reply = self.ask(c)
        self.assertEqual(reply["fact_ids"], [])
        self.assertEqual(reply["status"], "needs_human_review")

    def test_malformed_results_are_not_cached(self):
        c = self.start()
        for value in ([[0, 0], [0, 1], [1, 1]], [[1, 0], [0, 1], [1]], [[1, 0], [0, 1]]):
            self.rows = value
            result = self.ask(c)
            self.assertEqual(result["status"], "needs_human_review")
            self.assertEqual(result["retrieval"], "unavailable")
        self.rows = [[1, 0], [0, 1], [1, 0]]
        self.assertEqual(self.ask(c)["status"], "draft")
        self.assertEqual([len(row) for row in self.calls], [3, 3, 3, 3])

    def test_vector_selection_through_router(self):
        c = self.start()
        r = c.post("/api/chat", json={"message": self.question})
        output = r.json()["turn"]["results"][0]
        self.assertEqual(output["agent"], "support")
        self.assertEqual(output["retrieval"], "vector")
        self.assertEqual(output["facts"], ["FACT-VOL"])
        self.assertIn("450 ml", output["text"])

    def test_timeout_does_not_claim_missing_facts(self):
        c = self.start()
        with patch("cupdesk.vectors._embed", new_callable=AsyncMock, side_effect=TimeoutError()):
            row = self.ask(c)
        self.assertEqual(row["status"], "needs_human_review")
        self.assertIn("暂不可用", row["explanation"])
        self.assertFalse(row["answer_de"])
