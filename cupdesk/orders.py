"""按订单行履约、售后和实收统计。所有销售金额均为欧分，营业日采用柏林日期。"""

import hashlib
import json
from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Query, Request
from fastapi.responses import JSONResponse
from pydantic import AfterValidator, Field, model_validator

from .workspace import Conflict, Form, new_id, stamp

SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY, customer_ref TEXT NOT NULL, paid_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('paid','partial','shipped','delivered','cancelled')),
    payload TEXT NOT NULL, created_at TEXT NOT NULL, actor TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS orders_paid ON orders(paid_at, order_id);
CREATE TABLE IF NOT EXISTS order_lines (
    order_id TEXT NOT NULL REFERENCES orders, line_id INTEGER NOT NULL,
    sku TEXT NOT NULL REFERENCES products(sku), quantity INTEGER NOT NULL CHECK(quantity>0),
    unit_cents INTEGER NOT NULL CHECK(unit_cents>0), plan_id TEXT,
    unit_cost_cents INTEGER CHECK(unit_cost_cents>=0),
    PRIMARY KEY(order_id, line_id)
);
CREATE INDEX IF NOT EXISTS order_items_sku ON order_lines(sku, order_id);
CREATE TABLE IF NOT EXISTS shipments (
    shipment_id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders,
    carrier TEXT NOT NULL COLLATE NOCASE, tracking_no TEXT NOT NULL COLLATE NOCASE,
    shipped_at TEXT NOT NULL, delivered_at TEXT,
    UNIQUE(carrier,tracking_no), UNIQUE(shipment_id,order_id)
);
CREATE INDEX IF NOT EXISTS shipments_order ON shipments(order_id);
CREATE TABLE IF NOT EXISTS shipment_lines (
    shipment_id TEXT NOT NULL, order_id TEXT NOT NULL, line_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity>0), PRIMARY KEY(shipment_id,line_id),
    FOREIGN KEY(shipment_id,order_id) REFERENCES shipments(shipment_id,order_id),
    FOREIGN KEY(order_id,line_id) REFERENCES order_lines(order_id,line_id)
);
CREATE INDEX IF NOT EXISTS shipment_items ON shipment_lines(order_id,line_id);
CREATE TABLE IF NOT EXISTS order_returns (
    return_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, line_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity>0), kind TEXT NOT NULL CHECK(kind IN ('refund','exchange')),
    refund_cents INTEGER NOT NULL CHECK(refund_cents>=0), reason TEXT NOT NULL,
    evidence TEXT NOT NULL, ticket_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected','completed')),
    assessment TEXT NOT NULL, assessment_note TEXT NOT NULL, created_at TEXT NOT NULL,
    review_note TEXT, reference TEXT COLLATE NOCASE UNIQUE, carrier TEXT COLLATE NOCASE,
    tracking_no TEXT COLLATE NOCASE, UNIQUE(carrier,tracking_no),
    FOREIGN KEY(order_id,line_id) REFERENCES order_lines(order_id,line_id)
);
CREATE INDEX IF NOT EXISTS returns_order ON order_returns(order_id,line_id,status);
CREATE INDEX IF NOT EXISTS returns_ticket ON order_returns(ticket_id);
CREATE TABLE IF NOT EXISTS order_events (
    id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders,
    return_id TEXT REFERENCES order_returns, shipment_id TEXT REFERENCES shipments,
    actor TEXT NOT NULL, action TEXT NOT NULL, at TEXT NOT NULL, event_date TEXT, note TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS events_order ON order_events(order_id,id);
CREATE INDEX IF NOT EXISTS events_return ON order_events(return_id,id);
CREATE TABLE IF NOT EXISTS order_requests (
    token TEXT PRIMARY KEY, actor TEXT NOT NULL, fingerprint TEXT NOT NULL, response TEXT NOT NULL
);
COMMIT;
"""


def _today():
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def _past(value):
    if date.fromisoformat(value) > _today():
        raise ValueError("不能登记未来日期。")
    return value


Day = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"), AfterValidator(_past)]
Code = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")]
OrderID = Annotated[Code, AfterValidator(str.upper)]
Quantity = Annotated[int, Field(strict=True, ge=1, le=10000)]
LineID = Annotated[int, Field(strict=True, ge=1, le=100)]
Carrier = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[^=+@\-\s\p{C}][^\p{C}]*$")]


class OrderLine(Form):
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,31}$")
    quantity: Quantity
    unit_cents: int = Field(strict=True, ge=1, le=100_000_000)
    plan_id: Code | None = None


class OrderInput(Form):
    order_id: OrderID
    source_ticket_id: Code | None = None
    customer_ref: str = Field(default="", max_length=100, pattern=r"^$|^[^=+@\-\s\p{C}][^\p{C}]*$")
    paid_at: Day
    status: Literal["paid", "shipped", "delivered"] = "paid"
    carrier: Carrier | None = None
    tracking_no: Code | None = None
    shipped_at: Day | None = None
    delivered_at: Day | None = None
    lines: list[OrderLine] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def fulfillment(self):
        shipping = (self.carrier, self.tracking_no, self.shipped_at)
        if self.status == "paid" and any(shipping):
            raise ValueError("待发货订单不能带发货信息。")
        if self.status != "paid" and not all(shipping):
            raise ValueError("请提供承运商、运单号和发货日期。")
        if (self.status == "delivered") != bool(self.delivered_at):
            raise ValueError("仅已签收订单需要签收日期。")
        if self.shipped_at and self.shipped_at < self.paid_at:
            raise ValueError("发货不能早于支付。")
        if self.delivered_at and self.delivered_at < self.shipped_at:
            raise ValueError("签收不能早于发货。")
        return self


class ShipmentItem(Form):
    line_id: LineID
    quantity: Quantity


class Shipment(Form):
    carrier: Carrier
    tracking_no: Code
    shipped_at: Day
    lines: list[ShipmentItem] = Field(min_length=1, max_length=100)


class Note(Form):
    note: str = Field(min_length=1, max_length=500)


class Tracking(Note):
    date: Day


class Delivery(Form):
    delivered_at: Day


class ReturnInput(Form):
    order_id: OrderID
    line_id: LineID
    quantity: Quantity
    kind: Literal["refund", "exchange"]
    refund_cents: int = Field(default=0, strict=True, ge=0, le=1_000_000_000_000)
    reason: Literal["damaged", "wrong_item", "quality", "changed_mind", "other"]
    evidence: str = Field(min_length=1, max_length=1000)
    ticket_id: Code | None = None

    @model_validator(mode="after")
    def amount(self):
        if (self.kind == "refund") != (self.refund_cents > 0):
            raise ValueError("退款金额应为正数，换货金额应为零。")
        return self


class Review(Note):
    decision: Literal["approved", "rejected"]


class Completion(Form):
    reference: Code
    carrier: Carrier | None = None
    tracking_no: Code | None = None
    note: str = Field(default="", max_length=500)


class CSVInput(Form):
    csv: str = Field(min_length=1, max_length=65536)


# 退款与退货件数按实际登记外部回执的售后计算。已换货仍保留销售收入与件数。
REFUNDS = """
    COALESCE((SELECT sum(r.refund_cents) FROM order_returns r
              WHERE r.order_id=l.order_id AND r.line_id=l.line_id AND r.status='completed'),0)
        AS refund_cents,
    COALESCE((SELECT sum(r.quantity) FROM order_returns r
              WHERE r.order_id=l.order_id AND r.line_id=l.line_id
                AND r.status='completed' AND r.kind='refund'),0) AS returned_qty
"""


def sales_rows(accounts, sku, start, end):
    """按支付日归集，已取消订单不参与。后续完成的退款追溯至原支付区间。"""
    with accounts.db() as db:
        rows = db.execute(
            f"""
            SELECT o.order_id,l.line_id,l.sku,l.plan_id,o.paid_at,l.quantity,l.unit_cost_cents,
                   l.quantity*l.unit_cents AS gross_cents,o.status,{REFUNDS}
            FROM order_lines l JOIN orders o USING(order_id)
            WHERE l.sku=? AND o.paid_at BETWEEN ? AND ? AND o.status<>'cancelled'
            ORDER BY o.paid_at,o.order_id,l.line_id
        """,
            (sku, start, end),
        )
        return [dict(r) for r in rows]


def _event(db, order_id, actor, action, note, *, shipment=None, return_id=None, day=None):
    db.execute(
        """
        INSERT INTO order_events(order_id,return_id,shipment_id,actor,action,at,event_date,note)
        VALUES(?,?,?,?,?,?,?,?)
    """,
        (order_id, return_id, shipment, actor, action, stamp(), day, note),
    )


def _head(db, order_id):
    row = db.execute(
        """
        SELECT order_id,customer_ref,paid_at,status,created_at,actor,
               json_extract(payload,'$.source_ticket_id') AS source_ticket_id
        FROM orders WHERE order_id=?
    """,
        (order_id,),
    ).fetchone()
    if not row:
        raise KeyError("订单不存在。")
    return dict(row)


def _lines(db, order_id):
    rows = db.execute(
        f"""
        SELECT l.*,l.quantity*l.unit_cents AS gross_cents,{REFUNDS},
               COALESCE((SELECT sum(r.quantity) FROM order_returns r WHERE r.order_id=l.order_id
                         AND r.line_id=l.line_id AND r.status<>'rejected'),0) AS reserved,
               COALESCE(sum(s.quantity),0) AS shipped_qty,
               COALESCE(sum(CASE WHEN p.delivered_at IS NOT NULL THEN s.quantity END),0) AS delivered_qty,
               min(p.delivered_at) AS first_delivery,max(p.delivered_at) AS last_delivery
        FROM order_lines l
        LEFT JOIN shipment_lines s USING(order_id,line_id)
        LEFT JOIN shipments p ON p.shipment_id=s.shipment_id
        WHERE l.order_id=? GROUP BY l.line_id ORDER BY l.line_id
    """,
        (order_id,),
    )
    for row in rows:
        line = dict(row)
        line["available_qty"] = line["delivered_qty"] - line.pop("reserved")
        yield line


RETURN_SQL = """
    SELECT r.*,l.sku,l.unit_cents FROM order_returns r
    JOIN order_lines l USING(order_id,line_id)
"""


def _return(db, return_id):
    row = db.execute(RETURN_SQL + " WHERE r.return_id=?", (return_id,)).fetchone()
    if not row:
        raise KeyError("售后记录不存在。")
    events = db.execute("SELECT * FROM order_events WHERE return_id=? ORDER BY id", (return_id,))
    return {**row, "events": [dict(event) for event in events]}


def _order(db, order_id):
    order = _head(db, order_id)
    lines = list(_lines(db, order_id))
    events = [
        dict(row)
        for row in db.execute(
            "SELECT * FROM order_events WHERE order_id=? ORDER BY id", (order_id,)
        )
    ]
    packages = {
        r["shipment_id"]: {**r, "lines": [], "tracking": []}
        for r in db.execute("SELECT * FROM shipments WHERE order_id=? ORDER BY rowid", (order_id,))
    }
    for item in db.execute(
        "SELECT * FROM shipment_lines WHERE order_id=? ORDER BY line_id", (order_id,)
    ):
        packages[item["shipment_id"]]["lines"].append(
            {"line_id": item["line_id"], "quantity": item["quantity"]}
        )
    returns = {
        r["return_id"]: {**r, "events": []}
        for r in db.execute(RETURN_SQL + " WHERE r.order_id=? ORDER BY r.rowid DESC", (order_id,))
    }
    for event in events:
        if sid := event["shipment_id"]:
            packages[sid]["tracking"].append({"date": event["event_date"], "note": event["note"]})
        if rid := event["return_id"]:
            returns[rid]["events"].append(event)
    return {
        **order,
        "currency": "EUR",
        "gross_cents": sum(l["gross_cents"] for l in lines),
        "refund_cents": sum(l["refund_cents"] for l in lines),
        "lines": lines,
        "shipments": list(packages.values()),
        "returns": list(returns.values()),
        "events": events,
    }


def lookup_order(accounts, sku, order_id):
    with accounts.db() as db:
        db.execute("BEGIN")
        order_id = order_id.strip().upper()
        if not db.execute(
            "SELECT 1 FROM order_lines WHERE order_id=? AND sku=?", (order_id, sku)
        ).fetchone():
            return None
        return _order(db, order_id)


def _check_tracking(db, carrier, number):
    if db.execute(
        """
        SELECT 1 FROM shipments WHERE carrier=? AND tracking_no=?
        UNION ALL SELECT 1 FROM order_returns WHERE carrier=? AND tracking_no=?
    """,
        (carrier, number, carrier, number),
    ).fetchone():
        raise Conflict("该承运商的运单号已登记。")


def _validate_order(db, body, check_plan):
    old = db.execute("SELECT payload FROM orders WHERE order_id=?", (body.order_id,)).fetchone()
    if old:
        if json.loads(old[0]) != body.model_dump():
            raise Conflict("该订单号已用于其他内容。")
        return False
    for line in body.lines:
        if not db.execute("SELECT 1 FROM products WHERE sku=?", (line.sku,)).fetchone():
            raise ValueError(f"商品 {line.sku} 未登记。")
        if line.plan_id:
            check_plan(line.sku, line.plan_id, body.paid_at)
    if body.tracking_no:
        _check_tracking(db, body.carrier, body.tracking_no)
    return True


def _record_order(db, actor, body, unit_cost):
    oid = body.order_id
    db.execute(
        """
        INSERT INTO orders(order_id,customer_ref,paid_at,status,payload,created_at,actor)
        VALUES(?,?,?,'paid',?,?,?)
    """,
        (oid, body.customer_ref, body.paid_at, body.model_dump_json(), stamp(), actor),
    )
    db.executemany(
        """
        INSERT INTO order_lines(order_id,line_id,sku,quantity,unit_cents,plan_id,unit_cost_cents)
        VALUES(?,?,?,?,?,?,?)
    """,
        [
            (
                oid,
                idx,
                line.sku,
                line.quantity,
                line.unit_cents,
                line.plan_id,
                unit_cost(line.sku),
            )
            for idx, line in enumerate(body.lines, 1)
        ],
    )
    _event(db, oid, actor, "paid", f"登记支付日期 {body.paid_at}", day=body.paid_at)
    if body.shipped_at:
        package = Shipment(
            carrier=body.carrier,
            tracking_no=body.tracking_no,
            shipped_at=body.shipped_at,
            lines=[
                ShipmentItem(line_id=i, quantity=line.quantity)
                for i, line in enumerate(body.lines, 1)
            ],
        )
        sid = _ship(db, actor, oid, package)
        if body.delivered_at:
            _track(db, actor, oid, sid, body.delivered_at, "已签收", delivered=True)


def _ship(db, actor, oid, body):
    order = _head(db, oid)
    if order["status"] not in {"paid", "partial"}:
        raise Conflict("该订单已全部发货或已取消。")
    if body.shipped_at < order["paid_at"]:
        raise ValueError("发货不能早于支付。")
    _check_tracking(db, body.carrier, body.tracking_no)
    remaining = {l["line_id"]: l["quantity"] - l["shipped_qty"] for l in _lines(db, oid)}
    if len({item.line_id for item in body.lines}) != len(body.lines):
        raise ValueError("同一包裹内的订单行不能重复。")
    for item in body.lines:
        if remaining.get(item.line_id, 0) < item.quantity:
            raise Conflict("发货数量超出该行可发数量。")
        remaining[item.line_id] -= item.quantity
    sid = new_id("SHIP")
    db.execute(
        """
        INSERT INTO shipments(shipment_id,order_id,carrier,tracking_no,shipped_at)
        VALUES(?,?,?,?,?)
    """,
        (sid, oid, body.carrier, body.tracking_no, body.shipped_at),
    )
    db.executemany(
        """
        INSERT INTO shipment_lines(shipment_id,order_id,line_id,quantity) VALUES(?,?,?,?)
    """,
        [(sid, oid, item.line_id, item.quantity) for item in body.lines],
    )
    db.execute(
        "UPDATE orders SET status=? WHERE order_id=?",
        ("partial" if any(remaining.values()) else "shipped", oid),
    )
    _event(
        db,
        oid,
        actor,
        "shipped",
        f"{body.carrier} · {body.tracking_no}",
        shipment=sid,
        day=body.shipped_at,
    )
    return sid


def _track(db, actor, oid, sid, day, note, *, delivered=False):
    package = db.execute(
        "SELECT * FROM shipments WHERE order_id=? AND shipment_id=?", (oid, sid)
    ).fetchone()
    if not package:
        raise KeyError("包裹不存在。")
    if package["delivered_at"]:
        raise Conflict("该包裹已签收。")
    last_date = db.execute(
        "SELECT max(event_date) FROM order_events WHERE shipment_id=?", (sid,)
    ).fetchone()[0]
    if day < max(package["shipped_at"], last_date):
        raise ValueError("轨迹和签收日期不能早于上次物流记录。")
    if delivered:
        db.execute("UPDATE shipments SET delivered_at=? WHERE shipment_id=?", (day, sid))
        if all(line["delivered_qty"] == line["quantity"] for line in _lines(db, oid)):
            db.execute("UPDATE orders SET status='delivered' WHERE order_id=?", (oid,))
    _event(
        db,
        oid,
        actor,
        "delivered" if delivered else "track",
        note,
        shipment=sid,
        day=day,
    )


def _assessment(line, body):
    # 运营初筛，只提示人工复核重点。所有申请均进入审核队列。
    pending = []
    if line["first_delivery"] != line["last_delivery"]:
        pending.append("多批次签收，需核对申请对应包裹")
    if (_today() - date.fromisoformat(line["first_delivery"])).days > 14:
        pending.append("超过签收后 14 天初筛窗口，需复核原因及适用政策")
    if body.reason == "other":
        pending.append("其他原因需人工分类")
    if body.reason == "changed_mind" and body.kind == "exchange":
        pending.append("非质量原因换货需确认换货条件")
    if len(body.evidence) < 8:
        pending.append("凭证说明较短，请核实原始凭证")
    if pending:
        return "verify", "；".join(pending)
    return "eligible", "符合签收时间与凭证说明初筛条件，待人工核准。"


def _request_return(db, actor, body, sku, catalog):
    line = next(
        (item for item in _lines(db, body.order_id) if item["line_id"] == body.line_id),
        None,
    )
    if not line:
        raise KeyError("订单行不存在。")
    if body.quantity > line["available_qty"]:
        raise Conflict("申请数量超出已签收且未申请售后的件数。")
    if body.refund_cents > line["unit_cents"] * body.quantity:
        raise ValueError("退款额不能超过申请件数对应的实付金额。")
    if body.ticket_id:
        if line["sku"] != sku:
            raise ValueError("关联工单时请切换到该订单行的商品。")
        workspace = catalog.apps[sku].state.workspace
        tickets = workspace.snapshot("tickets")["tickets"]
        ticket = next((t for t in tickets if t["ticket_id"] == body.ticket_id), None)
        if not ticket:
            raise ValueError("当前商品没有此客服工单。")
        if ticket.get("order_id") and ticket["order_id"].upper() != body.order_id:
            raise ValueError("该客服工单已关联其他订单。")
    assessment, detail = _assessment(line, body)
    rid = new_id("RET")
    db.execute(
        """
        INSERT INTO order_returns(return_id,order_id,line_id,quantity,kind,refund_cents,reason,evidence,
                                  ticket_id,status,assessment,assessment_note,created_at)
        VALUES(?,?,?,?,?,?,?,?,?,'pending',?,?,?)
    """,
        (
            rid,
            body.order_id,
            body.line_id,
            body.quantity,
            body.kind,
            body.refund_cents,
            body.reason,
            body.evidence,
            body.ticket_id,
            assessment,
            detail,
            stamp(),
        ),
    )
    _event(db, body.order_id, actor, "requested", body.evidence, return_id=rid)
    return _return(db, rid)


def _review(db, actor, rid, body):
    row = _return(db, rid)
    if row["status"] != "pending":
        raise Conflict("售后申请已审核。")
    db.execute(
        "UPDATE order_returns SET status=?,review_note=? WHERE return_id=?",
        (body.decision, body.note, rid),
    )
    _event(db, row["order_id"], actor, body.decision, body.note, return_id=rid)
    return _return(db, rid)


def _complete(db, actor, rid, body):
    row = _return(db, rid)
    if row["status"] != "approved":
        raise Conflict("仅已核准且未完成的申请可登记回执。")
    if row["kind"] == "exchange":
        if not body.carrier or not body.tracking_no:
            raise ValueError("换货需登记新包裹承运商和运单号。")
        _check_tracking(db, body.carrier, body.tracking_no)
    elif body.carrier or body.tracking_no:
        raise ValueError("退款回执不能填写换货运单。")
    if db.execute("SELECT 1 FROM order_returns WHERE reference=?", (body.reference,)).fetchone():
        raise Conflict("该外部流水已登记。")
    db.execute(
        """
        UPDATE order_returns SET status='completed',reference=?,carrier=?,tracking_no=? WHERE return_id=?
    """,
        (body.reference, body.carrier, body.tracking_no, rid),
    )
    note = f"登记外部回执 {body.reference} {body.note}".strip()
    _event(db, row["order_id"], actor, "completed", note, return_id=rid)
    return _return(db, rid)


def _list(db, *, returns, q, status, sku, limit, offset):
    if returns:
        source = "order_returns r JOIN order_lines l USING(order_id,line_id)"
        key = "r.return_id"
        conditions = [
            "(?='' OR r.status=?)",
            "(?='' OR l.sku=?)",
            """instr(lower(r.order_id||' '||r.return_id||' '||coalesce(r.ticket_id,'')||
                            ' '||coalesce(r.reference,'')),lower(?))>0""",
        ]
        params = (status, status, sku, sku, q)
        sort = "r.rowid DESC"
        load = _return
    else:
        source = "orders o"
        key = "o.order_id"
        conditions = [
            "(?='' OR o.status=?)",
            "(?='' OR EXISTS(SELECT 1 FROM order_lines l WHERE l.order_id=o.order_id AND l.sku=?))",
            """(instr(lower(o.order_id||' '||o.customer_ref),lower(?))>0
                          OR EXISTS(SELECT 1 FROM shipments s WHERE s.order_id=o.order_id
                                    AND instr(lower(s.tracking_no),lower(?))>0))""",
        ]
        params = (status, status, sku, sku, q, q)
        sort = "o.paid_at DESC,o.rowid DESC"
        load = _order
    # SQL 结构仅由上面的固定分支构造，查询参数全部绑定。
    clause = f"FROM {source} WHERE " + " AND ".join(conditions)
    total = db.execute("SELECT count(*) " + clause, params).fetchone()[0]
    rows = db.execute(
        f"SELECT {key} {clause} ORDER BY {sort} LIMIT ? OFFSET ?",
        (*params, limit, offset),
    )
    return {"items": [load(db, row[0]) for row in rows], "total": total}


def install_orders(app, accounts, catalog):
    """挂载到已鉴权的外层应用。控制库统一备份及迁移，无需为每个 SKU 建订单库。"""
    from .order_io import batch, download

    with accounts.db() as db:
        db.executescript(SCHEMA)

    def unit_cost(sku):
        return app.state.unit_cost(sku) if hasattr(app.state, "unit_cost") else None

    def check_plan(sku, plan_id, paid_at):
        if not hasattr(app.state, "check_plan"):
            raise ValueError("尚不能核验投放归因。")
        app.state.check_plan(sku, plan_id, paid_at)

    def read(action, *args, **kwargs):
        with accounts.db() as db:
            db.execute("BEGIN")
            return action(db, *args, **kwargs)

    def write(request, body, action, *, review=False, preview=False):
        user = request.state.user
        if user["role"] not in ("admin", "demo", "reviewer" if review else "operator"):
            return JSONResponse({"error": "当前角色没有此操作权限。"}, 403)
        actor = user["username"]
        key = request.headers.get("idempotency-key") if not preview else None
        if key is not None:
            try:
                key = str(UUID(key))
            except ValueError:
                raise ValueError("请求编号必须为 UUID。") from None
            payload = [
                request.url.path,
                request.state.sku,
                body.model_dump(mode="json"),
            ]
            fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with accounts.db() as db:
            db.execute("BEGIN" if preview else "BEGIN IMMEDIATE")
            if key:
                prior = db.execute("SELECT * FROM order_requests WHERE token=?", (key,)).fetchone()
                if prior:
                    if prior["actor"] != actor or prior["fingerprint"] != fingerprint:
                        raise Conflict("该请求编号已用于其他操作。")
                    return json.loads(prior["response"])
            result = action(db, actor)
            if key and result.get("valid", True):
                db.execute(
                    "INSERT INTO order_requests VALUES(?,?,?,?)",
                    (key, actor, fingerprint, json.dumps(result, ensure_ascii=False)),
                )
            return result

    @app.get("/api/orders")
    def orders(
        q: str = "",
        status: str = "",
        sku: str = "",
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=1_000_000_000),
    ):
        return read(
            _list,
            returns=False,
            q=q.strip(),
            status=status,
            sku=sku,
            limit=limit,
            offset=offset,
        )

    @app.post("/api/orders")
    def create(request: Request, body: OrderInput):
        def add(db, actor):
            if body.source_ticket_id:
                sku = request.state.sku
                w = catalog.apps[sku].state.workspace
                ticket = w.find(
                    w.snapshot("tickets"), "tickets", "ticket_id", body.source_ticket_id
                )
                if not ticket.get("plan_id") or not any(
                    line.sku == sku and line.plan_id == ticket["plan_id"] for line in body.lines
                ):
                    raise ValueError("咨询来源与订单商品或推广方案不一致。")
            if _validate_order(db, body, check_plan):
                _record_order(db, actor, body, unit_cost)
            return _order(db, body.order_id)

        return write(request, body, add)

    @app.get("/api/orders/template")
    def template():
        return download()

    @app.get("/api/orders/export")
    def export(sku: str = ""):
        return read(download, sku)

    @app.post("/api/orders/preview")
    def preview(request: Request, body: CSVInput):
        return write(
            request,
            body,
            lambda db, actor: batch(db, actor, body.csv, check_plan, unit_cost, False),
            preview=True,
        )

    @app.post("/api/orders/import")
    def import_csv(request: Request, body: CSVInput):
        return write(
            request,
            body,
            lambda db, actor: batch(db, actor, body.csv, check_plan, unit_cost, True),
        )

    @app.get("/api/orders/{order_id}")
    def detail(order_id: OrderID):
        return read(_order, order_id)

    @app.post("/api/orders/{order_id}/ship")
    def ship(request: Request, order_id: OrderID, body: Shipment):
        def add(db, actor):
            _ship(db, actor, order_id, body)
            return _order(db, order_id)

        return write(request, body, add)

    @app.post("/api/orders/{order_id}/cancel")
    def cancel(request: Request, order_id: OrderID, body: Note):
        def apply(db, actor):
            if _head(db, order_id)["status"] != "paid":
                raise Conflict("仅未发货订单可以取消。")
            db.execute("UPDATE orders SET status='cancelled' WHERE order_id=?", (order_id,))
            _event(db, order_id, actor, "cancelled", body.note)
            return _order(db, order_id)

        return write(request, body, apply)

    @app.post("/api/orders/{order_id}/shipments/{shipment_id}/track")
    def track(request: Request, order_id: OrderID, shipment_id: Code, body: Tracking):
        def add(db, actor):
            _track(db, actor, order_id, shipment_id, body.date, body.note)
            return _order(db, order_id)

        return write(request, body, add)

    @app.post("/api/orders/{order_id}/shipments/{shipment_id}/deliver")
    def deliver(request: Request, order_id: OrderID, shipment_id: Code, body: Delivery):
        def sign(db, actor):
            _track(
                db,
                actor,
                order_id,
                shipment_id,
                body.delivered_at,
                "已签收",
                delivered=True,
            )
            return _order(db, order_id)

        return write(request, body, sign)

    @app.get("/api/returns")
    def returns(
        q: str = "",
        status: str = "",
        sku: str = "",
        limit: int = Query(50, ge=1, le=100),
        offset: int = Query(0, ge=0, le=1_000_000_000),
    ):
        return read(
            _list,
            returns=True,
            q=q.strip(),
            status=status,
            sku=sku,
            limit=limit,
            offset=offset,
        )

    @app.get("/api/returns/{return_id}")
    def return_detail(return_id: Code):
        return read(_return, return_id)

    @app.post("/api/returns")
    def start_return(request: Request, body: ReturnInput):
        return write(
            request,
            body,
            lambda db, actor: _request_return(db, actor, body, request.state.sku, catalog),
        )

    @app.post("/api/returns/{return_id}/review")
    def review_return(request: Request, return_id: Code, body: Review):
        return write(
            request,
            body,
            lambda db, actor: _review(db, actor, return_id, body),
            review=True,
        )

    @app.post("/api/returns/{return_id}/complete")
    def complete(request: Request, return_id: Code, body: Completion):
        return write(request, body, lambda db, actor: _complete(db, actor, return_id, body))
