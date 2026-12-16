"""对同一商品的容量和清洗事实做内存余弦检索。"""

import asyncio
import math

from openai import AsyncOpenAI

# 相似度只用于选择候选依据，不能解释为正确率。
MIN_SCORE = 0.50
MIN_MARGIN = 0.05


def _unit(values: list[float]) -> list[float]:
    if not values or any(type(v) not in (int, float) for v in values):
        raise ValueError("无效的向量数据。")
    length = math.hypot(*values)
    if not math.isfinite(length) or not length:
        raise ValueError("向量长度无效。")
    return [v / length for v in values]


async def _embed(model: str, texts: list[str]) -> list[list[float]]:
    async with AsyncOpenAI(timeout=10, max_retries=0) as api:
        response = await api.embeddings.create(model=model, input=texts, encoding_format="float")
    rows = sorted(response.data, key=lambda item: item.index)
    if [item.index for item in rows] != list(range(len(texts))):
        raise ValueError("向量返回与输入未对齐。")
    vectors = [_unit(item.embedding) for item in rows]
    if len({len(v) for v in vectors}) != 1:
        raise ValueError("向量维度不一致。")
    return vectors


class FactIndex:
    """单工作区只缓存最新一组商品向量，不保存问题向量。"""

    def __init__(self, model: str):
        self.model = model
        self._lock = asyncio.Lock()
        self._key = None
        self._vectors: list[list[float]] = []

    async def search(self, sku: str, facts: dict, question: str) -> str | None:
        care = facts["FACT-CARE"]
        documents = {
            "FACT-VOL": f"随行杯容量 · Fassungsvermögen · {facts['FACT-VOL']['capacity_ml']} mL",
            "FACT-CARE": f"杯身与杯盖清洗方式 · Reinigung · {care['body']}，{care['lid']}",
        }
        key = (self.model, sku, tuple(documents.items()))
        async with self._lock:
            if key != self._key:
                *vectors, query = await _embed(self.model, [*documents.values(), question])
                self._key, self._vectors = key, vectors
            else:
                vectors = self._vectors
                (query,) = await _embed(self.model, [question])

        ranked = sorted(
            ((math.sumprod(v, query), ref) for ref, v in zip(documents, vectors, strict=True)),
            reverse=True,
        )
        (score, ref), (runner_up, _) = ranked
        if score < MIN_SCORE or score - runner_up < MIN_MARGIN:
            return None
        return ref
