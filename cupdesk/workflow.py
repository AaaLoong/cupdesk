"""LangGraph 只负责组织依赖。所有外部副作用均由显式选项开启。"""

from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from langsmith import tracing_context

from . import agents


class State(TypedDict, total=False):
    inputs: dict
    content: dict
    support: dict
    ads: dict
    analytics: dict
    review: dict


def build_graph(model: str | None = None):
    def write(state: State):
        data = state["inputs"]
        request = data["content"]
        facts = agents.lookup_facts(request["sku"], data)
        return {"content": agents.revise_copy(request, facts, model)}

    def answer(state: State):
        data = state["inputs"]
        request = data["support"]
        facts = agents.lookup_facts(request["sku"], data)
        return {"support": agents.draft_reply(request, facts)}

    def analyze(state: State):
        return {"analytics": agents.explain_metrics(state["inputs"]["analytics"])}

    def plan(state: State):
        request = state["inputs"]["ads"]
        return {"ads": agents.prepare_plan(request, state["content"])}

    def notify(state: State):
        return {"review": agents.review_event(state["inputs"]["ads"], state["ads"])}

    graph = StateGraph(State)
    graph.add_node("write", write)
    graph.add_node("answer", answer)
    graph.add_node("analyze", analyze)
    graph.add_node("plan", plan)
    graph.add_node("notify", notify)
    for node in ("write", "answer", "analyze"):
        graph.add_edge(START, node)
    graph.add_edge("answer", END)
    graph.add_edge("analyze", END)
    graph.add_edge("write", "plan")
    graph.add_conditional_edges(
        "plan",
        lambda state: state["ads"]["status"],
        {"pending_review": "notify", "blocked": END},
    )
    graph.add_edge("notify", END)
    return graph.compile()


def run(sample: dict, *, budget: int | None = None, model: str | None = None) -> dict:
    product = sample["product"]
    names = ("content", "support", "ads", "analytics")
    inputs = {name: dict(sample[name]["input"]) for name in names}
    if product["sku"] != "CUP-450" or any(v["sku"] != product["sku"] for v in inputs.values()):
        raise ValueError("四个模块必须引用同一演示商品 CUP-450。")
    if budget is not None:
        inputs["ads"]["daily_budget"] = budget
    inputs.update(product=product, facts=sample["facts"])
    # 即使宿主环境启用了全局追踪，也不向外发送样本。
    with tracing_context(enabled=False):
        result = build_graph(model).invoke({"inputs": inputs})
    return {name: value for name, value in result.items() if name != "inputs"}
