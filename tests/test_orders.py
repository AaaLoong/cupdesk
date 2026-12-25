"""跨 SKU 订单、分包签收、售后回执、归因与批量录入。"""

import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from cupdesk.accounts import Accounts
from cupdesk.knowledge import SOURCE
from cupdesk.maintenance import backup, restore
from cupdesk.orders import install_orders, lookup_order, sales_rows
from cupdesk.workspace import Conflict, Workspace

TODAY = datetime.now(ZoneInfo("Europe/Berlin")).date()
DAY = TODAY.isoformat()
EARLY = (TODAY - timedelta(days=20)).isoformat()
YESTERDAY = (TODAY - timedelta(days=1)).isoformat()


def open_app(accounts, catalog):
    app = FastAPI()

    @app.middleware("http")
    async def test_identity(request: Request, call_next):
        role = request.headers.get("test-role", "operator")
        request.state.sku = request.headers.get("test-sku", "CUP-450")
        request.state.user = {"role": role, "username": "test-" + role}
        return await call_next(request)

    @app.exception_handler(ValueError)
    async def errors(request, exc):
        return JSONResponse({"error": str(exc)}, 409 if isinstance(exc, Conflict) else 422)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"error": "missing"}, 404)

    app.state.check_plan = Mock(return_value=None)
    app.state.unit_cost = Mock(side_effect=lambda sku: 700 if sku == "CUP-450" else None)
    install_orders(app, accounts, catalog)
    return app


class Orders(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.data = self.root / "data"
        self.accounts = Accounts(self.data)
        with self.accounts.db() as db:
            db.execute("CREATE TABLE products(sku TEXT PRIMARY KEY)")
            db.executemany("INSERT INTO products VALUES(?)", [("CUP-450",), ("CUP-800",)])
        sample = json.loads(SOURCE.read_text("utf-8"))
        self.catalog = SimpleNamespace(apps={})
        for sku in ("CUP-450", "CUP-800"):
            ws = Workspace(self.data / (sku + ".sqlite3"), sample)
            self.catalog.apps[sku] = SimpleNamespace(state=SimpleNamespace(workspace=ws))
        self.app = open_app(self.accounts, self.catalog)
        self.client = self.enterContext(TestClient(self.app))
        self.order = {
            "order_id": "DE-1001",
            "paid_at": EARLY,
            "customer_ref": "Gast-25",
            "lines": [
                {
                    "sku": "CUP-450",
                    "quantity": 2,
                    "unit_cents": 2500,
                    "plan_id": "PLAN-A",
                },
                {"sku": "CUP-800", "quantity": 1, "unit_cents": 3000},
            ],
        }
        self.delivered = {
            **self.order,
            "status": "delivered",
            "carrier": "DHL",
            "tracking_no": "DHL-01",
            "shipped_at": YESTERDAY,
            "delivered_at": DAY,
        }
        self.refund = {
            "order_id": "DE-1001",
            "line_id": 1,
            "quantity": 1,
            "kind": "refund",
            "reason": "damaged",
            "evidence": "杯盖破损，已核实照片",
            "refund_cents": 2200,
        }

    def send(self, path, fields, code=200, role="operator", **headers):
        r = self.client.post("/api/" + path, json=fields, headers={"test-role": role, **headers})
        self.assertEqual(r.status_code, code, r.text[:400])
        return r.json()

    def test_lines_plan_cost_cancel_and_duplicate_guard(self):
        self.send("orders", self.order, 403, "reviewer")
        self.send(
            "orders",
            {
                **self.order,
                "lines": [{"sku": "NOT-A-SKU", "quantity": 1, "unit_cents": 20}],
            },
            422,
        )
        self.app.state.check_plan.side_effect = ValueError("计划不在推广期")
        self.send("orders", self.order, 422)
        self.app.state.check_plan.side_effect = None
        row = self.send("orders", self.order)
        self.assertEqual(row["gross_cents"], 8000)
        self.assertEqual(row["currency"], "EUR")
        self.app.state.check_plan.assert_called_with("CUP-450", "PLAN-A", EARLY)
        self.app.state.unit_cost.side_effect = lambda _: 9999
        self.assertEqual(self.send("orders", self.order), row)
        self.send("orders", {**self.order, "customer_ref": "Other"}, 409)
        sale = sales_rows(self.accounts, "CUP-450", EARLY, EARLY)[0]
        self.assertEqual(
            (sale["quantity"], sale["gross_cents"], sale["unit_cost_cents"]),
            (2, 5000, 700),
        )
        self.assertIsNone(sales_rows(self.accounts, "CUP-800", EARLY, DAY)[0]["unit_cost_cents"])
        self.assertFalse(sales_rows(self.accounts, "CUP-450", YESTERDAY, DAY))
        self.assertIsNone(lookup_order(self.accounts, "CUP-001", "DE-1001"))
        self.assertEqual(lookup_order(self.accounts, "CUP-800", "de-1001"), row)
        self.assertEqual(self.client.get("/api/orders?q=Gast").json()["total"], 1)
        cancelled = self.send("orders/DE-1001/cancel", {"note": "顾客取消"})
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertFalse(sales_rows(self.accounts, "CUP-450", EARLY, DAY))
        self.send("orders/DE-1001/cancel", {"note": "重复取消"}, 409)
        self.send("returns", self.refund, 409)

    def test_split_shipments_and_chronology(self):
        self.send("orders", self.order)
        path = "orders/DE-1001"
        self.send("returns", self.refund, 409)
        box = {
            "carrier": "DHL",
            "tracking_no": "DHL001",
            "shipped_at": EARLY,
            "lines": [{"line_id": 1, "quantity": 1}],
        }
        self.send(path + "/ship", {**box, "lines": [*box["lines"], *box["lines"]]}, 422)
        key = {"Idempotency-Key": str(uuid4())}
        first = self.send(path + "/ship", box, **key)
        self.assertEqual(first["status"], "partial")
        self.assertEqual(first, self.send(path + "/ship", box, **key))
        self.send(path + "/ship", {**box, "tracking_no": "DHL002"}, 409, **key)
        self.send(path + "/cancel", {"note": "已发货"}, 409)
        self.send(path + "/ship", box, 409)
        self.send(
            path + "/ship",
            {**box, "tracking_no": "X", "lines": [{"line_id": 1, "quantity": 2}]},
            409,
        )
        route = path + "/shipments/" + first["shipments"][0]["shipment_id"]
        self.send(route + "/track", {"date": YESTERDAY, "note": "转运"})
        self.send(route + "/deliver", {"delivered_at": EARLY}, 422)
        partial = self.send(route + "/deliver", {"delivered_at": DAY})
        self.assertEqual(partial["lines"][0]["available_qty"], 1)
        self.assertEqual(len(partial["shipments"][0]["tracking"]), 3)
        self.send(route + "/track", {"date": DAY, "note": "不允许"}, 409)
        self.send("returns", {**self.refund, "quantity": 2}, 409)
        final = self.send(
            path + "/ship",
            {
                **box,
                "tracking_no": "DHL002",
                "lines": [*box["lines"], {"line_id": 2, "quantity": 1}],
            },
        )
        self.assertEqual(final["status"], "shipped")
        sid = final["shipments"][1]["shipment_id"]
        final = self.send(path + f"/shipments/{sid}/deliver", {"delivered_at": DAY})
        self.assertEqual(final["status"], "delivered")
        self.assertEqual(self.client.get("/api/orders?q=dhl002").json()["total"], 1)
        self.send(path + "/shipments/SHIP-X/deliver", {"delivered_at": DAY}, 404)

    def test_refund_ticket_approval_external_receipt_and_recovery(self):
        self.send("orders", self.delivered)
        ws = self.catalog.apps["CUP-450"].state.workspace
        ws.append("tickets", {"ticket_id": "CS-123"})
        ws.append("tickets", {"ticket_id": "CS-OTHER", "order_id": "DE-1009"})
        claim = {**self.refund, "ticket_id": "CS-123"}
        self.send("returns", {**claim, "refund_cents": 2501}, 422)
        self.send("returns", {**claim, "ticket_id": "CS-X"}, 422)
        self.send("returns", {**claim, "ticket_id": "CS-OTHER"}, 422)
        self.send("returns", claim, 422, **{"test-sku": "CUP-800"})
        key = {"Idempotency-Key": str(uuid4())}
        row = self.send("returns", claim, **key)
        self.assertEqual(self.send("returns", claim, **key), row)
        self.assertEqual(row["assessment"], "eligible")
        self.send("returns", {**claim, "quantity": 2}, 409)
        route = "returns/" + row["return_id"]
        review = {"decision": "approved", "note": "凭证核实"}
        self.send(route + "/complete", {"reference": "TX-1"}, 409)
        self.send(route + "/review", review, 403)
        self.send(route + "/review", review, 200, "reviewer")
        self.send(route + "/review", review, 409, "reviewer")
        self.assertEqual(sales_rows(self.accounts, "CUP-450", EARLY, DAY)[0]["refund_cents"], 0)
        self.send(route + "/complete", {"reference": "TX-1"}, 403, "reviewer")
        done = self.send(route + "/complete", {"reference": "TX-1"})
        self.assertEqual(
            [x["actor"] for x in done["events"]],
            ["test-operator", "test-reviewer", "test-operator"],
        )
        self.assertEqual(
            self.client.get("/api/returns?q=CS-123&status=completed").json()["items"],
            [done],
        )
        self.send(route + "/complete", {"reference": "TX-2"}, 409)
        second = self.send("returns", {**self.refund, "evidence": "另一件也破损"})
        route = "returns/" + second["return_id"]
        self.send(route + "/review", review, 200, "admin")
        self.send(route + "/complete", {"reference": "TX-1"}, 409)
        destination = self.root / "isolated"
        restore(backup(self.data, self.root / "backup"), destination)
        after = Accounts(destination)
        reopened = open_app(after, self.catalog)
        with TestClient(reopened) as client:
            order = client.get("/api/orders/DE-1001").json()
            self.assertEqual(order["refund_cents"], 2200)
        sale = sales_rows(after, "CUP-450", EARLY, DAY)[0]
        self.assertEqual((sale["returned_qty"], sale["refund_cents"]), (1, 2200))

    def test_exchange_rejection_and_manual_verification(self):
        self.send("orders", {**self.delivered, "shipped_at": EARLY, "delivered_at": EARLY})
        exchange = {**self.refund, "kind": "exchange", "refund_cents": 0, "quantity": 2}
        self.send("returns", {**exchange, "refund_cents": 1}, 422)
        first = self.send("returns", exchange)
        self.assertEqual(first["assessment"], "verify")
        self.assertIn("14", first["assessment_note"])
        self.send(
            f"returns/{first['return_id']}/review",
            {"decision": "rejected", "note": "补充材料"},
            200,
            "reviewer",
        )
        row = self.send("returns", {**exchange, "reason": "other"})
        route = "returns/" + row["return_id"]
        self.send(
            route + "/review",
            {"decision": "approved", "note": "特殊情形"},
            200,
            "admin",
        )
        self.send(route + "/complete", {"reference": "EXT1"}, 422)
        self.send(
            route + "/complete",
            {"reference": "EXT1", "carrier": "DHL", "tracking_no": "DHL-01"},
            409,
        )
        self.send(
            route + "/complete",
            {"reference": "EXT1", "carrier": "DHL", "tracking_no": "DHL-02"},
        )
        sale = sales_rows(self.accounts, "CUP-450", EARLY, DAY)[0]
        self.assertEqual((sale["refund_cents"], sale["returned_qty"]), (0, 0))
        self.send("returns", exchange, 409)

    def test_concurrent_requests_cannot_reserve_same_units(self):
        self.send("orders", self.delivered)
        with ThreadPoolExecutor(4) as pool:
            results = list(
                pool.map(
                    lambda i: (
                        self.client.post(
                            "/api/returns",
                            json={**self.refund, "quantity": 2, "evidence": f"证据{i}"},
                        ).status_code
                    ),
                    range(4),
                )
            )
        self.assertCountEqual(results, [200, 409, 409, 409])
        self.assertEqual(self.client.get("/api/returns").json()["total"], 1)

    def test_csv_atomic_preview_import_and_replay(self):
        self.assertIn("unit_cents", self.client.get("/api/orders/template").text)
        csv = (
            "order_id,paid_at,sku,quantity,unit_cents\n"
            + f"DE-1,{DAY},CUP-450,2,2200\nDE-1,{DAY},CUP-800,1,1800\nDE-2,{DAY},CUP-450,1,2250\n"
        )
        invalid = self.send("orders/import", {"csv": csv + f"DE-3,{DAY},UNKNOWN,1,2000\n"})
        self.assertFalse(invalid["valid"])
        self.assertEqual(invalid["created"], 0)
        preview = self.send("orders/preview", {"csv": csv})
        self.assertEqual(preview["created"], 2)
        self.assertEqual(preview["orders"][0]["gross_cents"], 6200)
        self.assertEqual(self.client.get("/api/orders").json()["total"], 0)
        self.assertEqual(self.send("orders/import", {"csv": csv}), preview)
        self.assertEqual(self.send("orders/import", {"csv": csv})["skipped"], 2)
        exported = self.client.get("/api/orders/export").content.decode("utf-8-sig")
        self.assertEqual(self.send("orders/import", {"csv": exported})["skipped"], 2)
        changed = csv.replace("2250", "2251")
        self.assertFalse(self.send("orders/import", {"csv": changed})["valid"])
        self.assertEqual(self.client.get("/api/orders?sku=CUP-800").json()["total"], 1)
        for bad in (
            csv.replace("2250", "2.5"),
            csv.replace("CUP-800", ""),
            "bogus\nxyz",
            "",
            csv.replace("DE-2", "=A1"),
        ):
            self.assertFalse(
                self.send("orders/preview", {"csv": bad}, 200 if bad else 422).get("valid", False)
            )
