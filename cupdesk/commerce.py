"""按付款日归集经营结果，订单行关联方案，真实退款回溯原订单。"""

import csv
import io
import re
from datetime import date, timedelta

from fastapi import Request
from fastapi.responses import Response

from .merch import today
from .orders import lookup_order, sales_rows


def percentage(a, b):
    return round(100 * a / b, 2) if b else None


def summary(lines, spend, views):
    gross = sum(r["gross_cents"] for r in lines)
    refund = sum(r["refund_cents"] for r in lines)
    net = gross - refund
    orders = {r["order_id"] for r in lines}
    attributed = {r["order_id"] for r in lines if r["plan_id"]}
    promoted = sum(r["gross_cents"] - r["refund_cents"] for r in lines if r["plan_id"])
    costs = sum((r["quantity"] - r["returned_qty"]) * (r["unit_cost_cents"] or 0) for r in lines)
    missing = sum(r["unit_cost_cents"] is None for r in lines)
    expense = sum(d["spend_cents"] for d in spend)
    clicks = sum(d["clicks"] for d in spend)
    impressions = sum(d["impressions"] for d in spend)
    return {
        "orders": len(orders),
        "units": sum(r["quantity"] for r in lines),
        "attributed_orders": len(attributed),
        "attributed_net_cents": promoted,
        "gross_cents": gross,
        "refund_cents": refund,
        "net_cents": net,
        "refund_pct": percentage(refund, gross),
        "views": sum(v["views"] for v in views),
        "returned_units": sum(r["returned_qty"] for r in lines),
        "spend_cents": expense,
        "clicks": clicks,
        "impressions": impressions,
        "ctr_pct": percentage(clicks, impressions),
        "conversion_pct": percentage(len(attributed), clicks),
        "roas": round(promoted / expense, 2) if expense else None,
        "margin_cents": None if missing else net - costs - expense,
        "missing_cost_lines": missing,
        "cost_cents": None if missing else costs,
    }


def interval(start, end):
    end = end or today()
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days >= 366 or end > today() or start < date(2000, 1, 1):
        raise ValueError("统计周期须为不晚于今天、最长 366 天的有效区间。")
    return start, end


def performance(accounts, sku, start=None, end=None):
    start, end = interval(start, end)
    span = (end - start).days + 1
    prev = start - timedelta(days=span)
    bounds = (sku, prev.isoformat(), end.isoformat())
    sales = sales_rows(accounts, *bounds)
    with accounts.db() as db:
        expense = [
            dict(r)
            for r in db.execute(
                "SELECT * FROM ad_daily WHERE sku=? AND day BETWEEN ? AND ?", bounds
            )
        ]
        views = [
            dict(r)
            for r in db.execute("SELECT * FROM visits WHERE sku=? AND day BETWEEN ? AND ?", bounds)
        ]
        names = {
            r[0]: r[1] for r in db.execute("SELECT plan_id,name FROM campaigns WHERE sku=?", (sku,))
        }
        reasons = [
            dict(r)
            for r in db.execute(
                """SELECT r.reason, count(*) AS cases,
          sum(CASE WHEN r.status='completed' THEN r.refund_cents ELSE 0 END) AS refund_cents
          FROM order_returns r JOIN order_lines l USING(order_id,line_id) JOIN orders o USING(order_id)
          WHERE l.sku=? AND o.paid_at BETWEEN ? AND ? AND r.status<>'rejected'
          GROUP BY r.reason ORDER BY cases DESC""",
                (sku, start.isoformat(), end.isoformat()),
            )
        ]
        pending_ship = db.execute(
            """SELECT count(DISTINCT o.order_id) FROM orders o JOIN order_lines l USING(order_id)
          WHERE l.sku=? AND o.status IN ('paid','partial')
          AND l.quantity > coalesce((SELECT sum(s.quantity) FROM shipment_lines s
             WHERE s.order_id=l.order_id AND s.line_id=l.line_id),0)""",
            (sku,),
        ).fetchone()[0]
        pending_returns = db.execute(
            """SELECT count(*) FROM order_returns r JOIN order_lines l USING(order_id,line_id)
          WHERE l.sku=? AND r.status IN ('pending','approved')""",
            (sku,),
        ).fetchone()[0]

    def slice_data(a, b):
        args = [sales, expense, views]
        return [[r for r in rows if a <= r.get("day", r.get("paid_at")) <= b] for rows in args]

    current = slice_data(start.isoformat(), end.isoformat())
    previous = slice_data(prev.isoformat(), (start - timedelta(days=1)).isoformat())
    daily = {}
    for i in range(span):
        daily[(start + timedelta(days=i)).isoformat()] = [[], [], []]
    groups = {}
    for i, rows in enumerate(current):
        for r in rows:
            day = r.get("day", r.get("paid_at"))
            daily[day][i].append(r)
            groups.setdefault(r["plan_id"] or "", [[], [], []])[i].append(r)
    return {
        "sku": sku,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "previous_start": prev.isoformat(),
        "summary": summary(*current),
        "previous": summary(*previous),
        "daily": [{"day": k, **summary(*v)} for k, v in daily.items()],
        "channels": [
            {"plan_id": p, "name": names.get(p, "未归因"), **summary(*v)} for p, v in groups.items()
        ],
        "rows": current[0],
        "reasons": reasons,
        "pending_ship": pending_ship,
        "pending_returns": pending_returns,
    }


def order_reply(accounts, sku, order_id, query):
    order = lookup_order(accounts, sku, order_id)
    if not order:
        raise KeyError(order_id)
    lines = [r for r in order["lines"] if r["sku"] == sku]
    refs = {r["line_id"] for r in lines}
    packages = [r for r in order["shipments"] if any(i["line_id"] in refs for i in r["lines"])]
    question_is_return = bool(
        re.search(
            r"退|换|损坏|破损|质量|漏水|退货|售后|kaputt|defekt|rück|umtausch|refund",
            query,
            re.IGNORECASE,
        )
    )
    facts = [f"订单 {order['order_id']} · {sku} · {sum(r['quantity'] for r in lines)} 件"]
    de = [f"Bestellung {order['order_id']} · {sku}."]
    if order["status"] == "cancelled":
        de.append("Die Bestellung wurde storniert.")
        facts.append("订单已取消。")
    elif not packages:
        de.append("Für diesen Artikel ist noch kein Versand vermerkt.")
        facts.append("尚无发货记录，不能承诺到货日期。")
    else:
        for pkg in packages:
            trace = pkg["tracking"][-1] if len(pkg["tracking"]) > 1 else None
            event = (
                f"已签收 {pkg['delivered_at']}"
                if pkg["delivered_at"]
                else (trace["note"] if trace else "已发货")
            )
            facts.append(f"{pkg['carrier']} {pkg['tracking_no']} · {event}")
            text = f"{pkg['carrier']} {pkg['tracking_no']}"
            if pkg["delivered_at"]:
                text += f" · zugestellt am {pkg['delivered_at']}"
            else:
                text += f" · versandt am {pkg['shipped_at']}"
            de.append(text + ".")
        n = sum(r["quantity"] - r["shipped_qty"] for r in lines)
        if n:
            de.append(f"Noch nicht versandt: {n} Stück.")
    if question_is_return:
        available = sum(r["available_qty"] for r in lines)
        facts.append(
            f"已签收且尚可发起售后的数量为 {available}。资格和金额需人工确认，本次查询不会执行退款或换货。"
        )
        for r in order["returns"]:
            if r["line_id"] in refs:
                desc = {
                    "pending": "待审核",
                    "approved": "待登记处理回执",
                    "rejected": "已驳回",
                    "completed": "已处理",
                }[r["status"]]
                if r["status"] == "completed":
                    desc += (
                        f" · 已登记退款 €{r['refund_cents'] / 100:.2f}"
                        if r["kind"] == "refund"
                        else f" · 换货单号 {r['tracking_no']}"
                    )
                facts.append(f"{r['return_id']} · {desc}")
    return {
        "order_id": order["order_id"],
        "retrieval": "order",
        "fact_ids": [sku],
        "status": "needs_human_review" if question_is_return else "draft",
        "source_notes": facts,
        "answer_de": "" if question_is_return else " ".join(de),
        "explanation": "\n".join(facts),
    }


def install_reports(app, accounts):
    @app.get("/api/links/{ticket}")
    def related(request: Request, ticket: str):
        sku = request.state.sku
        with accounts.db() as db:
            orders = db.execute(
                """SELECT DISTINCT o.order_id,o.status
                FROM orders o JOIN order_lines l USING(order_id)
                WHERE json_extract(payload,'$.source_ticket_id')=? AND l.sku=?""",
                (ticket, sku),
            )
            returns = db.execute(
                """SELECT r.return_id,r.order_id,r.status,r.kind FROM order_returns r
                JOIN order_lines l USING(order_id,line_id) WHERE r.ticket_id=? AND l.sku=?""",
                (ticket, sku),
            )
            return {"orders": [dict(r) for r in orders], "returns": [dict(r) for r in returns]}

    @app.get("/api/performance")
    def metrics(request: Request, start: date | None = None, end: date | None = None):
        return performance(accounts, request.state.sku, start, end)

    @app.get("/api/performance/export")
    def download(request: Request, start: date | None = None, end: date | None = None):
        data = performance(accounts, request.state.sku, start, end)
        buf = io.StringIO()
        w = csv.writer(buf)
        names = list(data["summary"])
        w.writerow(["sku", "start", "end", "plan_id", *names])
        for row in [{"plan_id": "TOTAL", **data["summary"]}, *data["channels"]]:
            w.writerow(
                [
                    data["sku"],
                    data["start"],
                    data["end"],
                    row["plan_id"] or "UNATTRIBUTED",
                    *[row[k] for k in names],
                ]
            )
        return Response(
            "\ufeff" + buf.getvalue(),
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="{data["sku"]}-{data["end"]}.csv"'
            },
        )


def operating_window(text):
    match = re.search(r"(?:近|过去)\s*(\d{1,3})\s*天", text)
    days = max(1, min(366, int(match[1]))) if match else (1 if "今天" in text else 30)
    return today() - timedelta(days=days - 1), today()
