"""四个单商品样例节点的业务规则。只读取输入，不加载预期结果。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .model import generate_copy

if TYPE_CHECKING:
    from contracts.ports import (
        AdsInput,
        AdsOutput,
        AnalyticsInput,
        AnalyticsOutput,
        BlockedBudget,
        ContentInput,
        ContentOutput,
        Facts,
        ReviewRequested,
        SupportInput,
        SupportOutput,
    )


def lookup_facts(sku: str, catalog: dict) -> Facts:
    if sku != catalog["product"]["sku"]:
        raise ValueError("商品编号与事实来源不一致。")
    return catalog["facts"]


def _care(facts: Facts) -> dict:
    care = facts.get("FACT-CARE")
    if care != {"body": "杯身可机洗", "lid": "杯盖须手洗"}:
        raise ValueError("清洗依据缺失或发生变化，不能复用已核准的德语措辞。")
    return care


def revise_copy(request: ContentInput, facts: Facts, model: str | None = None) -> ContentOutput:
    if request["locale"] != "de-DE" or set(request["fact_ids"]) != {"FACT-VOL", "FACT-CARE"}:
        raise ValueError("本例只处理具有容量和清洗依据的德语稿件。")
    care = _care(facts)
    capacity = facts.get("FACT-VOL", {}).get("capacity_ml")
    if type(capacity) is not int or capacity <= 0:
        raise ValueError("缺少有效的容量依据。")
    original = request["original_de"]
    if "gesamte becher ist spülmaschinengeeignet" not in original.casefold():
        raise ValueError("原稿超出本例的整杯机洗纠错范围。")
    description = (
        generate_copy(model, original, care)
        if model
        else "Der Becherkörper ist spülmaschinengeeignet. Den Deckel bitte von Hand spülen."
    )
    return {
        "original_status": "rejected",
        "copy_id": "COPY-DE-02",
        "status": "candidate",
        "title_de": f"Reisebecher · {capacity} ml",
        "description_de": description,
    }


def draft_reply(request: SupportInput, facts: Facts) -> SupportOutput:
    question = request["question_de"].casefold()
    if request["locale"] != "de-DE" or not all(
        part in question for part in ("becher", "deckel", "spülmaschine")
    ):
        raise ValueError("首问不在本例的清洗问答范围内。")
    _care(facts)
    follow_up = request["follow_up_de"]
    if not any(term in follow_up.casefold() for term in ("zwölf stunden", "12 stunden")):
        raise ValueError("追问超出本例的 12 小时保温核实范围。")
    if set(facts) != {"FACT-VOL", "FACT-CARE"}:
        raise ValueError("追问或商品资料已变化，需要重新核实保温依据。")
    return {
        "reply": {
            "status": "draft",
            "answer_de": (
                "Nein, nur der Becherkörper darf in die Spülmaschine. "
                "Bitte spülen Sie den Deckel von Hand."
            ),
            "fact_id": "FACT-CARE",
        },
        "follow_up": {
            "status": "needs_human_review",
            "reason": "商品资料未说明保温时长。",
            "handoff": {
                "sku": request["sku"],
                "question_de": follow_up,
                "verify": "请人工核实是否有支持 12 小时保温的测试依据。",
            },
        },
    }


def prepare_plan(request: AdsInput, copy: ContentOutput) -> AdsOutput | BlockedBudget:
    if copy["status"] != "candidate" or request["copy_id"] != copy["copy_id"]:
        raise ValueError("投放输入没有引用本次的候选稿。")
    budget, limit = request["daily_budget"], request["daily_limit"]
    if request["currency"] != "EUR" or any(type(v) is not int or v <= 0 for v in (budget, limit)):
        raise ValueError("日预算与上限必须为正整数欧元。")
    if budget > limit:
        return {
            "currency": "EUR",
            "daily_budget": budget,
            "daily_limit": limit,
            "status": "blocked",
            "reason": f"日预算超出上限 {budget - limit} 欧元，不进入审核。",
        }
    return {"plan_id": "PLAN-DE-02", "status": "pending_review", "event_id": "EVT-DE-02"}


def review_event(request: AdsInput, plan: AdsOutput) -> ReviewRequested:
    if plan["status"] != "pending_review":
        raise ValueError("只有待审方案可以通知审核方。")
    return {
        "event_id": plan["event_id"],
        "event_type": "ad_plan.review_requested",
        "version": 1,
        "sku": request["sku"],
        "copy_id": request["copy_id"],
        "plan_id": plan["plan_id"],
    }


def explain_metrics(request: AnalyticsInput) -> AnalyticsOutput:
    if not request["windows_closed"] or len(request["weeks"]) != 2:
        raise ValueError("需要两期已结束的观察窗。")
    before, after = request["weeks"]
    for week in (before, after):
        if week["clicks"] <= 0 or week["attributed_orders"] < 0:
            raise ValueError("点击数必须大于零，归因订单数不能为负。")

    def percent(numerator: int, denominator: int) -> int:
        value, remainder = divmod(numerator * 100, denominator)
        if remainder:
            raise ValueError("当前整数百分比契约无法无损表达该结果。")
        return value

    old = percent(before["attributed_orders"], before["clicks"])
    new = percent(after["attributed_orders"], after["clicks"])
    clicks = percent(after["clicks"] - before["clicks"], before["clicks"])
    orders = after["attributed_orders"] - before["attributed_orders"]
    if orders == 0 and clicks > 0 and new < old:
        conclusion = f"转化率下降抵消了点击增长，两周各有 {after['attributed_orders']} 笔归因订单。"
    else:
        conclusion = f"点击数变化 {clicks:+d}%，归因订单变化 {orders:+d} 笔。"
    return {
        "status": "descriptive_only",
        "click_change_pct": clicks,
        "order_change": orders,
        "previous_cvr_pct": old,
        "current_cvr_pct": new,
        "cvr_change_pp": new - old,
        "conclusion": conclusion + "仅凭汇总数据无法确定原因。",
        "hypotheses": ["新增点击是否集中在转化率较低的人群？", "各渠道的点击占比是否发生了变化？"],
    }
