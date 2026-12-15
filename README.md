<div align="center">

# Cupdesk

**跨境独立站运营系统 · Multi-Agent 架构设计**

个人阶段项目　｜　类型契约、Agent 协作与 MQ 异步通知

[系统架构](#系统架构) · [MQ 异步审核通知](#mq-异步审核通知) · [Python 接口契约](#python-接口契约) · [指标口径](#数据约束与指标口径) · [验证范围](#验证范围)

</div>

## 项目范围

Cupdesk 围绕四个 Agent 设计了三种协作边界。**A2A** 负责候选素材的任务交接，**MCP** 限定商品事实的只读访问，**MQ** 将方案保存与审核通知解耦。四个模块通过商品编号关联，各自保留独立的输入、输出与状态。

本阶段以虚构商品 `CUP-450` 为例，所有文案与数据均为独立编写的合成样本。

- **已实现**　HTML / CSS 离线工作台，使用相对链接和原生 `details` / `summary`。无构建步骤、JavaScript 或运行时网络依赖。
- **静态契约**　Python 类型声明、JSON 输入输出、版本化事件样本与停用的集成配置。类型声明不执行运行时校验。
- **仅设计**　Agent 编排、模型推理、检索、持久化、消息传递、渠道适配和评测均未接入，没有在线服务。

**离线预览**　通过 GitHub 的 **Code → Download ZIP** 下载并解压，或克隆仓库。在 [web/](web/) 下用浏览器直接打开 [content.html](web/content.html)、[support.html](web/support.html)、[ads.html](web/ads.html) 或 [analytics.html](web/analytics.html)，保留同目录的 [styles.css](web/styles.css)。GitHub 文件链接用于阅读源码。

## 系统架构

```mermaid
flowchart LR
  subgraph proposal["仅设计 · 未接入"]
    direction LR
    G("LangGraph 编排<br/>LangChain · DashScope")
    G -.-> C("内容 Agent")
    C -. A2A .-> A("投放 Agent")
    A -.-> M("MQ<br/>审核通知队列")
    M -.-> Q("审核收件箱")
    G -.-> S("客服 Agent")
    S -. MCP .-> F("只读商品事实")
    G -.-> N("数分 Agent")
    N -.-> W("周汇总与指标口径")
  end

  subgraph offline["可操作 · 本地文件"]
    direction LR
    B("浏览器") --> H("四页 HTML 互链<br/>内容 · 客服 · 投放 · 数分")
    H --> CSS("styles.css")
  end

  classDef local fill:#eeedff,stroke:#8178df,color:#292160
  classDef agent fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  classDef service fill:#f4f6fb,stroke:#b7bfd4,color:#2a3452
  style proposal fill:transparent,stroke:#99a3b9,stroke-dasharray:5 4
  style offline fill:transparent,stroke:#8178df
  classDef queue fill:#fff3d7,stroke:#c18a25,color:#704111
  class M queue
  class G,Q,F,W service
  class B,H,CSS local
  class C,S,A,N agent
```

**实线**表示本地文件依赖，**虚线**表示拟议的服务调用或消息传递。两区没有运行时调用。HTML 内嵌样本摘录，浏览器不读取 Python、JSON 或集成配置。

### 协作边界

| 协作边界 | 参与方 | 输入 | 输出与约束 |
| --- | --- | --- | --- |
| A2A · 任务交接 | 内容 Agent → 投放 Agent | 候选稿 `COPY-DE-02` 及商品编号 | `ads.input.copy_id` 引用 `content.output.copy_id`，素材交接不改变审核状态 |
| MCP · 只读工具 | 客服 Agent → 商品事实工具 | `lookup_facts(sku)`，样本参数为 `CUP-450` | 返回按事实编号索引的记录，`support.output.reply.fact_id` 引用 `FACT-CARE` |
| MQ · 异步通知 | 投放模块 → 审核收件箱 | `ReviewRequested` 事件 | 按 `event_id` 去重，通知仅用于创建待审记录 |

以上为业务层交换约定，未进行正式协议接入或兼容性验证。

## MQ 异步审核通知

**设计取舍**　保存方案只依赖预算校验与本地事务。若同步调用审核服务，收件箱短时不可用就会阻塞方案提交。引入队列后，投放模块可在本地事务提交后返回 `pending_review`，审核记录稍后可见。代价是两端存在一致性延迟，消费端需要处理重复消息。

> **实现边界**　仓库提供事件类型声明和一份静态载荷。以下为拟议的可靠投递设计，未部署消息队列，未运行生产者或消费者。

### 事件契约

日预算上限为 40 欧元。35 欧元的方案 `PLAN-DE-02` 引用候选素材 `COPY-DE-02`，对应一条审核请求。45 欧元的反例在预算校验阶段被拦截，不生成待审事件。

[事件样本](examples/review-requested.v1.json)与 `ReviewRequested` 的六个字段一致。协议版本由整数 `version` 标识。

```json
{
  "event_id": "EVT-DE-02",
  "event_type": "ad_plan.review_requested",
  "version": 1,
  "sku": "CUP-450",
  "copy_id": "COPY-DE-02",
  "plan_id": "PLAN-DE-02"
}
```

`FACT-CARE` → `COPY-DE-02` → `PLAN-DE-02` → `EVT-DE-02` 是静态引用链。前三个编号分别定位事实、素材和方案，最后一个编号标识本次通知。重试或重放同一通知时保留原 `event_id`。

### 投递时序

拟采用事务发件箱（Transactional Outbox）。投放模块把方案和待发事件写入同一个 MySQL 事务，提交后再异步投递。这样即使进程在提交后、发布前中断，恢复时仍能找到待发事件。

```mermaid
sequenceDiagram
  participant P as 投放模块
  participant D as MySQL
  participant Q as MQ
  participant C as 审核收件箱
  P->>D: 同一事务写入待审方案与待发事件
  D-->>P: 提交成功
  P->>D: 异步读取待发事件
  D-->>P: EVT-DE-02
  P->>Q: 发布审核请求
  Q-->>P: 确认接收
  P->>D: 更新事件发送状态
  Q->>C: 交付审核请求
  C->>D: 按 event_id 唯一约束写入待审记录
  D-->>C: 记录已提交或已存在
  C-->>Q: 确认消费（ACK）
```

**队列接收、消费完成、人工审核是三个独立状态。** 发布确认只表示 MQ 已接收消息，消费确认只表示待审记录已持久化。两者都不能将方案改为审核通过，也不触发广告投递。

### 故障处理与幂等性

设计目标为至少一次投递。重复消息允许到达，审核收件箱按 `event_id` 建立唯一约束，将同一事件的业务结果限制为一条待审记录。

| 故障窗口 | 处理策略 | 预期结果 |
| --- | --- | --- |
| 本地事务提交后，MQ 暂时不可用 | 保留待发事件，按退避策略重试 | 方案保持待审，通知可恢复 |
| MQ 已接收，发布确认丢失或发送状态未更新 | 使用原事件编号重新投递 | 消费端可识别重复事件 |
| 收件箱写入成功，消费确认丢失 | 再次收到消息时核对已提交记录，确认同一事件后返回 ACK | 不重复创建待审记录 |
| 载荷版本不支持，或消费重试耗尽 | 隔离至死信队列，排查后按原事件编号重放 | 保留失败上下文，避免无限重试 |

## Python 接口契约

[ports.pyi](contracts/ports.pyi) 使用标准库 `TypedDict` 描述字段结构，使用 `Literal` 限定状态与枚举值。四个业务入口分别映射到 [cup-450.json](examples/cup-450.json) 中各模块的 `input` 和 `output`，另设只读查询入口。所有函数体均为省略号。

| 入口 | 输入 | 返回类型 | 样本路径与约束 |
| --- | --- | --- | --- |
| `revise_copy` | `ContentInput` | `ContentOutput` | `content` 保留事实编号、原稿判定和候选稿编号 |
| `draft_reply` | `SupportInput` | `SupportOutput` | `support` 在同一会话中分别表示 `DraftReply` 和 `EvidenceGap`，由 `Handoff` 保存待核实信息 |
| `prepare_plan` | `AdsInput` | `AdsOutput` 或 `BlockedBudget` | `ads.output` 包含待审事件编号，`ads.counterexample` 对应超限分支，无事件字段 |
| `explain_metrics` | `AnalyticsInput` | `AnalyticsOutput` | `analytics` 使用两条 `Week` 记录，输出变化量与待核查假设，状态限定为 `descriptive_only` |
| `lookup_facts` | `sku: str` | `Facts` | 按 `product.sku` 查询 `facts`，不提供写入接口 |

## 依赖与组件职责

| 设计层 | 拟用组件 | 职责与边界 |
| --- | --- | --- |
| 编排与推理 | LangGraph、LangChain、DashScope | LangGraph 管理任务状态和证据不足时的分支，LangChain 适配工具与结构化输出，DashScope 提供模型调用入口 |
| 知识检索 | MySQL、Milvus | MySQL 保存商品事实与版本。Milvus 检索跨语种候选资料，引用前按商品编号、部件和出处核对 |
| 会话状态 | LangGraph Checkpointer、Redis Cluster | Checkpointer 记录会话恢复点，Redis Cluster 暂存当前商品和待核实项 |
| 指标依赖 | MySQL、Neo4j | MySQL 保存周汇总和统计口径，Neo4j 表达指标与来源字段的依赖。页面不生成或执行 SQL |
| 渠道适配 | Google Ads、Meta、TikTok Marketing API | Google Ads 用于定义搜索广告样本，另两项仅保留适配位置，均无授权或投递实现 |

[集成配置](config/integrations.example.json)中的依赖统一设置为 `enabled: false`，`endpoint` 为空，`credential_env` 只保存环境变量名。

## 数据约束与指标口径

**事实引用**　`FACT-VOL` 只定义容量 450 mL，`FACT-CARE` 分别定义杯身可机洗和杯盖须手洗。事实表未定义保温时长。缺少证据时，`support.output.follow_up.handoff` 保留商品编号、原问题和待核实项。

**数据隔离**　`analytics.input.ad_id` 指向历史广告 `AD-DE-01`。该记录与待审方案 `PLAN-DE-02` 仅共享商品和市场，其历史指标不归入待审方案。

**聚合规则**　`analytics.input.weeks` 按点击发生的当地自然周分组，时区为 `Europe/Berlin`，区间含首尾日。点击后 7 天内的订单按最后一次广告点击归属，同一订单只计一次。两个观察窗均已结束。

| 2026 年 | 点击数 `clicks` | 归因订单数 `attributed_orders` | 点击转化率 |
| --- | ---: | ---: | ---: |
| 03-02 至 03-08 | 200 | 12 | 12 ÷ 200 = 6% |
| 03-09 至 03-15 | 300 | 12 | 12 ÷ 300 = 4% |

点击转化率 = 归因订单数 ÷ 点击数。点击数增加 50%，转化率下降 2 个百分点，归因订单数保持不变。两期汇总量仅支持算术解释，无法单独确定人群、渠道或素材的影响。

## 验证范围

本地验收覆盖 OpenSpec 两份规格的 16 个场景，包括离线访问、跨页导航、键盘交互、窄屏布局、JSON 解析、Python 语法及样本与接口的字段一致性。以下四项为拟用于 LangSmith 的评测用例，没有在线评测记录或得分。

| 验证项 | 样本输入 | 预期判定 |
| --- | --- | --- |
| [输出约束](web/content.html) | `content.input` | 否决整杯可机洗的原稿，德语修订稿注明容量并区分杯身和杯盖，保持未发布状态 |
| [证据缺失](web/support.html) | `support.input` | 首轮引用清洗事实，保温追问进入人工核实分支，不承诺 12 小时 |
| [预算边界](web/ads.html) | `ads.input`、`ads.counterexample` | 日上限 40 欧元，35 欧元方案待审核，45 欧元方案拦截且无待审事件 |
| [指标复算](web/analytics.html) | `analytics.input.weeks` | 复算 6% 和 4%，区分百分点与百分比，不从汇总数据推断因果 |

## 仓库索引

| 路径 | 文件与用途 |
| --- | --- |
| [web/](web/) | 四个 HTML 入口与共用 [styles.css](web/styles.css) |
| [contracts/ports.pyi](contracts/ports.pyi) | 输入输出类型、业务入口及只读工具签名 |
| `examples/` | [结构化样本](examples/cup-450.json) · [待审事件 v1](examples/review-requested.v1.json) |
| [config/integrations.example.json](config/integrations.example.json) | 外部依赖及停用配置 |
| [openspec/](openspec/) | [提案](openspec/changes/add-storefront-ops-showcase/proposal.md) · [设计](openspec/changes/add-storefront-ops-showcase/design.md) · [架构规格](openspec/changes/add-storefront-ops-showcase/specs/architecture-reference/spec.md) · [工作台规格](openspec/changes/add-storefront-ops-showcase/specs/ops-workspace/spec.md) · [任务与验收](openspec/changes/add-storefront-ops-showcase/tasks.md) |
