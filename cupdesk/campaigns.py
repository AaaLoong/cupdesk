"""站内活动发布和流量登记。外部渠道支出必须由运营核实后录入。"""

import hashlib
import json
import secrets
import sqlite3
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Header, Request
from pydantic import Field, model_validator

from .merch import today
from .workspace import Conflict, Form, new_id, stamp


class Launch(Form):
    plan_id: str = Field(pattern=r"^PLAN-[A-Z0-9-]{2,48}$")
    name: str = Field(min_length=2, max_length=80)
    channel: Literal["search", "newsletter", "social", "direct"]
    starts_on: date
    ends_on: date | None = None

    @model_validator(mode="after")
    def schedule(self):
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("结束日期不能早于开始日期。")
        return self


class Change(Form):
    state: Literal["active", "paused", "ended"]


class Daily(Form):
    day: date
    impressions: int = Field(strict=True, ge=0, le=10**9)
    clicks: int = Field(strict=True, ge=0, le=10**9)
    spend_cents: int = Field(strict=True, ge=0, le=10**9)
    revision: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def validate_numbers(self):
        if self.clicks > self.impressions:
            raise ValueError("点击不能超过展示次数。")
        if self.day > today():
            raise ValueError("不能录入未来的消耗。")
        return self


class Submission(Form):
    question: str = Field(min_length=3, max_length=500)


class Receipt(Form):
    receipt: str = Field(pattern=r"^[A-Za-z0-9_-]{3,32}\.[A-Za-z0-9_-]{40,54}$")


def valid_day(c, day):
    return c["starts_on"] <= day and (not c["ends_on"] or c["ends_on"] >= day)


def effective(c):
    if c["state"] == "ended" or (c["ends_on"] and c["ends_on"] < today().isoformat()):
        return "ended"
    if c["state"] == "paused":
        return "paused"
    return "scheduled" if c["starts_on"] > today().isoformat() else "active"


def retrieve(db, sku, plan):
    c = db.execute("SELECT * FROM campaigns WHERE sku=? AND plan_id=?", (sku, plan)).fetchone()
    if not c:
        raise KeyError(plan)
    return dict(c)


def install_campaigns(app, accounts, merch):
    with accounts.db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS campaigns(
          sku TEXT NOT NULL,plan_id TEXT NOT NULL,slug TEXT UNIQUE NOT NULL,
          state TEXT NOT NULL,starts_on TEXT NOT NULL, ends_on TEXT,channel TEXT NOT NULL,
          name TEXT NOT NULL,budget_cents INTEGER NOT NULL,snapshot TEXT NOT NULL,
          created_by TEXT NOT NULL,updated_at TEXT NOT NULL,reason TEXT NOT NULL,
          PRIMARY KEY(sku,plan_id));
        CREATE TABLE IF NOT EXISTS ad_daily(
          sku TEXT NOT NULL,plan_id TEXT NOT NULL,day TEXT NOT NULL,
          impressions INTEGER NOT NULL,clicks INTEGER NOT NULL,spend_cents INTEGER NOT NULL,
          revision INTEGER NOT NULL, actor TEXT NOT NULL, updated_at TEXT NOT NULL,
          PRIMARY KEY(sku,plan_id,day), FOREIGN KEY(sku,plan_id) REFERENCES campaigns(sku,plan_id));
        CREATE TABLE IF NOT EXISTS visits(
          sku TEXT NOT NULL,plan_id TEXT NOT NULL,day TEXT NOT NULL,views INTEGER NOT NULL,
          PRIMARY KEY(sku,plan_id,day));
        CREATE TABLE IF NOT EXISTS ad_changes(
          id INTEGER PRIMARY KEY, sku TEXT NOT NULL,plan_id TEXT NOT NULL,
          updated_at TEXT NOT NULL,actor TEXT NOT NULL,action TEXT NOT NULL,body TEXT NOT NULL);
        """)

    def log(db, request, plan, action, body):
        db.execute(
            "INSERT INTO ad_changes(sku,plan_id,updated_at,actor,action,body) VALUES(?,?,?,?,?,?)",
            (
                request.state.sku,
                plan,
                stamp(),
                request.state.user["username"],
                action,
                json.dumps(body, ensure_ascii=False),
            ),
        )

    def check_plan(sku, plan_id, paid_at):
        day = paid_at.isoformat() if isinstance(paid_at, date) else paid_at
        with accounts.db() as db:
            try:
                c = retrieve(db, sku, plan_id)
            except KeyError as exc:
                raise ValueError("该商品没有对应的推广来源。") from exc
        if not valid_day(c, day):
            raise ValueError("付款时间不在推广日期内。")

    app.state.check_plan = check_plan

    def serialize(db, c):
        args = (c["sku"], c["plan_id"])
        c["status"] = effective(c)
        c["snapshot"] = json.loads(c["snapshot"])
        c["daily"] = [
            dict(d)
            for d in db.execute(
                "SELECT * FROM ad_daily WHERE sku=? AND plan_id=? ORDER BY day DESC", args
            )
        ]
        c["views"] = db.execute(
            "SELECT coalesce(sum(views),0) FROM visits WHERE sku=? AND plan_id=?", args
        ).fetchone()[0]
        c["history"] = [
            dict(r)
            for r in db.execute(
                "SELECT updated_at,actor,action,body FROM ad_changes WHERE sku=? AND plan_id=? ORDER BY id DESC LIMIT 20",
                args,
            )
        ]
        return c

    @app.get("/api/campaigns")
    def campaigns(request: Request):
        with accounts.db() as db:
            return {
                "items": [
                    serialize(db, dict(r))
                    for r in db.execute(
                        "SELECT * FROM campaigns WHERE sku=? ORDER BY rowid DESC",
                        (request.state.sku,),
                    )
                ]
            }

    @app.post("/api/campaigns")
    def launch(request: Request, body: Launch):
        sku = request.state.sku
        w = merch.workspace(sku)
        data = w.snapshot("plans", "copies")
        plan = w.find(data, "plans", "plan_id", body.plan_id)
        if plan["status"] != "approved":
            raise Conflict("先完成方案审核。")
        copy = w.find(data, "copies", "copy_id", plan["copy_id"])
        if not copy.get("revision"):
            raise Conflict("请先用已核实的商品档案创建推广素材。")
        snapshot = {
            k: copy[k] for k in ("copy_id", "title_de", "description_de", "price_cents", "revision")
        }
        with accounts.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if merch.profile(sku)["revision"] != snapshot["revision"]:
                raise Conflict("商品档案已变动，请重新生成并审核。")
            try:
                db.execute(
                    """INSERT INTO campaigns(
                    sku,plan_id,slug,state,starts_on,ends_on,channel,name,budget_cents,snapshot,
                    created_by,updated_at,reason) VALUES(?,?,?,'active',?,?,?,?,?,?,?,?,'')""",
                    (
                        sku,
                        body.plan_id,
                        secrets.token_urlsafe(16),
                        body.starts_on.isoformat(),
                        body.ends_on.isoformat() if body.ends_on else None,
                        body.channel,
                        body.name,
                        plan["daily_budget"] * 100,
                        json.dumps(snapshot, ensure_ascii=False),
                        request.state.user["username"],
                        stamp(),
                    ),
                )
            except sqlite3.IntegrityError as e:
                raise Conflict("此方案已关联活动。") from e
            log(db, request, body.plan_id, "launch", body.model_dump(mode="json"))
            return serialize(db, retrieve(db, sku, body.plan_id))

    @app.post("/api/campaigns/{plan}/status")
    def change(request: Request, plan: str, body: Change):
        sku = request.state.sku
        with accounts.db() as db:
            db.execute("BEGIN IMMEDIATE")
            c = retrieve(db, sku, plan)
            if effective(c) == "ended":
                raise Conflict("活动已结束。")
            if body.state == "active":
                if json.loads(c["snapshot"])["revision"] != merch.profile(sku)["revision"]:
                    raise Conflict("商品档案已变化，需重新制稿和审核。")
                row = db.execute(
                    "SELECT spend_cents FROM ad_daily WHERE sku=? AND plan_id=? AND day=?",
                    (sku, plan, today().isoformat()),
                ).fetchone()
                if row and row[0] > c["budget_cents"]:
                    raise Conflict("当日消耗已超预算，暂不能恢复。")
            end = (
                min(c["ends_on"] or "9999-12-31", today().isoformat())
                if body.state == "ended"
                else c["ends_on"]
            )
            db.execute(
                "UPDATE campaigns SET state=?,ends_on=?,updated_at=?,reason='' WHERE sku=? AND plan_id=?",
                (body.state, end, stamp(), sku, plan),
            )
            log(db, request, plan, body.state, {})
            return serialize(db, retrieve(db, sku, plan))

    @app.post("/api/campaigns/{plan}/daily")
    def daily(request: Request, plan: str, body: Daily):
        sku = request.state.sku
        day = body.day.isoformat()
        with accounts.db() as db:
            db.execute("BEGIN IMMEDIATE")
            c = retrieve(db, sku, plan)
            if not valid_day(c, day):
                raise ValueError("消耗日期不在活动区间。")
            row = db.execute(
                "SELECT revision FROM ad_daily WHERE sku=? AND plan_id=? AND day=?",
                (sku, plan, day),
            ).fetchone()
            if body.revision != (row[0] if row else 0):
                raise Conflict("该日数据已存在或已更改，请选择对应日期复核后保存。")
            db.execute(
                """INSERT INTO ad_daily VALUES(?,?,?,?,?,?,?,?,?)
                ON CONFLICT(sku,plan_id,day) DO UPDATE SET impressions=excluded.impressions,
                clicks=excluded.clicks,spend_cents=excluded.spend_cents,revision=excluded.revision,
                actor=excluded.actor,updated_at=excluded.updated_at""",
                (
                    sku,
                    plan,
                    day,
                    body.impressions,
                    body.clicks,
                    body.spend_cents,
                    body.revision + 1,
                    request.state.user["username"],
                    stamp(),
                ),
            )
            if (
                body.spend_cents > c["budget_cents"]
                and body.day == today()
                and c["state"] == "active"
            ):
                db.execute(
                    "UPDATE campaigns SET state='paused',reason=?,updated_at=? WHERE sku=? AND plan_id=?",
                    ("今日渠道消耗超过日预算，已暂停本站活动页。", stamp(), sku, plan),
                )
                log(db, request, plan, "budget_pause", {})
            log(db, request, plan, "report", body.model_dump(mode="json"))
            return serialize(db, retrieve(db, sku, plan))

    def public(db, slug):
        r = db.execute("SELECT * FROM campaigns WHERE slug=?", (slug,)).fetchone()
        if not r or effective(r) != "active":
            raise KeyError(slug)
        return r

    @app.get("/api/public/offer/{slug}")
    def offer(slug: str):
        with accounts.db() as db:
            c = public(db, slug)
            db.execute(
                """INSERT INTO visits VALUES(?,?,?,1)
               ON CONFLICT(sku,plan_id,day) DO UPDATE SET views=views+1""",
                (c["sku"], c["plan_id"], today().isoformat()),
            )
            snapshot = json.loads(c["snapshot"])
            return {k: snapshot[k] for k in ("title_de", "description_de", "price_cents")}

    @app.post("/api/public/offer/{slug}/questions")
    def guest_question(slug: str, body: Submission, idempotency_key: Annotated[UUID, Header()]):
        with accounts.db() as db:
            c = public(db, slug)
        sku = c["sku"]
        key = hashlib.sha256(f"{slug}:{idempotency_key}".encode()).hexdigest()
        # 仅持回执链接者可查看回复。数据库存摘要，日志不记录链接中的片段。
        receipt = sku + "." + key[:48]
        ref = "public:" + hashlib.sha256(receipt.encode()).hexdigest()
        w = merch.workspace(sku)
        suggestion = merch.question(sku, body.question) or {}
        ticket = {
            "ticket_id": new_id("CS"),
            "question": body.question,
            "created_at": stamp(),
            "status": "needs_human_review",
            "retrieval": "landing",
            "answer_de": "",
            "fact_ids": suggestion.get("fact_ids", []),
            "suggested_de": suggestion.get("answer_de", ""),
            "explanation": "公开商品页咨询，需要人工确认后回复。",
            "plan_id": c["plan_id"],
            "source_notes": suggestion.get("source_notes", []),
        }
        w.append("tickets", ticket, request=ref, fields=("question", "plan_id"))
        return {"receipt": receipt}

    @app.post("/api/public/reply")
    def read_reply(body: Receipt):
        sku = body.receipt.split(".")[0]
        w = merch.workspace(sku)
        ref = "public:" + hashlib.sha256(body.receipt.encode()).hexdigest()
        row = w.store.by_request("tickets", ref)
        if not row:
            raise KeyError("receipt")
        return {
            "status": row["status"],
            "answer_de": row["answer_de"] if row["status"] == "resolved" else "",
        }
