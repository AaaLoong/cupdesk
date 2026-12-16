# Proposal

## Why

顾客使用不同的中德文措辞询问同一项商品属性时，单靠关键词可能漏掉有依据的问题。

## What Changes

为客服增加可选的语义检索。只对本轮商品资料建立内存索引，保留原有的查证与人工交接规则。

## Capabilities

### New Capabilities

- `fact-vector-retrieval` — 在关键词未命中时，从当前商品的有效事实中选择候选依据。

### Modified Capabilities

无。

## Impact

复用现有 OpenAI SDK，不引入数据库或常驻服务。默认配置不启用外部调用。
