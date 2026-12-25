"""演示站必须公开可操作，同时不碰正式站数据。"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from cupdesk.service import from_env

ORIGIN = "https://demo.example.test"


class DemoTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.team = self.root / "team"
        self.team.mkdir()
        (self.team / "control.sqlite3").write_bytes(b"private database")
        console = self.root / "dist"
        (console / "assets").mkdir(parents=True)
        (console / "index.html").write_text("<title>Cupdesk</title>", encoding="utf-8")
        env = {
            "CUPDESK_ORIGIN": ORIGIN,
            "CUPDESK_CONSOLE": str(console),
            "CUPDESK_DATA": str(self.team),
            "CUPDESK_DEMO": "1",
            "CUPDESK_MODEL": "must-not-be-used",
            "CUPDESK_AMQP_URL": "invalid",
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.c = self.enterContext(
            TestClient(
                from_env(), base_url=ORIGIN, headers={"origin": ORIGIN}, follow_redirects=False
            )
        )

    def test_visitor_skips_auth_and_cannot_manage_users(self):
        self.assertEqual(self.c.get("/readyz").status_code, 200)
        for route in ("/", "/orders", "/chat", "/products", "/support", "/analytics"):
            self.assertEqual(self.c.get(route).status_code, 200)
        for route in ("/login", "/settings"):
            self.assertEqual(self.c.get(route).headers["location"], "/")
        me = self.c.get("/api/session")
        self.assertTrue(me.json()["demo"])
        self.assertEqual(me.json()["role"], "demo")
        self.assertNotIn("admin", me.json()["username"])
        self.assertEqual(self.c.get("/api/state").json()["model"], False)
        for route in ("login", "logout", "password", "users", "users/admin/status", "audit"):
            for method in ("get", "post"):
                r = self.c.request(method, "/api/" + route, json={})
                self.assertIn(r.status_code, (403, 404, 405))
        self.assertEqual((self.team / "control.sqlite3").read_bytes(), b"private database")
        self.assertEqual(len(list(self.team.iterdir())), 1)

    def test_demo_isolation_and_reset(self):
        self.c.get("/api/session")
        before = self.c.get("/api/orders").json()["total"]
        self.assertGreater(before, 0)
        body = {"question": "只属于一个演示访客的私人测试问题"}
        self.assertEqual(self.c.post("/api/questions", json=body).status_code, 200)
        self.assertIn(body["question"], self.c.get("/api/state").text)
        old = self.c.cookies.get("__Host-cupdesk-demo")
        self.assertTrue(old)
        self.c.cookies.clear()
        self.assertNotIn(body["question"], self.c.get("/api/state").text)
        second = self.c.cookies.get("__Host-cupdesk-demo")
        self.assertNotEqual(second, old)
        self.c.cookies.clear()
        self.c.cookies.set("__Host-cupdesk-demo", old)
        self.assertIn(body["question"], self.c.get("/api/state").text)
        self.assertEqual(
            self.c.post(
                "/api/demo/reset", json={}, headers={"origin": "https://foreign.invalid"}
            ).status_code,
            403,
        )
        self.assertEqual(self.c.post("/api/demo/reset", json={}).status_code, 200)
        self.assertNotIn(body["question"], self.c.get("/api/state").text)
        self.assertEqual(self.c.get("/api/orders").json()["total"], before)
