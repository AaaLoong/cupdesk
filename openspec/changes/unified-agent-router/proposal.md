# Proposal

## Why

运营人员常在同一条请求中要求改稿、提交审核和比较历史指标。跨页面重复录入素材编号和预算容易造成错配。

## What Changes

- 在工作台首页提供统一对话入口，保留四个独立业务页面。
- 通过 LangGraph 识别任务组合、执行依赖、汇总结果。复用现有工作区与审批约束。
- 支持会话内补充缺失信息、历史记录及重复请求保护。

## Capabilities

### New Capabilities

- `conversation-routing` — 一次请求触发一项或多项运营任务，返回可追溯结果。

### Modified Capabilities

无。

## Impact

增加本机对话接口、工作区会话记录和前端路由。默认无需模型密钥。
