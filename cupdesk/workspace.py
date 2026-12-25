"""SQLite 生产工作区与兼容单进程的 JSON 工作区。"""

import json
import os
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from uuid import uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .storage import Conflict, SQLiteStore, is_sqlite


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:10].upper()}"


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Proposal(Form):
    copy_id: str = Field(min_length=1, max_length=60)
    daily_budget: int = Field(strict=True, ge=1, le=99999)


class WeekCounts(Form):
    clicks: int = Field(strict=True, ge=0, le=1_000_000_000)
    attributed_orders: int = Field(strict=True, ge=0, le=1_000_000_000)

    @model_validator(mode="after")
    def check_zero(self):
        if not self.clicks and self.attributed_orders:
            raise ValueError("无点击时不能填写归因订单。")
        return self


class Report(Form):
    start: date
    previous: WeekCounts
    current: WeekCounts

    @model_validator(mode="after")
    def check_window(self):
        if self.start.weekday() != 0:
            raise ValueError("统计区间需从周一开始。")
        if self.start > datetime.now(ZoneInfo("Europe/Berlin")).date() - timedelta(days=21):
            raise ValueError("请选择已结束两周统计及七天归因观察窗的区间。")
        return self

    def calculate(self) -> dict:
        weeks = []
        for index, counts in enumerate((self.previous, self.current)):
            start = self.start + timedelta(days=index * 7)
            cvr = 100 * counts.attributed_orders / counts.clicks if counts.clicks else None
            weeks.append(
                {
                    "start": start.isoformat(),
                    "end": (start + timedelta(days=6)).isoformat(),
                    **counts.model_dump(),
                    "cvr": cvr,
                }
            )
        a, b = weeks
        return {
            "weeks": weeks,
            "click_change": round((b["clicks"] - a["clicks"]) * 100 / a["clicks"], 2)
            if a["clicks"]
            else None,
            "order_change": b["attributed_orders"] - a["attributed_orders"],
            "cvr_pp": round(b["cvr"] - a["cvr"], 2) if None not in (a["cvr"], b["cvr"]) else None,
        }


class Workspace:
    def __init__(self, path: Path, sample: dict):
        self.path = path
        self.lock = RLock()
        self.catalog = {key: sample[key] for key in ("product", "facts")}
        self.defaults = {key: sample[key]["input"] for key in ("ads", "analytics", "content")}
        self.store = SQLiteStore(path) if is_sqlite(path) else None
        if self.store:
            return
        if path.exists():
            self.data = json.loads(path.read_text("utf-8"))
            if self.data.get("version") != 1:
                raise ValueError("无法识别工作区版本，已停止写入。")
        else:
            self.data = {"version": 1, "copies": [], "tickets": [], "plans": [], "report": None}

    def check(self):
        if self.store:
            self.store.check()
        elif self.path.exists():
            with self.path.open("rb") as stream:
                stream.read(1)

    def snapshot(self, *collections) -> dict:
        def selected(state):
            if not collections:
                return state
            return {k: v for k, v in state.items() if k == "version" or k in collections}

        if self.store:
            return selected(self.store.snapshot(dict.fromkeys(collections) if collections else None))
        with self.lock:
            return deepcopy(selected(self.data))

    def update(self, change, *, only=None, requests=None):
        if self.store:
            return self.store.update(change, only=only, requests=requests)
        with self.lock:
            state = deepcopy(self.data)
            result = change(state)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(
                "w", dir=self.path.parent, encoding="utf-8", delete=False
            ) as tmp:
                name = Path(tmp.name)
                try:
                    json.dump(state, tmp, ensure_ascii=False, allow_nan=False, indent=2)
                    tmp.flush()
                    os.fsync(tmp.fileno())
                except Exception:
                    tmp.close()
                    name.unlink(missing_ok=True)
                    raise
            try:
                os.replace(name, self.path)
            finally:
                name.unlink(missing_ok=True)
            self.data = state
            return deepcopy(result)

    @staticmethod
    def find(state, collection, key, value):
        for row in state[collection]:
            if row[key] == value:
                return row
        raise KeyError("记录不存在，请刷新后重试。")

    def append(self, collection, row, *, request=None, fields=()):
        def add(state):
            if self.store and request and state[collection]:
                old = state[collection][0]
                if any(old[k] != row[k] for k in fields):
                    raise Conflict("同一请求的内容已改变。")
                return old
            state[collection].insert(0, row)
            return row

        return self.update(add, only={}, requests={collection: request} if request else None)

    def resolve(self, ticket_id, reply):
        def save(state):
            row = self.find(state, "tickets", "ticket_id", ticket_id)
            if row["status"] != "needs_human_review":
                raise Conflict("该问题已处理。")
            row.update(status="resolved", answer_de=reply, resolved_at=stamp())
            return row

        return self.update(save, only={"tickets": ticket_id})

    def decide(self, plan_id, decision, note):
        def save(state):
            row = self.find(state, "plans", "plan_id", plan_id)
            if row["status"] != "pending_review" or row["delivery"] != "ready":
                raise Conflict("该方案当前不可审核。")
            row.update(status=decision, decision_note=note, decided_at=stamp())
            return row

        return self.update(save, only={"plans": plan_id})

    def metrics(self):
        report = self.snapshot("report")["report"]
        if report:
            return {**Report.model_validate(report).calculate(), "source": "workspace"}
        weeks = self.defaults["analytics"]["weeks"]
        inputs = [{k: w[k] for k in ("clicks", "attributed_orders")} for w in weeks]
        return {
            **Report(start=weeks[0]["start"], previous=inputs[0], current=inputs[1]).calculate(),
            "source": self.defaults["analytics"].get("source", "example"),
        }

    def save_report(self, report: Report):
        def save(state):
            state["report"] = report.model_dump(mode="json")
            return report.calculate()

        return self.update(save, only={"report": None})
