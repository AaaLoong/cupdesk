"""CUP-450 的静态契约。字段与 examples/ 中的合成样本同名。"""

from typing import Literal, TypedDict

FactId = Literal["FACT-VOL", "FACT-CARE"]

class Product(TypedDict):
    sku: str
    name: str
    market: str
    locale: str

class VolumeFact(TypedDict):
    capacity_ml: int

class CareFact(TypedDict):
    body: str
    lid: str

# 连字符是事实编号的一部分。
Facts = TypedDict("Facts", {"FACT-VOL": VolumeFact, "FACT-CARE": CareFact})

def lookup_facts(sku: str) -> Facts: ...

class ContentInput(TypedDict):
    sku: str
    locale: str
    fact_ids: list[FactId]
    original_de: str

class ContentOutput(TypedDict):
    original_status: Literal["rejected"]
    copy_id: str
    status: Literal["candidate"]
    title_de: str
    description_de: str

def revise_copy(request: ContentInput) -> ContentOutput: ...

class SupportInput(TypedDict):
    sku: str
    locale: str
    question_de: str
    follow_up_de: str

class DraftReply(TypedDict):
    status: Literal["draft"]
    answer_de: str
    fact_id: FactId

class Handoff(TypedDict):
    sku: str
    question_de: str
    verify: str

class EvidenceGap(TypedDict):
    status: Literal["needs_human_review"]
    reason: str
    handoff: Handoff

class SupportOutput(TypedDict):
    reply: DraftReply
    follow_up: EvidenceGap

def draft_reply(request: SupportInput) -> SupportOutput: ...

class AdsInput(TypedDict):
    sku: str
    market: str
    copy_id: str
    audience: str
    channel: str
    currency: Literal["EUR"]
    daily_budget: int
    daily_limit: int

class AdsOutput(TypedDict):
    plan_id: str
    status: Literal["pending_review"]
    event_id: str

class BlockedBudget(TypedDict):
    currency: Literal["EUR"]
    daily_budget: int
    daily_limit: int
    status: Literal["blocked"]
    reason: str

def prepare_plan(request: AdsInput) -> AdsOutput | BlockedBudget: ...

class ReviewRequested(TypedDict):
    event_id: str
    event_type: Literal["ad_plan.review_requested"]
    version: Literal[1]
    sku: str
    copy_id: str
    plan_id: str

class Week(TypedDict):
    start: str
    end: str
    clicks: int
    attributed_orders: int

class AnalyticsInput(TypedDict):
    sku: str
    market: str
    ad_id: str
    question: str
    timezone: str
    group_by: str
    attribution: str
    windows_closed: bool
    weeks: list[Week]

class AnalyticsOutput(TypedDict):
    status: Literal["descriptive_only"]
    click_change_pct: int
    order_change: int
    previous_cvr_pct: int
    current_cvr_pct: int
    cvr_change_pp: int
    conclusion: str
    hypotheses: list[str]

def explain_metrics(request: AnalyticsInput) -> AnalyticsOutput: ...
