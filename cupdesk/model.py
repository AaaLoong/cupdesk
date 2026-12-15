"""可选的 OpenAI 文案适配器。离线运行不构造客户端。"""

import json
from contextlib import nullcontext
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, ConfigDict


class CareText(BaseModel):
    """模型只能选择已经核准的两组措辞，不能增加商品承诺。"""

    model_config = ConfigDict(extra="forbid", strict=True)
    body: Literal[
        "Der Becherkörper ist spülmaschinengeeignet.",
        "Der Becherkörper darf in die Spülmaschine.",
    ]
    lid: Literal[
        "Den Deckel bitte von Hand spülen.",
        "Bitte spülen Sie den Deckel von Hand.",
    ]


def generate_copy(model: str, original: str, care: dict, *, client: OpenAI | None = None) -> str:
    context = nullcontext(client) if client is not None else OpenAI(timeout=30, max_retries=1)
    with context as api:
        result = api.responses.parse(
            model=model,
            instructions=(
                "校对德语随行杯清洗文案。原稿仅供纠错，依据商品事实分别选择"
                "杯身和杯盖的德语措辞。不得将清洗条件扩展到整杯。"
            ),
            input=json.dumps({"original_de": original, "facts": care}, ensure_ascii=False),
            text_format=CareText,
            store=False,
        )
    if result.status != "completed" or result.output_parsed is None:
        raise ValueError("模型未返回完整的清洗说明，停止生成候选稿。")
    text = result.output_parsed
    return f"{text.body} {text.lid}"
