"""订单 CSV 预览和导入共用同一套校验，导入在单个写事务中重新检查。"""

import csv
import io
import json

from fastapi import Response
from pydantic import ValidationError

from .orders import OrderInput, _lines, _record_order, _validate_order

HEAD = (
    "order_id",
    "customer_ref",
    "paid_at",
    "status",
    "carrier",
    "tracking_no",
    "shipped_at",
    "delivered_at",
)
LINE = ("sku", "quantity", "unit_cents", "plan_id")
COLUMNS = HEAD + LINE
REPORT = (
    "current_status",
    "gross_cents",
    "shipped_qty",
    "delivered_qty",
    "returned_qty",
    "refund_cents",
)
REQUIRED = {"order_id", "paid_at", "sku", "quantity", "unit_cents"}


def _parse(text, errors):
    rows = csv.DictReader(io.StringIO(text.lstrip("\ufeff"), newline=""), strict=True)
    columns = rows.fieldnames or []
    if (
        not REQUIRED.issubset(columns)
        or set(columns) - set(COLUMNS + REPORT)
        or len(set(columns)) != len(columns)
    ):
        errors.append("列名缺失、重复或无法识别，请使用订单模板。")
        return {}
    groups = {}
    for i, row in enumerate(rows, 1):
        if i > 500:
            errors.append("每批最多 500 个订单行，请拆分文件。")
            break
        if None in row or None in row.values():
            errors.append(f"第 {rows.line_num} 行列数与表头不一致。")
            continue
        raw = {key: value.strip() for key, value in row.items() if value.strip()}
        header = {key: raw[key] for key in HEAD if key in raw}
        header["order_id"] = raw.get("order_id", "").upper()
        header.setdefault("status", "paid")
        oid = header["order_id"]
        line = {key: raw[key] for key in LINE if key in raw}
        for key in ("quantity", "unit_cents"):
            value = line.get(key, "")
            if value.isascii() and value.isdigit() and len(value) <= 10:
                line[key] = int(value)
        first, previous, items = groups.setdefault(oid, (rows.line_num, header, []))
        if header != previous:
            errors.append(f"第 {rows.line_num} 行与第 {first} 行的同一订单信息不一致。")
        items.append(line)
    if not groups and not errors:
        errors.append("请在表头下填写订单。")
    return groups


def batch(db, actor, text, check_plan, unit_cost, commit):
    errors, orders, pending, tracking = [], [], [], set()
    try:
        groups = _parse(text, errors)
    except csv.Error:
        groups = {}
        errors.append("CSV 格式无效，请确认分隔符和引号。")
    for first, header, items in groups.values():
        try:
            body = OrderInput.model_validate({**header, "lines": items})
            fresh = _validate_order(db, body, check_plan)
            if fresh and body.tracking_no:
                key = (body.carrier.casefold(), body.tracking_no.casefold())
                if key in tracking:
                    raise ValueError("同一承运商的运单号在本批次重复。")
                tracking.add(key)
            if fresh:
                pending.append(body)
            orders.append(
                {
                    "order_id": body.order_id,
                    "status": body.status,
                    "gross_cents": sum(item.quantity * item.unit_cents for item in body.lines),
                    "duplicate": not fresh,
                }
            )
        except ValidationError as exc:
            issue = exc.errors()[0]
            field = ".".join(str(value) for value in issue["loc"])
            hint = str(issue.get("ctx", {}).get("error") or "请检查格式、日期及正整数金额和件数。")
            errors.append(f"第 {first} 行订单 {field}：{hint}")
        except (KeyError, ValueError) as exc:
            errors.append(f"第 {first} 行订单：{exc}")
    if not errors and commit:
        for body in pending:
            _record_order(db, actor, body, unit_cost)
    return {
        "valid": not errors,
        "created": 0 if errors else len(pending),
        "skipped": len(orders) - len(pending),
        "orders": orders,
        "errors": errors,
    }


def download(db=None, sku=""):
    """导出原始录入字段及只读进度列。拆包轨迹及操作历史由整库备份恢复。"""
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(COLUMNS + (REPORT if db is not None else ()))
    if db is not None:
        rows = db.execute(
            """
            SELECT o.order_id,o.status,o.payload FROM orders o
            WHERE ?='' OR EXISTS(SELECT 1 FROM order_lines l WHERE l.order_id=o.order_id AND l.sku=?)
            ORDER BY o.paid_at,o.rowid
        """,
            (sku, sku),
        )
        for order in rows:
            original = json.loads(order["payload"])
            header = [original.get(key) for key in HEAD]
            for line in _lines(db, order["order_id"]):
                writer.writerow(
                    header
                    + [line[key] for key in LINE]
                    + [order["status"]]
                    + [line[key] for key in REPORT[1:]]
                )
    name = "orders.csv" if db is not None else "order-template.csv"
    return Response(
        stream.getvalue().encode("utf-8-sig"),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
