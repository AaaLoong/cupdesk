"""商品校对与客服流程。只允许已核验的商品属性进入答复。"""

import asyncio
import re
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context
from openai import OpenAIError
from pydantic import Field

from .agents import _care
from .knowledge import fact_server, read_facts
from .model import generate_copy
from .vectors import FactIndex
from .workspace import Conflict, Form, new_id, stamp


class CopyRequest(Form):
    original_de: str = Field(min_length=2, max_length=800)
    tone: Literal["standard", "compact"] = "standard"


class Question(Form):
    question: str = Field(min_length=2, max_length=600)
    order_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


class Turn(TypedDict, total=False):
    question: str
    facts: dict
    matched: list[str]
    unsupported: bool
    missing: bool
    retrieval: str
    status: str
    answer_de: str
    explanation: str


TERMS = {
    "FACT-CARE": re.compile(
        r"洗碗机|机洗|手洗|清洗|洗涤|怎么洗|spül|spuel|reinig|abwasch|dishwasher|wash"
    ),
    "FACT-VOL": re.compile(
        r"容量|多少毫升|能装多少|volumen|fassungs|wie viel|wieviel|milliliter|\bml\b|capacity"
    ),
}
UNVERIFIED = re.compile(
    r"保温|小时|温度|保冷|密封|漏水|材质|微波|运输|发货|退货|价格|多少钱|运费|"
    r"preis|kostet|kosten|price|shipping|versandkosten|"
    r"stunde|warm|heiß|heiss|kalt|dicht|material|mikrowelle|versand|liefer|garantie|"
    r"therm|hour|leak|temperatur|度数|grad|°"
)


def match_claims(state: Turn):
    question = state["question"].casefold()
    matched = [key for key, pattern in TERMS.items() if pattern.search(question)]
    return {"matched": matched, "unsupported": bool(UNVERIFIED.search(question))}


def answer(state: Turn):
    facts = state["facts"]
    de, zh = [], []
    if "FACT-CARE" in state["matched"]:
        _care(facts)
        de.append(
            "Nur der Becherkörper darf in die Spülmaschine. Bitte spülen Sie den Deckel von Hand."
        )
        zh.append("只有杯身可机洗，杯盖请手洗。")
    if "FACT-VOL" in state["matched"]:
        ml = facts["FACT-VOL"]["capacity_ml"]
        de.append(f"Der Becher fasst {ml} ml.")
        zh.append(f"随行杯容量为 {ml} mL。")
    return {"status": "draft", "answer_de": " ".join(de), "explanation": "".join(zh)}


def handoff(state: Turn):
    return {
        "status": "needs_human_review",
        "answer_de": "",
        "explanation": (
            "语义检索暂不可用，请人工核实后登记答复。"
            if state.get("retrieval") == "unavailable"
            else "当前资料无法覆盖全部问题，请核实后登记答复。"
        ),
    }


class Operations:
    def __init__(self, workspace, model: str | None, embedding_model: str = ""):
        self.workspace = workspace
        self.model = model
        self.index = FactIndex(embedding_model) if embedding_model else None
        self.server = fact_server(workspace.catalog)
        graph = StateGraph(Turn)
        graph.add_node("retrieve", self.retrieve)
        graph.add_node("match", match_claims)
        graph.add_node("answer", answer)
        graph.add_node("handoff", handoff)
        graph.add_edge(START, "retrieve")
        graph.add_edge(START, "match")
        graph.add_node("check", self.check)
        graph.add_edge(["match", "retrieve"], "check")
        graph.add_conditional_edges(
            "check",
            lambda s: "handoff" if s["missing"] else "answer",
            {"handoff": "handoff", "answer": "answer"},
        )
        graph.add_edge("answer", END)
        graph.add_edge("handoff", END)
        self.graph = graph.compile()

    async def retrieve(self, state: Turn):
        sku = self.workspace.catalog["product"]["sku"]
        return {"facts": await read_facts(self.server, sku)}

    async def check(self, state: Turn):
        if not state["facts"]:
            raise RuntimeError("未能读取商品资料。")
        if state["unsupported"]:
            return {"missing": True, "retrieval": "unsupported"}
        if state["matched"]:
            return {
                "missing": not set(state["matched"]).issubset(state["facts"]),
                "retrieval": "keyword",
            }
        if self.index is None:
            return {"missing": True, "retrieval": "unmatched"}
        try:
            ref = await self.index.search(
                self.workspace.catalog["product"]["sku"], state["facts"], state["question"]
            )
        except (OpenAIError, OSError, ValueError, TypeError, AttributeError, OverflowError):
            return {"missing": True, "retrieval": "unavailable"}
        if ref not in state["facts"] or ref not in TERMS:
            return {"missing": True, "retrieval": "unmatched"}
        return {"matched": [ref], "missing": False, "retrieval": "vector"}

    async def ask(self, question: str, *, request_id=None, order_id=None):
        if request_id and self.workspace.store:
            old = self.workspace.store.by_request("tickets", request_id)
            if old:
                if old["question"] != question or old.get("order_id") != order_id:
                    raise Conflict("同一请求的问题已改变。")
                return old
        merch = getattr(self.workspace, "merch", None)
        if merch:
            sku = self.workspace.catalog["product"]["sku"]
            if order_id:
                from .commerce import order_reply

                verified = order_reply(merch.accounts, sku, order_id, question)
            else:
                verified = merch.question(sku, question)
            if verified:
                row = {
                    **verified,
                    "ticket_id": new_id("CS"),
                    "question": question,
                    "created_at": stamp(),
                }
                return self.workspace.append(
                    "tickets",
                    row,
                    request=request_id,
                    fields=("question", "order_id") if order_id else ("question",),
                )
        with tracing_context(enabled=False):
            turn = await self.graph.ainvoke({"question": question})
        result = {
            k: turn[k] for k in ("question", "status", "answer_de", "explanation", "retrieval")
        }
        result.update(ticket_id=new_id("CS"), created_at=stamp(), fact_ids=turn["matched"])
        return self.workspace.append("tickets", result, request=request_id, fields=("question",))

    async def revise(self, request: CopyRequest, *, request_id=None):
        if request_id and self.workspace.store:
            old = self.workspace.store.by_request("copies", request_id)
            if old:
                if any(old[k] != v for k, v in request.model_dump().items()):
                    raise Conflict("同一请求的文案输入已改变。")
                return old
        facts = self.workspace.catalog["facts"]
        care = _care(facts)
        original = request.original_de
        if not TERMS["FACT-CARE"].search(original.casefold()):
            raise ValueError("请提供涉及清洗方式的原稿。")
        if self.model:
            text = await asyncio.to_thread(generate_copy, self.model, original, care)
        elif request.tone == "compact":
            text = "Becherkörper: spülmaschinengeeignet. Deckel: nur Handwäsche."
        else:
            text = "Der Becherkörper ist spülmaschinengeeignet. Den Deckel bitte von Hand spülen."
        if re.search(r"gesamt|komplett|ganz|整杯|全部", original.casefold()):
            reason = "原稿将机洗范围扩大到整杯，已拆分杯身与杯盖的清洗条件。"
        elif UNVERIFIED.search(original.casefold()):
            reason = "已移除清洗依据之外的承诺，请另行核实。"
        else:
            reason = "按商品资料重写清洗说明，保留杯身与杯盖的适用条件。"
        copy = {
            **request.model_dump(),
            "copy_id": new_id("COPY"),
            "status": "candidate",
            "created_at": stamp(),
            "description_de": text,
            "title_de": f"Reisebecher · {facts['FACT-VOL']['capacity_ml']} ml",
            "reason": reason,
            "fact_ids": ["FACT-VOL", "FACT-CARE"],
        }
        return self.workspace.append(
            "copies", copy, request=request_id, fields=("original_de", "tone")
        )
