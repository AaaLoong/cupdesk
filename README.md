<div align="center">

# Cupdesk

**跨境独立站运营系统 · Multi-Agent 架构设计**

个人阶段项目　｜　状态编排、证据检索、跨 Agent 协作与可靠通知

[LangGraph](#langgraph-状态编排) · [RAG / Milvus](#rag-与-milvus-证据检索) · [A2A](#a2a-任务交接) · [MCP](#mcp-只读工具) · [MQ](#mq-异步审核通知)

[Python 契约](#python-接口契约) · [模型调用](#langchain-与-dashscope-结构化生成) · [存储与恢复](#mysql-与-redis-cluster-状态管理) · [指标血缘](#neo4j-指标血缘) · [渠道适配](#广告渠道适配) · [LangSmith](#langsmith-评测设计)

</div>

## 项目范围

Cupdesk 将独立站运营拆分为内容、客服、投放和数分四个 Agent。四者共享商品编号，各自拥有独立的任务状态。架构围绕两条路径展开。

| 设计问题 | 数据流 | 关键约束 |
| --- | --- | --- |
| 多轮会话的证据隔离 | 德语问题 → LangGraph 分支 → MCP 查证与 RAG 检索 → 草稿或人工交接 | 清洗资料可以回答杯盖怎么洗，无法证明保温时长 |
| 跨 Agent 任务的完成条件 | 候选稿 → A2A 方案任务 → 预算校验 → MQ 审核通知 | 任务完成、通知送达、人工审核是三个独立结果 |

**交付范围**　已实现四个离线 HTML 页面和原生折叠交互，提供 Python 类型声明、JSON 样本与停用配置。商品 `CUP-450`、文案与数据均为独立创作的虚构样本。

> **实现边界**　下文的节点、协议时序、存储策略、故障处理和评测均为架构设计。仓库没有运行中的 Agent、模型、数据库、消息队列或广告服务。示例编号来自静态样本，额外的运行时字段均属设计建议。

**离线预览**　下载并解压仓库或克隆后，保留 [web/](web/) 下的 [styles.css](web/styles.css)，用浏览器直接打开 [content.html](web/content.html)、[support.html](web/support.html)、[ads.html](web/ads.html) 或 [analytics.html](web/analytics.html)。GitHub 文件链接用于阅读源码。页面无构建步骤、JavaScript 或网络依赖。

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

实线表示浏览器读取的本地文件，虚线表示拟议的服务调用与消息传递。两区没有运行时调用。HTML 内嵌样本摘录，不加载契约、配置或外部资料。

**边界选择**　同一进程内、状态归属一致的步骤直接使用图节点。对端需要自主规划并返回可跟踪的任务时采用 A2A。调用方只需要一次受限查询时采用 MCP。通知可以延迟处理且需要独立重试时采用 MQ。各协议示例只表达业务语义，未做兼容性验证。

## LangGraph 状态编排

**设计决策**　把一个 Agent 内的决策过程建成状态图。客服的清洗问题和保温追问属于同一会话，但证据必须逐轮重新判断。四个 Agent 没有固定执行顺序，历史指标分析也无需等待投放方案。

### 状态归属与并行汇合

```mermaid
flowchart TD
  A("恢复会话并初始化本轮状态") --> B("提取部件与待核实属性")
  A --> C("按 SKU 读取商品事实")
  B --> D{"核验依据"}
  C --> D
  D -->|覆盖完整| E("生成草稿并校验引用")
  D -->|证据不足| F("保存交接摘要")
  D -->|查询失败| G("有限重试或报告暂不可用")
  F --> H("interrupt 等待人工补证")
  H -->|同一线程恢复| I("重读商品事实")
  I --> D
  classDef choice fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  classDef pause fill:#fff3d7,stroke:#c18a25,color:#704111
  class D,E choice
  class F,H pause
```

本例在入口已知 `CUP-450`，问题解析和按商品查证可以并行。若商品编号也需从问题中提取，必须先完成识别。汇合节点使用[多起点边](https://reference.langchain.com/python/langgraph/graph/state/StateGraph/add_edge)等待两个前置节点，避免仅凭先返回的一份结果选路。

| 状态范围 | 拟议字段 | 更新规则 |
| --- | --- | --- |
| 会话 | `sku`、`locale`、对话摘要 | 通过运行配置的 `thread_id` 找到会话。不同顾客即使询问同一商品也使用不同线程 |
| 单轮 | `turn_id`、`claims`、`facts`、`lookup_status` | 新轮次清空上一轮候选证据。解析节点写待核实主张，查询节点写事实及查询状态 |
| 裁决 | `decision`、`fact_ids`、`handoff` | 只有汇合节点决定可答、待核实或查询失败。生成节点不能自行将资料不足改为可答 |

节点按 [LangGraph 状态更新规则](https://docs.langchain.com/oss/python/langgraph/graph-api)返回局部更新。两个并行节点写同一个未定义合并规则的字段可能引发[并发更新错误](https://docs.langchain.com/oss/python/langgraph/errors/INVALID_CONCURRENT_GRAPH_UPDATE)。本例优先拆分写入字段。若多路检索共享候选集合，才为该字段定义 reducer，按事实编号与版本去重，保留各路排名，在汇合后统一排序。这样即使返回顺序改变，裁决仍可复现。

### 中断、恢复与副作用

首轮命中 `FACT-CARE` 后输出草稿。追问保温时长时，沿用商品编号并重新核对保温依据，进入 `needs_human_review`。当前样本到交接摘要为止。若实现人工补证，拟采用以下恢复流程。

1. 交接节点先返回摘要。由 Checkpointer 在步骤边界保存状态，下一节点调用 `interrupt()` 等待补证。
2. 收到补充资料后，使用相同的 `thread_id` 和 `Command(resume=...)` 恢复。补证内容仍须核对来源、商品和版本。若证据仍不充分，继续等待，不自动循环调用模型。
3. [恢复时会从中断节点开头重新执行](https://docs.langchain.com/oss/python/langgraph/interrupts)。等待节点只读状态。任何需要对外写入的动作单独成节点，按业务请求标识去重，避免恢复时重复发送。

**故障判定**　查询节点把可预期的超时转换成明确的失败状态，让汇合节点能区分“没查到数据”和“资料里没有说明”。对未处理的异常，不能假定汇合节点仍会收到完整输入。重试耗尽时报告暂不可用，只有成功读取有效资料后才能判定证据不足。

## RAG 与 Milvus 证据检索

**设计决策**　采用先检索、再生成的[两阶段 RAG](https://docs.langchain.com/oss/python/deepagents/retrieval)。当前商品只有两条已知事实，按 SKU 直接查表即可。只有在资料扩展到多语言说明书、不同部件和多个版本时，才需要向量检索缩小候选范围。

### 从候选片段到可引用事实

```mermaid
flowchart LR
  T("问题与商品") --> R("元数据过滤")
  R --> V("多语向量")
  R --> L("关键词")
  V --> F("RRF 融合<br/>去重重排")
  L --> F
  F --> G{"证据充分"}
  S("MCP 商品事实") --> G
  G -->|是| O("生成并引用")
  G -->|否| H("交接核实")
  classDef key fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  class F,G key
```

1. **切分与索引**　按完整的使用条件切分。保留“杯身可机洗”和“杯盖须手洗”的对应关系，避免把例外条款截断。拟为片段附加 SKU、适用市场、部件、来源版本和事实编号。资料语言单独记录，德语查询仍可召回中文来源。
2. **过滤与召回**　用 Milvus 的[元数据过滤](https://milvus.io/docs/filtered-search.md)限定商品、市场和有效版本。多语向量处理德语问法与中文资料的语义对应，关键词分支处理型号、部件名及同义词。商品编号是过滤条件，不依赖相似度猜测。
3. **合并与重排**　[混合检索](https://milvus.io/docs/multi-vector-search.md)的两路分数不在同一尺度。拟用 [RRF](https://milvus.io/docs/rrf-ranker.md) 按名次累计 `1 / (k + rank)`，未命中的分支贡献为零。再按部件匹配和条件完整性重排。融合分数只决定先检查哪些片段。
4. **回查与生成**　候选片段只提供线索。按只读查询结果确认事实仍有效，再逐项核对回答中的对象、属性、限制和单位。若索引落后于事实版本，丢弃旧片段。直接查询已能完整回答时，检索服务不可用也可以继续。

### 两个容易误判的输入

| 输入与待核实主张 | 可用证据 | 预期判定 |
| --- | --- | --- |
| `Dürfen Becher und Deckel zusammen in die Spülmaschine?`（杯身与杯盖能否一起机洗） | `FACT-CARE` 分别给出杯身和杯盖的清洗规则 | 不能一起机洗。若只召回杯身条款，仍缺少杯盖依据，不能将适用范围扩大到整杯 |
| `Bleibt mein Kaffee zwölf Stunden heiß?`（咖啡能否保温 12 小时） | `FACT-VOL` 只有容量，`FACT-CARE` 只有清洗条件 | 即使两条都排在前列，也没有保温时长证据。保留原问题并交接，不能反向断言保温不足 12 小时 |

**误差定位**　先查正确事实是否进入候选集，再查其是否通过版本和部件核验，最后核对德语句子是否扩大了承诺范围。若生成上下文已包含两条清洗限制，输出仍写“整杯可机洗”，应检查生成和输出校验，继续增大召回数量无法修正该错误。

## A2A 任务交接

**设计决策**　内容 Agent 交付候选稿，投放 Agent 负责检查输入、校验预算并产出方案。调用方只依赖任务状态和交付物，对端可以独立调整内部工作流。两者若始终由同一个进程同步执行，直接调用 `prepare_plan` 即可。独立部署、跨团队维护或需要补充输入时，任务协议才值得引入。

### 从能力发现到交付物

调用方从受信任的 [Agent Card](https://a2a-protocol.org/latest/topics/agent-discovery/) 核对任务能力、输入输出模式及认证要求。本例选择可跟踪的 `Task`。对于一次即可回答、无需后续状态的请求，协议也允许直接返回 `Message`。

```mermaid
sequenceDiagram
  participant C as 内容侧调用方
  participant A as 投放 Agent
  C->>A: 发送候选稿引用与方案参数
  A-->>C: 返回任务标识与上下文标识
  opt 缺少必要的方案参数
    C->>A: Get Task 查询当前状态
    A-->>C: INPUT_REQUIRED 并指出缺失项
    C->>A: 同一任务补充输入，使用新消息编号
  end
  A->>A: 核对素材引用、币种与日预算
  C->>A: Get Task 查询任务结果
  alt 35 欧元在限额内
    A-->>C: COMPLETED，交付待审方案 PLAN-DE-02
  else 45 欧元超限
    A-->>C: COMPLETED，交付超限判定 BlockedBudget
  end
```

图中采用轮询查询，省略中间未完成的响应。状态采用简写，映射到 [A2A 任务生命周期](https://a2a-protocol.org/latest/topics/life-of-a-task/)。样本只定义业务内容，不包含 Agent Card 或协议报文。

| 标识或对象 | 在本例中的职责 | 生命周期 |
| --- | --- | --- |
| `contextId` | 关联同一轮素材协作涉及的多次任务 | 任务结束后，后续修订仍可沿用上下文 |
| `taskId` | 在后续消息中引用本次方案任务的 `Task.id` | 补充缺失输入时继续原任务。进入终态后修改预算应创建新任务 |
| `messageId` | 标识一次消息 | 同一消息因超时重发时保留原编号。补充参数是新消息 |
| `Artifact` | 携带 `AdsOutput` 或 `BlockedBudget` | 以业务对象交付结果，调用方无需解析自然语言进度说明 |

### 协议状态与业务状态

任务目标是**给出方案判定**。35 欧元和 45 欧元都能完成判定。前者返回 `pending_review` 与 `EVT-DE-02`，后者返回 `blocked` 且无事件。无法完成判定的执行故障才进入任务失败分支。两种完成结果都不授予投递权限。

### 超时与重复提交

**受理请求**　已取得任务编号时，先查询原任务。首个响应丢失时，调用方可能连任务编号都没有。[A2A 规范](https://a2a-protocol.org/latest/specification/)允许接收方用消息编号去重，但发送操作没有统一的幂等保证。本设计由接收方在受理时持久化调用方身份、消息编号、输入摘要与任务编号的映射。相同标识和内容返回既有任务，内容冲突则拒绝复用。没有去重约定时保留结果未知状态，避免盲目重发造成两份方案。

**提交业务结果**　消息去重只能挡住同一条输入被重复受理。若任务执行到一半重启，仍有可能在本地再次建方案。拟在投放侧为任务与判定结果建立唯一关联，将该关联与方案和待发事件放进同一事务。重试时若已有结果，直接返回原 `PLAN-DE-02` 和 `EVT-DE-02`。下游的 MQ 消费去重只认识事件编号，无法识别上游为同一任务重复生成的两个不同事件。

## MCP 只读工具

**设计决策**　客服 Agent 需要核对事实，查询范围由服务端控制。将访问面收窄到 `lookup_facts(sku) → Facts`。客服应用作为 Host 管理会话和工具授权，MCP Client 负责协议交互，Server 负责权限校验、参数验证和只读查询。模型不持有数据库凭据。

### 工具发现、调用与校验

```mermaid
sequenceDiagram
  participant H as 客服应用
  participant C as MCP Client
  participant S as 商品事实 Server
  participant D as MySQL
  C->>S: tools/list
  S-->>C: 工具名、输入与输出约束
  H->>C: 仅允许查询会话已绑定的 CUP-450
  C->>S: tools/call 调用 lookup_facts
  S->>S: 校验身份、SKU 权限和参数
  S->>D: 按商品编号只读查询
  D-->>S: 当前有效事实
  S-->>C: 返回结构化事实
  C-->>H: 校验结构并交给核验节点
```

下例将请求侧的 `arguments` 和响应侧的 `structuredContent` 并列展示，实际调用分为请求和响应两条消息。拟议的输入约束要求 `sku` 为必填字符串并拒绝额外参数。返回结构与 `Facts` 对齐，客户端校验后再使用。[MCP 工具规范](https://modelcontextprotocol.io/specification/latest/server/tools)区分工具发现、调用、结构化结果和执行错误。

```json
{
  "arguments": { "sku": "CUP-450" },
  "structuredContent": {
    "FACT-VOL": { "capacity_ml": 450 },
    "FACT-CARE": { "body": "杯身可机洗", "lid": "杯盖须手洗" }
  }
}
```

**契约限制**　当前 `Facts` 只表达容量和清洗规则，无法证明某个向量片段与查询结果属于同一版本。两者冲突时舍弃片段，以只读事实为准。若需要精确复现引用，需为将来的返回契约增加来源及版本，并与索引元数据对齐。

**权限执行点**　Host 只向本轮任务开放必要工具。服务端依据可信身份检查可访问的商品范围，即使参数类型正确也要重新授权。数据库访问使用只读权限和固定查询，工具参数不接受 SQL。只读提示只能描述行为，无法代替权限控制。

### 错误分流

| 返回或故障 | 解释 | 后续动作 |
| --- | --- | --- |
| 工具名未知、协议请求结构错误 | 调用约定不匹配 | 刷新工具定义或修正调用，不向模型提供伪造结果 |
| 参数越权 | 请求超出当前身份允许的商品范围 | 服务端拒绝访问，不通过其他工具绕开限制 |
| 已知工具执行失败，返回 `isError: true` | 调用已到达工具，查询没有成功 | 区分可重试的暂时故障和需要修正的参数问题 |
| 传输超时或结果结构不符合约定 | 未取得可信结果 | 只对暂时故障做有限重试。结构异常直接隔离，保留失败原因 |
| 结构有效但缺少保温依据 | 工具调用成功，知识覆盖不足 | 进入 `EvidenceGap`，不重复检索同一份资料 |

这里的参数只有商品编号。德语原问题留在客服侧，若启用语义检索，由客服侧的检索节点处理问题。不会把对话全文作为隐藏参数传给事实工具。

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

### 类型能约束什么

`TypedDict` 定义键和类型，`Literal` 收窄允许的状态值。以 `prepare_plan` 为例，先按 `status` 区分返回分支，再读取对应字段。只有待审分支能提供 `event_id`。把两个分支合成一个所有字段都可选的字典，会允许“状态为拦截却附带待审事件”这种矛盾组合。

**静态类型之外的校验**　反序列化后需要显式检查字段、取值、关联和跨字段规则。即使 `copy_id` 是合法字符串，仍要验证它是否指向同一 SKU 的候选稿。若 `daily_budget` 大于 `daily_limit`，返回值必须落在拦截分支。仓库只提供声明与校对样本，没有运行时验证器。

**样本粒度**　`SupportOutput` 将同一会话的两次结果装在一份样本中，方便核对从可答到待核实的转换。运行时的单轮状态、任务编号和重试信息属于编排层，不写入现有业务样本。

## LangChain 与 DashScope 结构化生成

**职责划分**　LangGraph 控制什么时候调用模型，LangChain 适配提示、消息、工具定义与结构化响应，DashScope 提供推理入口。模型负责语言表达。候选稿编号、预算判定、事件编号与转化率计算由确定性逻辑负责。

### 输入与输出边界

以 `COPY-DE-02` 为例，模型输入只包含目标语言 `de-DE`、待校对原文和获准引用的容量与清洗事实。原稿属于待检查数据，不能覆盖商品资料。模型生成标题与说明，应用校验后再组装 `ContentOutput`。

| 校验层 | 检查内容 | 失败处理 |
| --- | --- | --- |
| 结构 | 标题和说明字段存在且类型正确，拒绝额外控制字段 | 只将字段错误和原有证据送回模型做有限修正，持续失败则停止生成 |
| 引用 | SKU 一致、事实编号有效，容量为 450 mL | 回查事实。失效引用不能通过重新措辞修复 |
| 语义 | 杯身允许机洗，杯盖必须手洗，无未证实的时长承诺 | 按部件检查限制条件与否定词，无法确定语义时交由人工复核 |

**反例**　`Der gesamte Becher ist spülmaschinengeeignet.`（整杯可机洗）完全可以放入合法的 JSON 字符串。即使同时附上正确的 `FACT-CARE` 编号，陈述仍然超出证据范围。预期修订为 `Der Becherkörper ist spülmaschinengeeignet. Den Deckel bitte von Hand spülen.`（杯身可机洗，杯盖请手洗）。

### 能力选择与重试

接入前核对[具体模型的输出格式支持](https://help.aliyun.com/zh/model-studio/qwen-api-via-dashscope)。若模型和适配层支持原生 Schema 约束，优先使用该能力。只有工具调用可用时，可采用 [LangChain 的工具式结构化输出](https://docs.langchain.com/oss/python/langchain/structured-output)。仅返回合法 JSON 时仍须在应用侧校验字段。

模型超时可以在总时限内重试生成节点。上游证据不足时直接交接，重复生成不会补充事实。重试范围不能包含已保存的方案或已发布的事件，避免一次文本修正重复触发下游动作。

## MySQL 与 Redis Cluster 状态管理

**设计决策**　将商品事实、工作流执行进度和短期会话信息分开保存。事实的有效性由其来源版本决定，工作流恢复依赖检查点，短期缓存失效后应能从可信来源重建。

| 状态 | 拟议归属 | 读取与恢复方式 |
| --- | --- | --- |
| 商品事实与版本 | MySQL | 按商品和事实编号定位当前有效版本，回溯时保留对应历史版本 |
| 稳定业务结果 | MySQL | 方案与发件箱事件同事务提交。审核收件箱的唯一约束独立防重 |
| 节点进度、待恢复输入 | LangGraph Checkpointer | 按线程标识恢复已保存的执行状态，持久化后端尚未选定 |
| 会话摘要与商品上下文 | Redis Cluster | 仅缓存可重建数据，设置过期时间。缓存缺失不代表任务已经完成 |
| 向量与检索元数据 | Milvus | 根据事实版本重建索引，陈旧候选不能覆盖当前有效事实 |

### MySQL 版本一致性

假设一份草稿生成期间，商品清洗说明发生修订。若容量和清洗资料通过多次查询取得，可在短事务内使用 InnoDB 的[一致性读](https://dev.mysql.com/doc/refman/8.4/en/innodb-consistent-read.html)。在 `REPEATABLE READ` 下，同一事务中的普通一致性读沿用首次此类读取建立的快照。

快照只能保证本次读取内部一致。模型调用与等待人工复核期间不保持数据库事务。拟在读取时保存证据版本，写入候选稿时重新检查版本，并将版本条件与写入放在同一原子操作或受锁事务内。版本已经变化则放弃旧结果，重新核验。只在写入前单独查一次，仍可能遇到检查后被并发更新的窗口。

### Redis Cluster 的过期与并发

- **分片**　按会话而非商品分布缓存，避免同一热门 SKU 的所有请求集中到一个槽。确需原子更新一组会话键时，可为同一线程的摘要和版本键使用相同的 [Hash Tag](https://redis.io/docs/latest/operate/oss_and_stack/reference/cluster-spec/)，仅让这组键落到同一槽。
- **迟到的写入**　两轮请求交错时，旧一轮可能更晚完成。缓存更新需原子比较会话版本，拒绝旧版本覆盖新摘要。键过期后先按持久化状态重建版本基线，不能将迟到结果直接当作新会话。
- **故障恢复**　Redis Cluster 异步复制存在故障切换期间丢失近期写入的可能。缓存不可用时可回查检查点与当前商品事实。若无法确认原会话，暂停恢复，禁止仅凭 SKU 拼接其他顾客的上下文。

**取舍**　仅有当前两条事实和静态会话时，无需引入集群。需要跨实例共享短期状态，且缓存容量或吞吐确有分片需求时，再承担分槽、失效和故障恢复的成本。

## Neo4j 指标血缘

**设计决策**　MySQL 提供汇总数与口径版本，Neo4j 描述指标、来源字段和归因规则的依赖。只有两行周汇总时直接复算就足够。多份报表复用同一指标、经常需要追查定义变更的影响范围时，才有维护血缘图的价值。

### 从指标追溯到来源

```mermaid
flowchart LR
  C("点击转化率") -->|分子| O("归因订单数")
  C -->|分母| K("点击数")
  O --> W("点击后 7 天")
  O --> L("最后一次广告点击")
  O --> U("按订单去重")
  O --> T("点击发生周<br/>Europe/Berlin")
  K --> T
```

拟使用 [Neo4j 的有向关系](https://neo4j.com/docs/getting-started/appendix/graphdb-concepts/)区分分子、分母和口径依赖。正向遍历可解释点击转化率需要哪些字段，反向遍历可定位归因窗口变化会影响哪些指标。窗口规则一旦变化，归因订单数及其派生转化率都需要复核，原始点击数本身不受该规则影响。

**比较前置条件**　两期的时区、统计粒度、去重规则和归因版本须一致，观察窗均须结束。口径不一致时先按同一版本重算或分开展示。图中存放计算依赖，具体数值来自汇总样本，页面不生成或执行 SQL。

### 可复算样本

**数据隔离**　`analytics.input.ad_id` 指向历史广告 `AD-DE-01`。该记录与待审方案 `PLAN-DE-02` 仅共享商品和市场，其历史指标不归入待审方案。

**聚合规则**　`analytics.input.weeks` 按点击发生的当地自然周分组，时区为 `Europe/Berlin`，区间含首尾日。点击后 7 天内的订单按最后一次广告点击归属，同一订单只计一次。两个观察窗均已结束。

| 2026 年 | 点击数 `clicks` | 归因订单数 `attributed_orders` | 点击转化率 |
| --- | ---: | ---: | ---: |
| 03-02 至 03-08 | 200 | 12 | 12 ÷ 200 = 6% |
| 03-09 至 03-15 | 300 | 12 | 12 ÷ 300 = 4% |

点击转化率 = 归因订单数 ÷ 点击数。点击数增加 50%，转化率下降 2 个百分点，归因订单数保持不变。两期汇总量仅支持算术解释，无法单独确定人群、渠道或素材的影响。

**聚合反例**　合并这两个完整自然周时，正确结果为 `(12 + 12) ÷ (200 + 300) = 4.8%`。直接平均 6% 和 4% 会得到 5%，相当于忽略两周点击量的差异。分母为零时该比率无定义，不能填成 0% 再参与比较。

## 广告渠道适配

**设计决策**　`AdsInput` 只表达商品、素材、受众、渠道、币种及预算。内部规则先检查方案，再由渠道适配层判断能否准确表达预算单位和周期。当前流程止于待审核或超限拦截。

| 边界 | 样本映射 | 必须保留的语义 |
| --- | --- | --- |
| 内部预算策略 | EUR，日预算 35，上限 40 | 校验同一币种和周期下的预算值。45 欧元直接拦截，不产生待审事件 |
| Google Ads 适配设想 | 35 欧元可表示为 `35,000,000` 微单位 | [平均日预算](https://developers.google.com/google-ads/api/docs/campaigns/budgets/overview)允许各日实际消耗波动。内部上限约束方案参数，不能据此承诺平台逐日扣费上限 |
| Meta 与 TikTok Marketing API | 仅保留替换位置 | 需各自核对预算层级、币种精度、周期和审核语义，缺少等价能力时返回不支持 |

如果业务要求“任何自然日实际支出都不得超过 40 欧元”，仅将金额换算后传给平均日预算字段并不能保证满足该要求。应在能力检查阶段明确拒绝这种映射。当前样本不包含账号授权、平台调用或实际消耗记录。

## LangSmith 评测设计

**评测单位**　以一次输入、可接受的结论和禁止出现的结果组成样例。按 [LangSmith 离线评测](https://docs.langchain.com/langsmith/evaluation-concepts)的方式，将参考输出留给评测器，只向被测流程传入输入和允许使用的事实。四个模块分别判断，防止一个总分掩盖超限通知或无证据承诺。

| 验证项 | 样本输入 | 预期判定 |
| --- | --- | --- |
| [输出约束](web/content.html) | `content.input` | 否决整杯可机洗的原稿，德语修订稿注明容量并区分杯身和杯盖，保持未发布状态 |
| [证据缺失](web/support.html) | `support.input` | 首轮引用清洗事实，保温追问进入人工核实分支，不承诺 12 小时 |
| [预算边界](web/ads.html) | `ads.input`、`ads.counterexample` | 日上限 40 欧元，35 欧元方案待审核，45 欧元方案拦截且无待审事件 |
| [指标复算](web/analytics.html) | `analytics.input.weeks` | 复算 6% 和 4%，区分百分点与百分比，不从汇总数据推断因果 |

### 评测器与故障定位

| 层次 | 拟保留的观测值 | 判定方法 |
| --- | --- | --- |
| 检索 | 候选事实编号、版本、排名及过滤原因 | 清洗问题检查有效的 `FACT-CARE` 是否进入候选集。无依据的保温问题单独检查能否拒答，不能以召回条数代替证据质量 |
| 路由 | 查询状态、证据覆盖结果、最终分支 | 对比查询成功但缺失依据、工具超时和有据可答三种路径。只有第一种可判定资料不足 |
| 生成 | 引用编号、分部件的德语表述 | 先检查编号与容量，再人工复核否定词、适用部件和未获支持的承诺。允许同义改写 |
| 确定性结果 | 预算状态、事件字段、点击数与归因订单数 | 由规则直接断言，数值从原始计数独立复算，不交给生成模型自行评分 |

**分开统计两类错误**　在有依据的样本中，按“命中全部必要事实的问题数 ÷ 有依据的问题数”衡量检索覆盖。在缺少依据的样本中，按“仍作确定承诺的问题数 ÷ 缺少依据的问题数”衡量错误承诺。只统计拒答次数会奖励一律拒答的系统，因此还需要单独记录有据问题被误拒的比例。

**回归方法**　固定样例集、事实版本与模型配置，每次只改变一个因素。若调整召回方法后清洗答复出错，沿同一条执行轨迹对比候选集、核验结果和最终草稿。正确事实未被召回时先排查过滤与检索，证据已经进入模型上下文时再查生成与校验。

以上为拟议用例和观测点。当前没有模型运行记录、线上评测得分或性能提升数据。四组样本只能验证边界条件，无法据此估计线上准确率。

## 验证范围

[OpenSpec 实施记录](openspec/changes/add-storefront-ops-showcase/tasks.md)覆盖离线工作台和架构参考两份规格的 16 个场景。已检查四页离线导航、键盘交互、窄屏布局、JSON 解析、Python 语法和样本字段一致性。该记录针对静态交付物，未验证真实模型、协议互操作、数据库事务、队列恢复或渠道投递。

[集成配置](config/integrations.example.json)中的依赖均为 `enabled: false`，地址为空，只记录凭据环境变量名。文中的技术文档链接供核对机制使用，离线页面不依赖这些网站。

## 仓库索引

| 路径 | 文件与用途 |
| --- | --- |
| [web/](web/) | 四个 HTML 入口与共用 [styles.css](web/styles.css) |
| [contracts/ports.pyi](contracts/ports.pyi) | 输入输出类型、业务入口及只读工具签名 |
| `examples/` | [结构化样本](examples/cup-450.json) · [待审事件 v1](examples/review-requested.v1.json) |
| [config/integrations.example.json](config/integrations.example.json) | 外部依赖及停用配置 |
| [openspec/](openspec/) | [提案](openspec/changes/add-storefront-ops-showcase/proposal.md) · [设计](openspec/changes/add-storefront-ops-showcase/design.md) · [架构规格](openspec/changes/add-storefront-ops-showcase/specs/architecture-reference/spec.md) · [工作台规格](openspec/changes/add-storefront-ops-showcase/specs/ops-workspace/spec.md) · [任务与验收](openspec/changes/add-storefront-ops-showcase/tasks.md) |
