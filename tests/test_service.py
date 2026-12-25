"""正式服务经浏览器使用的 HTTP 边界。"""

import secrets
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from cupdesk.accounts import Accounts
from cupdesk.service import create_service

ORIGIN = "https://shop.example.test"


class ServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.password = secrets.token_urlsafe(24)
        Accounts(self.root).add("owner", self.password, "admin")
        self.app = create_service(self.root, ORIGIN)
        self.c = self.client()

    def client(self):
        return self.enterContext(
            TestClient(
                self.app, base_url=ORIGIN, headers={"origin": ORIGIN}, follow_redirects=False
            )
        )

    def login(self, client=None, user="owner", password=None):
        client = client or self.c
        r = client.post(
            "/api/login", json={"username": user, "password": password or self.password}
        )
        self.assertEqual(r.status_code, 200, r.text)
        return r

    def test_public_boundary(self):
        self.assertEqual(self.c.get("/").status_code, 303)
        self.assertIn("Cupdesk", self.c.get("/login").text)
        for url in ["/api/state", "/api/chat", "/api/session", "/api/audit"]:
            self.assertEqual(self.c.get(url).status_code, 401, url)
        self.assertEqual(self.c.get("/healthz").status_code, 200)
        self.assertEqual(self.c.get("/readyz").status_code, 200)
        cookie = self.login().headers["set-cookie"]
        for flag in ("__Host-", "Secure", "HttpOnly", "SameSite=strict"):
            self.assertIn(flag, cookie)
        self.assertEqual(self.c.get("/api/session").json()["role"], "admin")
        self.assertEqual(self.c.get("/api/state").json()["product"]["sku"], "CUP-450")
        self.assertEqual(self.c.post("/a2a", json={}).status_code, 404)
        token = self.c.cookies.get("__Host-cupdesk")
        self.assertEqual(self.c.post("/api/logout", json={}).status_code, 200)
        self.c.cookies.set("__Host-cupdesk", token)
        self.assertEqual(self.c.get("/api/state").status_code, 401)

    def test_boundary_rejects_cross_origin_and_throttles(self):
        auth = {"username": "owner", "password": self.password}
        r = self.c.post("/api/login", json=auth, headers={"Origin": "https://wrong.invalid"})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.c.post("/api/login", content="{}").status_code, 415)
        self.assertEqual(self.c.get("/healthz", headers={"Host": "invalid"}).status_code, 400)
        self.assertEqual(self.c.post("/api/login", json={"x": "z" * 66000}).status_code, 413)
        r = self.c.post(
            "/api/login",
            content=iter([b"x" * 33000] * 2),
            headers={"content-type": "application/json"},
        )
        self.assertEqual(r.status_code, 413)
        for i in range(6):
            r = self.c.post("/api/login", json={**auth, "password": "not-the-password"})
            self.assertEqual(r.status_code, 401)
        self.assertEqual(self.c.post("/api/login", json=auth).status_code, 429)

    def test_roles_revocation_and_audit(self):
        self.login()
        operator, reviewer = self.client(), self.client()
        for name, role, client in (
            ("editor", "operator", operator),
            ("boss", "reviewer", reviewer),
        ):
            body = {"username": name, "password": self.password, "role": role}
            self.assertEqual(self.c.post("/api/users", json=body).status_code, 201)
            self.login(client, name)
        self.assertEqual(operator.get("/api/audit").status_code, 403)
        self.assertEqual(reviewer.post("/api/chat", json={}).status_code, 403)
        copy = operator.post("/api/copies", json={"original_de": "Spülmaschine"}).json()
        plan = operator.post(
            "/api/plans", json={"copy_id": copy["copy_id"], "daily_budget": 29}
        ).json()
        path = "/api/plans/" + plan["plan_id"]
        for ending in ("/review", "/review/"):
            self.assertEqual(
                operator.post(path + ending, json={"decision": "approved"}).status_code, 403
            )
        self.assertEqual(
            reviewer.post(path + "/review", json={"decision": "approved"}).status_code, 200
        )
        self.assertEqual(reviewer.get(path + "/export").status_code, 200)
        a = self.c.get("/api/audit").json()["items"]
        self.assertTrue(any(e["actor"] == "boss" and e["path"] == path + "/review" for e in a))
        self.assertNotIn(self.password, str(a))
        self.assertEqual(
            self.c.post("/api/users/editor/status", json={"enabled": False}).status_code, 200
        )
        self.assertEqual(operator.get("/api/state").status_code, 401)
        self.assertEqual(
            self.c.post("/api/users/owner/status", json={"enabled": False}).status_code, 409
        )
        change = {"password": self.password, "new_password": secrets.token_urlsafe(24)}
        self.assertEqual(self.c.post("/api/password", json=change).status_code, 200)
        self.assertEqual(self.c.get("/api/session").status_code, 401)
        self.login(password=change["new_password"])

    def test_catalog_isolated_and_budget(self):
        self.login()
        item = {
            "sku": "CUP-750",
            "name": "加大通勤杯",
            "capacity_ml": 750,
            "daily_limit": 25,
            "confirm_care": True,
        }
        self.assertEqual(self.c.post("/api/products", json=item).status_code, 201)
        self.assertEqual(self.c.post("/api/products", json=item).status_code, 409)
        self.assertEqual(
            self.c.post("/api/products", json={**item, "sku": "../x"}).status_code, 422
        )
        self.assertEqual(
            self.c.get("/api/state", headers={"X-Cupdesk-SKU": "NONE"}).status_code, 404
        )
        self.c.headers["X-Cupdesk-SKU"] = "CUP-750"
        state = self.c.get("/api/state").json()
        self.assertEqual(state["product"]["name"], item["name"])
        self.assertEqual(state["budget"]["daily_limit"], 25)
        self.assertEqual(state["report"]["weeks"][0]["clicks"], 0)
        self.assertEqual(state["report"]["source"], "empty")
        q = self.c.post("/api/questions", json={"question": "容量多少？"}).json()
        self.assertIn("750 ml", q["answer_de"])
        import uuid

        key = {"Idempotency-Key": str(uuid.uuid4())}

        def create():
            return self.c.post(
                "/api/copies", json={"original_de": "Spülmaschine"}, headers=key
            ).json()

        copy = create()
        self.assertEqual(create()["copy_id"], copy["copy_id"])
        p = self.c.post("/api/plans", json={"copy_id": copy["copy_id"], "daily_budget": 30}).json()
        self.assertEqual(p["status"], "blocked")
        self.c.headers["X-Cupdesk-SKU"] = "CUP-450"
        self.assertEqual(self.c.get("/api/state").json()["copies"], [])
        self.app = create_service(self.root, ORIGIN)
        again = self.client()
        self.login(again)
        res = again.get("/api/state", headers={"X-Cupdesk-SKU": "CUP-750"}).json()
        self.assertEqual(len(res["copies"]), 1)

    def test_environment_requires_origin_and_creates_no_default_admin(self):
        import os
        from unittest.mock import patch

        from cupdesk.service import from_env

        with patch.dict(os.environ, {"CUPDESK_DATA": str(self.root / "live")}, clear=True):
            with self.assertRaises(ValueError):
                from_env()
            os.environ["CUPDESK_ORIGIN"] = ORIGIN
            with TestClient(from_env(), base_url=ORIGIN) as client:
                self.assertEqual(client.get("/readyz").status_code, 503)
            os.environ["CUPDESK_AMQP_URL"] = "amqp://localhost/"
            with self.assertRaises(ValueError):
                from_env()
