"""单进程工作区。写入成功后才替换可见状态。"""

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


class Conflict(ValueError):
    """记录已被其他操作处理。"""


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
        if path.exists():
            self.data = json.loads(path.read_text("utf-8"))
            if self.data.get("version") != 1:
                raise ValueError("无法识别工作区版本，已停止写入。")
        else:
            self.data = {"version": 1, "copies": [], "tickets": [], "plans": [], "report": None}

    def snapshot(self) -> dict:
        with self.lock:
            return deepcopy(self.data)

    def update(self, change):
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

    def append(self, collection, row):
        def add(state):
            state[collection].insert(0, row)
            return row

        return self.update(add)

    def resolve(self, ticket_id, reply):
        def save(state):
            row = self.find(state, "tickets", "ticket_id", ticket_id)
            if row["status"] != "needs_human_review":
                raise Conflict("该问题已处理。")
            row.update(status="resolved", answer_de=reply, resolved_at=stamp())
            return row

        return self.update(save)

    def decide(self, plan_id, decision, note):
        def save(state):
            row = self.find(state, "plans", "plan_id", plan_id)
            if row["status"] != "pending_review" or row["delivery"] != "ready":
                raise Conflict("该方案当前不可审核。")
            row.update(status=decision, decision_note=note, decided_at=stamp())
            return row

        return self.update(save)

    def metrics(self):
        report = self.snapshot()["report"]
        if report:
            return {**Report.model_validate(report).calculate(), "source": "workspace"}
        weeks = self.defaults["analytics"]["weeks"]
        inputs = [{k: w[k] for k in ("clicks", "attributed_orders")} for w in weeks]
        return {
            **Report(start=weeks[0]["start"], previous=inputs[0], current=inputs[1]).calculate(),
            "source": "example",
        }

    def save_report(self, report: Report):
        def save(state):
            state["report"] = report.model_dump(mode="json")
            return report.calculate()

        return self.update(save)
