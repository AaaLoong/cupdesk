"""一项商品对应一个读写工作区，经营数据与已核准的商品证据分开保存。"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field

from .knowledge import SOURCE
from .server import create_app
from .workspace import Conflict, Form


class Product(Form):
    sku: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_-]{2,31}$")
    name: str = Field(min_length=1, max_length=54)
    capacity_ml: int = Field(strict=True, ge=1, le=20000)
    daily_limit: int = Field(strict=True, ge=1, le=99999)
    confirm_care: Literal[True]

    def materialize(self, *, example=False):
        data = json.loads(SOURCE.read_text("utf-8"))
        data["product"].update(sku=self.sku, name=self.name)
        data["facts"]["FACT-VOL"]["capacity_ml"] = self.capacity_ml
        for section in ("content", "support", "ads", "analytics"):
            data[section]["input"]["sku"] = self.sku
        data["ads"]["input"].update(
            daily_limit=self.daily_limit, daily_budget=min(35, self.daily_limit)
        )
        if not example:
            today = datetime.now(ZoneInfo("Europe/Berlin")).date()
            start = today - timedelta(days=today.weekday() + 21)
            data["analytics"]["input"].update(
                ad_id=self.sku,
                source="empty",
                weeks=[
                    {
                        "start": (start + timedelta(days=i)).isoformat(),
                        "clicks": 0,
                        "attributed_orders": 0,
                    }
                    for i in (0, 7)
                ],
            )
        return data


class Catalog:
    def __init__(self, root: Path, accounts, origin, options):
        self.root = root
        self.accounts = accounts
        self.origin = origin
        self.options = options
        self.apps = {}
        with accounts.db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS products(
                sku TEXT PRIMARY KEY, name TEXT NOT NULL, capacity_ml INTEGER NOT NULL,
                daily_limit INTEGER NOT NULL)""")
            db.execute("INSERT OR IGNORE INTO products VALUES('CUP-450','随行杯',450,40)")
        for item in self.items():
            product = Product(**item, confirm_care=True)
            self.apps[product.sku] = self.build(product)

    def items(self):
        with self.accounts.db() as db:
            return [dict(r) for r in db.execute("SELECT * FROM products ORDER BY rowid")]

    def build(self, product):
        return create_app(
            self.root / (product.sku + ".sqlite3"),
            public_origin=self.origin,
            catalog=product.materialize(example=product.sku == "CUP-450"),
            **self.options,
        )

    def add(self, product):
        with self.accounts.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM products WHERE sku=?", (product.sku,)).fetchone():
                raise Conflict("该 SKU 已存在。")
            if db.execute("SELECT count(*) FROM products").fetchone()[0] >= 32:
                raise Conflict("当前单机版本最多支持 32 个 SKU。")
            app = self.build(product)
            db.execute(
                "INSERT INTO products VALUES(?,?,?,?)",
                (product.sku, product.name, product.capacity_ml, product.daily_limit),
            )
        self.apps[product.sku] = app

    async def __call__(self, scope, receive, send):
        await self.apps[scope["state"]["sku"]](scope, receive, send)
