"""运营人员维护的商品证据及不可变的文案快照。金额一律用欧分。"""

import json
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Header, Request
from pydantic import Field, model_validator

from .workspace import Conflict, Form, new_id, stamp

BERLIN = ZoneInfo("Europe/Berlin")


def today():
    return datetime.now(BERLIN).date()


class Fact(Form):
    label: str = Field(min_length=2, max_length=44)
    terms: list[str] = Field(min_length=1, max_length=10)
    answer_de: str = Field(min_length=3, max_length=420)
    source: str = Field(min_length=2, max_length=140)

    @model_validator(mode="after")
    def valid_terms(self):
        self.terms = list(dict.fromkeys(t.strip().casefold() for t in self.terms))
        if any(not 2 <= len(t) <= 42 for t in self.terms):
            raise ValueError("检索词须为 2 到 42 个字符。")
        if re.search(
            r"spülmaschine|spuelmaschine|handwäsche|\b\d+\s*ml\b", self.answer_de, re.IGNORECASE
        ):
            raise ValueError("清洗与容量由商品档案提供，不得使用扩展问答覆盖。")
        return self


class Profile(Form):
    name_de: str = Field(min_length=2, max_length=90)
    audience: str = Field(min_length=2, max_length=100)
    price_cents: int = Field(ge=1, le=100_000_000, strict=True)
    unit_cost_cents: int = Field(ge=0, le=100_000_000, strict=True)
    revision: int = Field(ge=0, strict=True)
    facts: list[Fact] = Field(max_length=20)

    @model_validator(mode="after")
    def distinct_terms(self):
        terms = [s for f in self.facts for s in f.terms]
        if len(terms) != len(set(terms)):
            raise ValueError("两条资料不能使用相同检索词。")
        return self


class Brief(Form):
    channel: Literal["store", "search", "email"]
    fact_ids: list[str] = Field(max_length=6, default_factory=list)
    revision: int = Field(ge=1, strict=True)
    tone: Literal["standard", "compact"] = "standard"
    parent_id: str | None = Field(default=None, max_length=50)


def as_dict(r):
    data = json.loads(r["body"])
    for i, fact in enumerate(data["facts"], 1):
        fact["id"] = f"FAQ-{data['revision']}-{i}"
    data.update(updated_at=r["updated_at"], editor=r["editor"])
    return data


class Merch:
    def __init__(self, accounts, catalog):
        self.accounts = accounts
        self.catalog = catalog
        with accounts.db() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
              sku TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
              editor TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(sku,revision));
            """)

    def attach(self, sku):
        workspace = self.workspace(sku)
        workspace.merch = self

    def workspace(self, sku):
        return self.catalog.apps[sku].state.workspace

    def profile(self, sku):
        with self.accounts.db() as db:
            row = db.execute(
                "SELECT * FROM profiles WHERE sku=? ORDER BY revision DESC LIMIT 1", (sku,)
            ).fetchone()
        base = self.workspace(sku).catalog
        p = (
            as_dict(row)
            if row
            else {
                "revision": 0,
                "name_de": "",
                "audience": "德国通勤人群",
                "price_cents": None,
                "unit_cost_cents": None,
                "facts": [],
            }
        )
        return {
            **p,
            **base["product"],
            "capacity_ml": base["facts"]["FACT-VOL"]["capacity_ml"],
            "daily_limit": self.workspace(sku).defaults["ads"]["daily_limit"],
        }

    def save(self, sku, form, user):
        with self.accounts.db() as db:
            db.execute("BEGIN IMMEDIATE")
            rev = db.execute(
                "SELECT coalesce(max(revision),0) FROM profiles WHERE sku=?", (sku,)
            ).fetchone()[0]
            if form.revision != rev:
                raise Conflict("商品资料已更新，请刷新后再保存。")
            body = {**form.model_dump(), "revision": rev + 1}
            db.execute(
                "INSERT INTO profiles VALUES(?,?,?,?,?)",
                (sku, rev + 1, json.dumps(body, ensure_ascii=False), user, stamp()),
            )
            db.execute(
                """UPDATE campaigns SET state='paused',reason=?,updated_at=?
                          WHERE sku=? AND state='active'""",
                ("商品资料已更新，需重新生成并审核素材。", stamp(), sku),
            )
        return self.profile(sku)

    def question(self, sku, query):
        p = self.profile(sku)
        if not p["revision"]:
            return None
        q = query.casefold()
        price = bool(re.search(r"多少钱|价格|售价|preis|kostet|price", q))
        matches = [f for f in p["facts"] if any(t in q for t in f["terms"])]
        if not matches and not price:
            return None
        # 不能因一个词命中就把另半句未核实的要求一起视为已回答。
        from .operations import TERMS, UNVERIFIED

        left = q
        for fact in matches:
            for word in fact["terms"]:
                left = left.replace(word, " ")
        if price:
            left = re.sub(r"多少钱|价格|售价|preis|kostet|price", " ", left)
        if UNVERIFIED.search(left) or any(x.search(left) for x in TERMS.values()):
            return {
                "retrieval": "partial",
                "status": "needs_human_review",
                "answer_de": "",
                "explanation": "问题还涉及其他条件，请人工逐项核实。",
                "fact_ids": [],
                "source_notes": [f["source"] for f in matches],
            }
        parts = [f["answer_de"] for f in matches]
        ids = [f["id"] for f in matches]
        notes = [f["source"] for f in matches]
        if price:
            parts.append(f"Der Preis beträgt {p['price_cents'] / 100:.2f} €.".replace(".", ",", 1))
            notes.append("商品档案 · 售价")
            ids.append("PRICE")
        return {
            "retrieval": "catalog",
            "status": "draft",
            "answer_de": " ".join(parts),
            "explanation": f"已按商品资料第 {p['revision']} 版核实。",
            "fact_ids": ids,
            "source_notes": notes,
            "revision": p["revision"],
        }

    def creative(self, sku, body, actor, key):
        w = self.workspace(sku)
        token = f"creative:{key}" if key else None
        params = body.model_dump()
        if token:
            prev = w.store.by_request("copies", token)
            if prev:
                if prev.get("brief") != params:
                    raise Conflict("相同标识不能用于不同的素材。")
                return prev
        p = self.profile(sku)
        if p["revision"] != body.revision:
            raise Conflict("请使用当前版本的商品资料生成素材。")
        chosen = [f for f in p["facts"] if f["id"] in body.fact_ids]
        if len(chosen) != len(body.fact_ids):
            raise ValueError("有选中的资料已失效或重复。")
        if body.parent_id:
            w.find(w.snapshot("copies"), "copies", "copy_id", body.parent_id)
        title = f"{p['name_de']} · {p['capacity_ml']} ml"
        care = (
            "Becherkörper: spülmaschinengeeignet. Deckel: Handwäsche."
            if body.tone == "compact"
            else "Der Becherkörper darf in die Spülmaschine. Bitte spülen Sie den Deckel von Hand."
        )
        parts = [f["answer_de"] for f in chosen]
        price = f"{p['price_cents'] / 100:.2f}".replace(".", ",") + " €"
        if body.channel == "store":
            parts = [f"Fassungsvermögen: {p['capacity_ml']} ml.", *parts, care]
        elif body.channel == "email":
            title = f"Entdecken Sie {title}"
            parts = [
                f"Guten Tag! Entdecken Sie unseren {p['name_de']} für {price}.",
                *parts,
                care,
                "Bei Fragen antworten wir Ihnen gern.",
            ]
        else:
            parts = [f"{p['name_de']} für {price}.", *parts, care]
        row = {
            "copy_id": new_id("COPY"),
            "created_at": stamp(),
            "author": actor,
            "brief": params,
            "status": "candidate",
            "original_de": title,
            "title_de": title,
            "description_de": " ".join(parts),
            "reason": f"使用 {sku} 第 {body.revision} 版商品资料，保留原始证据与当时售价。",
            "channel": body.channel,
            "price_cents": p["price_cents"],
            "audience": p["audience"],
            "tone": body.tone,
            "sku": sku,
            "fact_ids": ["FACT-CARE", "FACT-VOL", *body.fact_ids],
            "evidence": chosen,
            "revision": body.revision,
        }
        return w.append("copies", row, request=token, fields=("brief",))


def install_merch(app: FastAPI, accounts, catalog):
    merch = Merch(accounts, catalog)
    app.state.merch = merch
    app.state.unit_cost = lambda sku: merch.profile(sku)["unit_cost_cents"]
    for sku in catalog.apps:
        merch.attach(sku)

    @app.get("/api/profile")
    def profile(request: Request):
        return merch.profile(request.state.sku)

    @app.get("/api/profiles")
    def profiles():
        return {"items": [merch.profile(sku) for sku in list(catalog.apps)]}

    @app.post("/api/profile")
    def save(request: Request, body: Profile):
        return merch.save(request.state.sku, body, request.state.user["username"])

    @app.get("/api/profile/history")
    def history(request: Request):
        with accounts.db() as db:
            return {
                "items": [
                    as_dict(r)
                    for r in db.execute(
                        "SELECT * FROM profiles WHERE sku=? ORDER BY revision DESC LIMIT 30",
                        (request.state.sku,),
                    )
                ]
            }

    @app.post("/api/creatives")
    def write_copy(
        request: Request, body: Brief, idempotency_key: Annotated[UUID | None, Header()] = None
    ):
        return merch.creative(
            request.state.sku, body, request.state.user["username"], idempotency_key
        )

    return merch
