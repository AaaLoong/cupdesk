# Proposal

## Why

第一阶段只有静态页面和接口声明，无法检验数据如何经过各模块。新阶段为同一份虚构样本增加可运行的最小 Python 工作流，保留原有离线页面。

## What Changes

- 使用 LangGraph 执行内容、客服、投放和数分节点。事实来自本地文件，不接数据库。
- RabbitMQ 负责可选的待审通知，OpenAI Responses API 提供可选的文案生成入口。默认模式不访问外部服务。

## Capabilities

### New Capabilities

- `agent-runtime` — 从输入推导四组结果，并按预算分支决定是否生成审核通知。

### Modified Capabilities

无。首期静态样例及其验收记录保留。

## Impact

增加 Python 依赖、命令行入口和自动化测试。网页仍可独立打开，不连接 Python 进程。
