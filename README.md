<div align="center">

# Cupdesk

**德国站商品运营工作台**

从维护商品资料到处理德国站真实业务。团队可以发布德语商品页、回复顾客、导入付款订单、拆包发货、核对售后回执，并追溯推广净收入。

[正式部署与恢复](deploy/README.md) · [生产入口](cupdesk/service.py) · [浏览器验收](tests/browser_smoke.py)

**公开演示**　设置 `CUPDESK_DEMO=1` 后，访问首页直接进入经营总览。每个浏览器获得一份独立的临时数据，包含 60 笔模拟订单、待审批方案、顾客咨询和售后单。点击右上角“项目演示”可恢复初始示例。演示环境不读取团队数据库，不提供成员管理，不连接真实模型、广告账户或消息服务。

[快速启动](#快速启动) · [统一对话](#统一对话) · [LangGraph Router](#langgraph-router) · [系统架构](#系统架构) · [接口与数据](#接口与数据) · [测试](#测试)

[LangGraph](#langgraph-状态编排) · [检索与核验](#rag-与-milvus-证据检索) · [A2A](#a2a-任务交接) · [MCP](#mcp-只读工具) · [RabbitMQ](#mq-异步审核通知) · [OpenAI](#openai-结构化生成)

</div>

一款随行杯的杯身可以机洗，杯盖却必须手洗。德语详情页若写成“整杯可机洗”，同一句错误承诺还可能出现在客服回复和搜索广告里。

Cupdesk 将商品事实、文案版本、客服交接与审核记录关联到同一个 SKU。广告方案引用提交时选定的原文，后续改稿不会覆盖已有审核记录。历史广告单独核算，运营人员可以从转化率追溯到每周点击和归因订单。

| 工作区 | 日常操作 | 交付结果 |
| --- | --- | --- |
| 运营助手 | 用自然语言描述一项或多项任务，跨轮补充预算与素材 | 一份汇总、分项结果和原始记录链接 |
| 内容创作 | 对照部件清洗要求校对德语原稿，选择标准或精简表达 | 带编号的候选稿，可复制或用于新方案 |
| 客户服务 | 输入德语或中文咨询，核查容量及清洗依据 | 德语答复草稿，或保留问题并登记人工答复 |
| 广告投放 | 选择素材版本、填写欧元日预算、审核或驳回 | 通过后导出包含原稿、方案及审核意见的 JSON |
| 数据分析 | 录入两个完整自然周的点击和归因订单 | 前后期转化率、百分点差及可复算的分子与分母 |

## 从商品到净收入

[操作指南与演练](docs/operations.md) · [前端来源与许可](frontend/NOTICE.md) · [浏览器端到端验收](tests/business_browser.py)

```mermaid
flowchart LR
  P["商品版本 · 成本 · 商品证据"] --> C["德语素材"]
  C --> X["预算校验与人工审批"]
  X --> L["公开商品页"]
  L --> T["顾客提问 · 回执查答复"]
  T --> O["已付款订单"]
  O --> F["拆包发货与签收"]
  F --> A["退换货审批"]
  A --> R["外部回执"]
  O --> M["来源、转化率与估算贡献"]
  L --> D["渠道实绩"]
  D --> M
  R --> M
```

新版生产控制台采用 Kimo 收录的 [shadcn-admin](https://github.com/satnaing/shadcn-admin/tree/e16c87f213a5ba5e45964e9b67c792105ec74d26) 组件和主题，使用 React、Vite 与 Tailwind CSS。登录后从经营总览进入当前 SKU 的工作队列。工作台不生成虚构的付款或投放业绩。已有记录会继续保留在原工作区。

## 单机团队服务

正式服务支持运营、审核员、管理员三种角色。每个 SKU 使用独立 SQLite 工作区，同一团队成员共享商品记录及对话。管理员可在右上角创建账号、停用账号、注册商品和查看操作记录。用户可修改密码、主动注销。工作区当前支持德国站随行杯，注册商品时须核实“杯身可机洗，杯盖须手洗”这两个前提。初始商品 CUP-450 附带标注过的示例周报，新增商品需要自行录入周数据。

```mermaid
flowchart LR
  U[团队成员] --> T[HTTPS · Nginx]
  T --> S[FastAPI · 会话与角色权限]
  S --> C[(账号 / 商品 / 审计)]
  S --> G[每个 SKU 的 LangGraph 工作区]
  G --> W[(SQLite WAL)]
  G -.可选.-> M[OpenAI]
  G -.持久消息.-> Q[RabbitMQ]
  C --> B[每日校验备份]
  W --> B
```

生产入口为 `cupdesk.service:from_env`，需要明确的域名、数据目录和初始管理员。部署方式及外部集成的启用条件见[运行手册](deploy/README.md)。服务没有预设口令，默认不调用收费模型、不向顾客发送消息、不代为购买广告。

## 快速启动

以下启动器打开本机单人版。要使用订单、顾客回执、发布与归因，请按[团队版运行手册](deploy/README.md)构建前端并启用生产入口。

**Windows**　[下载仓库](https://github.com/AaaLoong/cupdesk/archive/refs/heads/main.zip)并解压，在根目录双击 [start.cmd](start.cmd)。首次启动需要安装 Python 3.12 或 uv，并联网安装依赖。启动后自动打开本地工作台。保留服务窗口，使用 Ctrl+C 停止服务。

**命令行**　在仓库根目录的 Python 3.12 虚拟环境运行以下命令。

```shell
python -m pip install -r requirements.txt
python -m cupdesk serve --open
```

默认访问 [本地工作台](http://127.0.0.1:8790/)，可用 `--port` 修改端口。工作区文件位于 `.cupdesk/workspace.json`，自动排除在 Git 之外。无需数据库、模型密钥或消息服务即可使用基本流程。

## 统一对话

启动后首页直接进入 **运营助手**。输入任务后按 Enter 发送，Shift + Enter 换行。常用任务会先填入输入框，可以在发送前编辑。

> 写一版精简的德语清洗文案，回复顾客能否保温 12 小时，用新稿提交 35 欧元的投放方案，再比较两周转化率。

助手按任务依赖调用四个模块，返回一份汇总。以下结果基于随附商品资料和默认周报。

| 模块 | 本轮处理结果 | 后续操作 |
| --- | --- | --- |
| 内容 | 保存区分杯身机洗、杯盖手洗的德语候选稿 | 打开对应版本，复制原文 |
| 客服 | 商品资料没有保温时长依据，问题进入待核实列表 | 核实后登记人工答复 |
| 投放 | 引用本轮新稿，35 欧元在限额内，生成待审方案 | 打开对应方案，由运营人员决定通过或驳回 |
| 数分 | 点击由 200 增至 300，订单均为 12 笔，转化率从 6% 降至 4% | 打开周报核对分子与分母 |

**连续对话**　先发送「写一版德语文案，用它提交广告方案」，助手会保存稿件并询问预算。接着回复「35 欧元」即可沿用这份稿件。再发「改成 45 欧元」，系统保留原方案，另存一条超限判定。新对话不会自动继承其他会话的素材，可通过明确的 COPY 编号或「使用最新稿」指定版本。

**记录与权限**　会话保存在本机工作区，刷新后可继续，历史结果反映当时的处理状态。点击「查看记录」可核对当前状态。审批、驳回、导出和登记人工答复仍需在对应业务页操作。对话不会向顾客发送消息，也不会触发广告投递。

## LangGraph Router

[统一调度图](cupdesk/router.py)位于对话接口与业务模块之间。[意图识别](cupdesk/intents.py)产出本轮任务集合和显式参数。四个独立页面与对话调用同一套业务逻辑，使用同一份本地记录。

```mermaid
flowchart TD
  U("用户消息与会话上下文") --> R{"Router<br/>识别意图与参数"}
  R -->|改稿| W("内容 Agent")
  R -->|咨询| S("客服 Agent · MCP")
  R -->|已有素材| A("投放 Agent · A2A")
  R -->|周报| N("数分 Agent")
  W -->|同轮还需投放| A
  W -->|无需投放| E("汇总结果")
  S --> E
  A --> E
  N --> E
  R -->|没有匹配任务| E
  E --> C("保存对话与记录引用")
  classDef agent fill:#eeedff,stroke:#8178df,color:#292160
  classDef control fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  class W,S,A,N agent
  class R,E control
```

1. **选择任务**　[条件路由](https://docs.langchain.com/oss/python/langgraph/workflows-agents)只激活命中的分支。未匹配到任务时返回使用提示。默认本地识别，启用模型后只接收限定的意图标签，金额、素材编号和可执行操作仍由本地代码核对。
2. **传递依赖**　文案、客服和数分可以并行。若同轮还要提交投放方案，Router 不直接启动投放，改由内容节点完成后传递新稿编号。改稿失败则跳过投放，避免引用旧稿。
3. **等待汇合**　各节点返回独立结果，由列表 reducer 合并。不同分支的执行步数可能不同，汇总节点使用 [`defer=True`](https://reference.langchain.com/python/langgraph/graph/state/StateGraph/add_node) 等待其余工作完成，按内容、客服、投放、数分的顺序生成一份答复。某个工具暂不可用时，其他分支的有效结果仍会保留。
4. **处理重试**　同一请求标识的已完成消息可直接重放结果。标识相同而消息不同会返回冲突。投放请求复用原标识，避免重复生成业务方案。各模块分别落盘，跨模块操作不构成一个数据库事务。

## 工作流程

```mermaid
flowchart LR
  S("商品资料<br/>CUP-450") --> W("德语文案校对")
  S --> Q("客服查证")
  Q -->|有依据| R("答复草稿")
  Q -->|待核实| H("人工交接")
  W --> C("候选稿版本")
  C --> B{"日预算校验"}
  B -->|超限| X("保留拦截记录")
  B -->|限额内| P("人工审核")
  P -->|通过| E("导出方案")
  P -->|驳回| N("记录原因")
  classDef ok fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  classDef wait fill:#fff3d7,stroke:#c18a25,color:#704111
  class R,C,E ok
  class H,P wait
```

1. **核对商品表述**　工作区预置德国市场 `CUP-450` 随行杯的容量与清洗资料。在内容创作中校对原稿，点击「用于广告方案」可直接带入该版本。
2. **提交日预算**　当前策略上限为 40 欧元。35 欧元和 40 欧元进入待审核，45 欧元保留超限记录，不生成待审事件。
3. **确认交付内容**　核对方案引用的德语文案，记录审核意见。驳回必须填写原因。只有已通过的方案允许导出，审核结果不会触发广告平台投递或扣费。
4. **处理咨询与复盘**　客服与数分可以独立使用。保温时长缺少资料时保留原问题，已核实的人工答复只在本地登记。周报首次显示标注过的示例数据，录入并保存后按自己的数据复算。

### 运行选项

| 方式 | 配置 | 数据流向 |
| --- | --- | --- |
| `python -m cupdesk serve` | 默认本地模式 | 文案、答复、审核和周报保存在本机 |
| `python -m cupdesk serve --router-model MODEL_ID` | 设置 `OPENAI_API_KEY`，选择支持结构化输出的模型 | 当前整条消息发送给 OpenAI 分类，不附带历史对话。分类失败时回退到本地规则 |
| `python -m cupdesk serve --embedding-model MODEL_ID` | 设置 `OPENAI_API_KEY`，将 `MODEL_ID` 换成向量模型名 | 仅在客服需要语义补查时调用 OpenAI Embeddings，首次请求包含两条商品资料和当前问题 |
| `python -m cupdesk serve --model MODEL_ID` | 在环境变量 `OPENAI_API_KEY` 中提供凭据，将 `MODEL_ID` 替换为支持结构化输出的模型 | 仅发送待校对原稿与清洗条件，可能产生模型调用费用 |
| `python -m cupdesk serve --rabbitmq` | 在环境变量 `CUPDESK_AMQP_URL` 中提供连接地址 | 仅发送预算内方案的待审事件，送达后允许人工审核 |
| `python -m cupdesk` | 单次批处理，可加 `--budget 45` | 读取合成输入并在终端打印结果，不修改网页工作区 |

## 系统架构

```mermaid
flowchart TB
  UI("运营助手") --> ROUTER("FastAPI · LangGraph Router")
  ROUTER --> API("共享业务服务")
  PAGES("独立业务页") --> API
  API --> COPY("文案校对")
  API --> G("LangGraph · 客服")
  G --> MCP("MCP · 只读商品工具")
  G -. 语义补查 .-> V("OpenAI Embeddings")
  API --> A("A2A · 方案任务")
  API --> MET("周度指标")
  COPY -. 可选 .-> O("OpenAI Responses")
  A -. 可选 .-> MQ("RabbitMQ")
  COPY --> W("本地工作区")
  G --> W
  A --> W
  MET --> W
  classDef worker fill:#eeedff,stroke:#8178df,color:#292160
  classDef service fill:#e0f5f1,stroke:#65aa9e,color:#164e44
  class COPY,G,A,MET worker
  class W,MCP service
```

实线表示默认调用，虚线表示按需启用的外部服务。上图的 `python -m cupdesk serve` 是免登录的本机单人模式，仅供本地使用。公网部署使用具备身份校验的团队服务入口。

## 接口与数据

| 接口 | 作用 | 状态约束 |
| --- | --- | --- |
| `GET /api/state` | 读取商品、候选稿、咨询、方案和周报 | 刷新或重启后重新加载已保存记录 |
| `POST /api/chat` | 提交 `message`，继续会话时携带 `conversation_id` | 支持 UUID 格式的 `Idempotency-Key`，返回会话编号及本轮任务、汇总和记录引用 |
| `GET /api/chat` | 获取会话目录及模型启用状态 | 按最后活动时间排序 |
| `GET /api/chat/{conversation_id}` | 恢复历史消息和分项结果 | 读取历史不会再次执行任务 |
| `POST /api/copies` | 提交 `original_de` 与 `tone` | 每次校对生成独立素材版本 |
| `POST /api/questions` | 提交 `question` | 返回草稿或 `needs_human_review` |
| `POST /api/questions/{id}/resolve` | 登记人工答复 | 只允许处理待核实的问题 |
| `POST /api/plans` | 提交 `copy_id` 与 `daily_budget` | 可用 UUID 格式的 `Idempotency-Key` 在重试时复用方案 |
| `POST /api/plans/{id}/retry` | 重发未送达的通知 | 沿用原有事件编号 |
| `POST /api/plans/{id}/review` | 记录 `approved` 或 `rejected` | 只有已送达的待审记录可处理，禁止覆盖最终决定 |
| `GET /api/plans/{id}/export` | 下载审核后的方案与对应文案 | 仅限审核通过的方案 |
| `POST /api/report` | 保存两个自然周的计数 | 必须从周一开始，且七天观察窗已结束 |

浏览器提交 JSON，参数由 Pydantic 校验。服务端从受控商品资料读取上限和事实，调用方不能通过附加字段修改上限。业务写入在进程内加锁，先写同目录临时文件，刷盘后原子替换。任一步失败均不提交新的内存状态。工作区包含原文和问答明文，备份时应按业务资料管理。

## LangGraph 状态编排

[客服流程](cupdesk/operations.py)将每轮提问交给一张状态图。问题解析与商品查询只共享已确认的商品上下文，两个节点可同时运行。

```mermaid
flowchart TD
  A("顾客问题") --> B("match · 识别部件和属性")
  A --> C("retrieve · MCP 查证")
  B --> D{"check · 证据核验"}
  C --> D
  D -->|覆盖完整| E("answer · 生成德语答复")
  D -->|资料不足| F("handoff · 保存原问题")
  C -. 工具异常 .-> G("查询失败，暂停拟答")
  F --> H("人工核实并登记答复")
```

### 状态归属

| 节点 | 写入字段 | 职责 |
| --- | --- | --- |
| `match` | `matched`、`unsupported` | 识别中德文关键词，标记明确缺少资料的属性 |
| `retrieve` | `facts` | 按商品编号调用只读工具，查询故障不当作业务上的无依据 |
| `check` | `missing`、`retrieval`、`matched` | 汇合两路结果，必要时进行语义补查，并核对候选事实编号 |
| `answer` 或 `handoff` | `status`、`answer_de`、`explanation` | 输出草稿或保留待核实问题，进入各自的处理状态 |

汇合节点使用[多起点边](https://reference.langchain.com/python/langgraph/graph/state/StateGraph/add_edge)，避免仅凭先返回的结果选路。单轮事实集合会重新读取，前一个问题的清洗证据不会自动用于保温追问。

节点按 [LangGraph 状态更新规则](https://docs.langchain.com/oss/python/langgraph/graph-api)返回局部更新。两个并行节点写同一个未定义合并规则的字段可能引发[并发更新错误](https://docs.langchain.com/oss/python/langgraph/errors/INVALID_CONCURRENT_GRAPH_UPDATE)。客服图优先拆分写入字段。若多路检索共享候选集合，才为该字段定义 reducer，按事实编号与版本去重，保留各路排名，在汇合后统一排序。这样即使返回顺序改变，裁决仍可复现。

### 人工处理与恢复

待核实的问题以工单编号保存在本地。恢复工作区后，可以继续登记答复，状态从 `needs_human_review` 变为 `resolved`。重复处理同一条已完成记录会被拒绝。

这一过程使用业务状态恢复，不依赖常驻的图执行实例。对于需要从图内部继续推理的长任务，可将交接摘要交给 Checkpointer，以 `thread_id` 关联会话，在等待节点调用 `interrupt()`。收到补证后通过 `Command(resume=...)` 恢复并重新核实来源。

[中断恢复会从节点开头重新执行](https://docs.langchain.com/oss/python/langgraph/interrupts)，因此等待节点应只读状态。任何对外写入都应独立执行并使用业务幂等键，防止重放时重复发出通知。

## RAG 与 Milvus 证据检索

**工作区检索路径**　客服页和运营助手共用[客服状态图](cupdesk/operations.py)。MCP 按 SKU 提供当前有效资料。直接命中容量或清洗规则时，系统从原始事实拟答。涉及保温时长等未核实属性时直接转人工。这两条路径不调用 Embeddings。

### OpenAI Embeddings 与内存索引

[向量检索模块](cupdesk/vectors.py)用于补充关键词未覆盖的问法，例如“这只杯子能盛下多少饮料？”。[配置样本](config/integrations.example.json)中的模型名与地址留空，凭据只记录环境变量名。仅设置密钥不会启用向量检索，需在启动时指定 `--embedding-model`。该选项与文案模型、路由模型相互独立。

1. **生成向量**　使用官方 SDK 的 [Embeddings 接口](https://developers.openai.com/api/reference/resources/embeddings/methods/create)。首次补查批量提交容量资料、清洗资料和问题，按返回的 `index` 对齐向量。后续只提交问题。服务重启、SKU 或资料内容变化时重新建立索引。
2. **余弦排序**　向量经 L2 归一化后计算点积。只有首位得分至少为 0.50 且领先第二位至少 0.05 时才引用该事实。这是保守的初始筛选规则，分数不代表答复正确率，实际阈值需按选定模型和标注问题校准。
3. **核对与降级**　只允许引用本轮 MCP 返回的事实编号，答复内容来自商品资料。候选接近、得分过低或向量异常时保留人工核实入口。服务故障单独标为“语义检索暂不可用”。

向量只驻留在进程内，不写入工作区文件。原问题和答复仍按会话及客服记录保存。启用补查后，相关文本会发送给 OpenAI，可能产生 API 费用。

### 多语言资料库的扩展方案

两条商品事实可直接在内存中逐项比较，无需额外数据库。资料扩展到多份说明书、部件及生效版本时，可以按[两阶段 RAG](https://docs.langchain.com/oss/python/deepagents/retrieval)组织多路候选检索。下图为 Milvus 扩展方案，当前工作台没有连接 Milvus。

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

内容侧交付候选稿，投放侧负责预算判定。工作台使用 A2A SDK 的任务处理器调用[方案执行器](cupdesk/planning.py)，同一执行器也通过 JSON-RPC 提供服务。这样在进程内调用时无需再绕一次本地 HTTP。

| 协议入口 | 用途 |
| --- | --- |
| `GET /.well-known/agent-card.json` | 通过 [Agent Card](https://a2a-protocol.org/latest/topics/agent-discovery/) 发现 `prepare_plan` 技能、入口地址和数据类型 |
| `POST /a2a` · `SendMessage` | 以 UUID 标识消息，提交一个包含素材编号和日预算的结构化数据部分 |
| `POST /a2a` · `GetTask` | 按任务编号读取状态和 `plan` 交付物 |

```mermaid
sequenceDiagram
  participant C as 运营工作台
  participant A as 方案 Agent
  participant W as 工作区
  C->>A: 提交素材编号、日预算与消息编号
  A->>W: 检查重复请求并读取候选稿
  alt 预算在上限内
    A->>W: 同时保存方案与待审事件
    A-->>C: COMPLETED，返回待审核方案
  else 预算超限
    A->>W: 仅保存拦截原因
    A-->>C: COMPLETED，返回超限判定
  end
```

**完成语义**　任务的目标是给出预算判定。35 欧元产出 `pending_review`，45 欧元产出 `blocked`，两者都完成了判定。人工审核是另一个独立动作。未知素材或格式错误的输入不能生成有效方案。

### 任务、消息和业务编号

- `contextId` 关联一组协作上下文，`Task.id` 定位一次任务。按照 [A2A 任务生命周期](https://a2a-protocol.org/latest/topics/life-of-a-task/)，已结束的任务不再次打开。若要按新预算判定，提交新的请求。
- `messageId` 标识消息。[A2A 规范](https://a2a-protocol.org/latest/specification/)允许按消息编号去重。工作台将 `Idempotency-Key` 映射为该编号，连同输入和方案一起保存。重试可以形成新的协议任务，但业务层会返回已有方案。以同一个键提交不同参数会收到冲突响应。
- `plan_id` 标识业务方案，`event_id` 标识关联通知。二者跨进程重启保留。SDK 的任务查询使用内存存储，重启后应从工作区查询业务结果。
- `Artifact` 携带结构化结果，包含方案编号、审核状态及可选事件。消费方无需从进度文本中推断业务状态。

**故障边界**　仅靠消息队列去重，无法识别上游为同一请求重复生成的两个不同事件。因此工作区在创建方案前先检查请求编号，并把方案及事件作为一次写入提交。

## MCP 只读工具

[商品资料服务](cupdesk/knowledge.py)使用 FastMCP 注册 `lookup_facts`。客服应用通过内存传输建立 MCP 会话，调用 `tools/list` 校验工具声明，再通过 `tools/call` 按 SKU 查询。需要独立接入其他客户端时，可通过 `python -m cupdesk.knowledge` 启动标准输入输出服务。

### 工具发现、调用与校验

```mermaid
sequenceDiagram
  participant H as 客服应用
  participant C as MCP Client
  participant S as 商品事实 Server
  participant D as 商品资料
  C->>S: tools/list
  S-->>C: 工具名、输入与输出约束
  H->>C: 仅允许查询会话已绑定的 CUP-450
  C->>S: tools/call 调用 lookup_facts
  S->>S: 核对 SKU 与可见字段
  S->>D: 按商品编号只读查询
  D-->>S: 当前有效事实
  S-->>C: 返回结构化事实
  C-->>H: 校验结构并交给核验节点
```

下例将请求侧的 `arguments` 和响应侧的 `structuredContent` 并列展示，实际调用分为请求和响应两条消息。调用端要求 `sku` 为必填字符串，只发送该字段。返回结构与 `Facts` 对齐，客户端校验后再使用。[MCP 工具规范](https://modelcontextprotocol.io/specification/latest/server/tools)区分工具发现、调用、结构化结果和执行错误。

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

**访问范围**　工具只读取当前商品的事实集合，不接受数据库查询语句，也没有写入操作。MCP 工具只接收 SKU，不接收顾客原话。若另行启用模型路由或向量补查，对应的分类或检索请求会包含问题文本。

### 错误分流

| 返回或故障 | 解释 | 后续动作 |
| --- | --- | --- |
| 工具名未知、协议请求结构错误 | 调用约定不匹配 | 停止拟答，修正工具定义或调用 |
| SKU 不在当前目录 | 请求超出当前商品范围 | 服务端拒绝访问，不通过其他工具绕开限制 |
| 已知工具执行失败，返回 `isError: true` | 调用已到达工具，查询没有成功 | 报告查询失败，保留原始输入供重试 |
| 传输超时或结果结构不符合约定 | 未取得可信结果 | 停止本轮处理，不保存未经核实的草稿 |
| 结构有效但缺少保温依据 | 工具调用成功，知识覆盖不足 | 进入 `EvidenceGap`，不重复检索同一份资料 |

## MQ 异步审核通知

工作台默认将预算内的方案直接送入本地审核列表。启用 RabbitMQ 时，先将方案和事件保存为 `queued`，再等待发布和消费确认。成功后通知状态为 `ready`，失败后保留原事件并允许人工重试。只有通知就绪且仍待审核的方案允许提交审核结果。

### RabbitMQ 交付语义

[通知适配器](cupdesk/rabbitmq.py)使用独占临时队列，通过默认交换机按队列名路由。发布时开启 `mandatory` 和发布确认。消费端核对事件编号与载荷，成功处理后再发出 ACK。重复通知按 `event_id` 在同一进程内去重，同一编号的内容发生变化时拒绝写入。

[发布确认与消费确认](https://www.rabbitmq.com/docs/confirms)分别回答消息是否进入代理、消费方是否处理完成。人工审批不由任何一种确认代替。

| 情况 | 恢复方式 |
| --- | --- |
| 连接失败或发布结果未知 | 业务记录保留在本地。检查连接后点击「重试通知」，不生成新的方案或事件 |
| 收件箱已处理，写入工作区前程序中断 | 重启后从原记录重发。通知可能重复送达，不能保证跨进程恰好一次 |
| 重复点击审批按钮 | 工作区检查方案状态，最终决定不会被第二次请求覆盖 |
| 预算超限 | 没有审核事件，不连接队列，保留预算差额与原因 |

### 事件契约

下列编号来自仓库中的[固定事件载荷](examples/review-requested.v1.json)。工作区按每次提交分配独立编号。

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

### 独立服务的持久化方案

生产入口同时设置 `CUPDESK_AMQP_URL` 和 `CUPDESK_REVIEW_QUEUE` 后启用持久队列。方案和投递状态写入同一业务库，发布持久消息并等待 broker 确认，后台定期重试到期任务。此处 ready 表示代理已确认发布，消费方按 event_id 去重，不能由此推断外部处理已完成。上文的临时队列用于本地演示。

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

在上述部署中，事务发件箱解决本地提交成功后还没发布就中断的问题。中继重发使用同一事件编号，消费端先提交再 ACK。无法解析的载荷和重试耗尽的消息进入死信队列，修正后保留原编号重放。该部署需要额外存储和独立消费者。

## Python 接口契约

[ports.pyi](contracts/ports.pyi) 使用标准库 `TypedDict` 描述字段结构，使用 `Literal` 限定状态与枚举值。命令行的四个业务入口分别映射到 [cup-450.json](examples/cup-450.json) 中各模块的 `input` 和 `output`，另设只读查询入口。所有函数体均为省略号。

| 入口 | 输入 | 返回类型 | 样本路径与约束 |
| --- | --- | --- | --- |
| `revise_copy` | `ContentInput` | `ContentOutput` | `content` 保留事实编号、原稿判定和候选稿编号 |
| `draft_reply` | `SupportInput` | `SupportOutput` | `support` 在同一会话中分别表示 `DraftReply` 和 `EvidenceGap`，由 `Handoff` 保存待核实信息 |
| `prepare_plan` | `AdsInput` | `AdsOutput` 或 `BlockedBudget` | `ads.output` 包含待审事件编号，`ads.counterexample` 对应超限分支，无事件字段 |
| `explain_metrics` | `AnalyticsInput` | `AnalyticsOutput` | `analytics` 使用两条 `Week` 记录，输出变化量与待核查假设，状态限定为 `descriptive_only` |
| `lookup_facts` | `sku: str` | `Facts` | 按 `product.sku` 查询 `facts`，不提供写入接口 |

### 类型能约束什么

`.pyi` 定义批处理输入输出，运行代码位于 [agents.py](cupdesk/agents.py)。实际函数额外接收本地事实、候选稿或模型参数，调用方式由 [workflow.py](cupdesk/workflow.py) 组织。

`TypedDict` 定义键和类型，`Literal` 收窄允许的状态值。以 `prepare_plan` 为例，先按 `status` 区分返回分支，再读取对应字段。只有待审分支能提供 `event_id`。把两个分支合成一个所有字段都可选的字典，会允许“状态为拦截却附带待审事件”这种矛盾组合。

**静态类型之外的校验**　反序列化后需要显式检查字段、取值、关联和跨字段规则。即使 `copy_id` 是合法字符串，仍要验证它是否指向同一 SKU 的候选稿。若 `daily_budget` 大于 `daily_limit`，返回值必须落在拦截分支。工作流对素材、预算和事实执行显式检查，模型返回由 Pydantic 验证。工作台接口由 Pydantic 校验。

**记录粒度**　`SupportOutput` 将同一会话的两次结果装在一份样本中，方便核对从可答到待核实的转换。运行时的单轮状态、任务编号和重试信息属于编排层，不写入现有业务样本。

## OpenAI 结构化生成

**职责划分**　[内容节点](cupdesk/agents.py)核对待纠正的原稿、容量和清洗事实。[模型适配器](cupdesk/model.py)只接收原稿和清洗规则。标题由容量字段生成，素材编号、预算判定和事件编号均由应用控制。

### 请求与响应

适配器调用 [OpenAI 官方 Python SDK](https://developers.openai.com/api/docs/quickstart) 的 `client.responses.parse`。请求通过 `model` 指定模型，`instructions` 定义校对要求，`input` 携带业务数据，`text_format=CareText` 指定[结构化输出](https://developers.openai.com/api/docs/guides/structured-outputs)，并设置 `store=False`。

`CareText` 将杯身与杯盖分成两个必填字段，每个字段用 `Literal` 限定已核准的德语表达。仅当响应为 `completed` 且存在合法的 `output_parsed` 时才组装文案。请求不包含客服原话、历史报表或事件数据。

| 情况 | 处理 |
| --- | --- |
| 未指定模型 | 使用本地确定性模板，不构造 API 客户端 |
| 模型拒答、响应不完整或字段越界 | 停止生成，不能沿用未经校验的文本，也不产生下游通知 |
| 瞬时网络故障 | SDK 设置 30 秒超时和最多一次重试。重试范围只包含生成请求 |

**约束的代价**　文案服务仅在已核准的措辞中选择。仅要求 JSON 格式正确仍可能返回 `Der gesamte Becher ist spülmaschinengeeignet.`（整杯可机洗）。标准表述为 `Der Becherkörper ist spülmaschinengeeignet. Den Deckel bitte von Hand spülen.`（杯身可机洗，杯盖请手洗）。受限字段可以排除该错误，但无法覆盖任意商品。若开放自由生成，需要额外校验部件、单位、例外条件和未证实的承诺。

## MySQL 与 Redis Cluster 状态管理

**数据边界**　[工作区存储](cupdesk/workspace.py)支持本地 JSON 和生产 SQLite WAL。团队版按 SKU 持久化会话、素材、咨询、方案、A2A 任务和投递进度。生产配置使用单个 Uvicorn worker。以下 MySQL 与 Redis 方案仅供后续横向扩展参考。

**多实例架构**　若需要多实例写入、并发审核和跨节点恢复，应把事实版本、任务进度和缓存分别管理。以下是迁移时的状态归属和一致性要求。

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

## Neo4j 指标血缘

工作台使用本地周汇总直接复算。扩展至指标目录时，可由 MySQL 提供版本化的汇总和口径，由 Neo4j 描述指标、来源字段和归因规则的依赖。多份报表复用同一指标、经常需要追查定义变更的影响范围时，才有维护血缘图的价值。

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

**数据隔离**　`analytics.input.ad_id` 指向历史广告 `AD-DE-01`。该记录与待审方案 `PLAN-DE-02` 仅共享商品和市场，其历史指标不归入待审方案。网页录入的新计数保存在同一份独立报表中。

**聚合规则**　`analytics.input.weeks` 按点击发生的当地自然周分组，时区为 `Europe/Berlin`，区间含首尾日。点击后 7 天内的订单按最后一次广告点击归属，同一订单只计一次。两个观察窗均已结束。

| 2026 年 | 点击数 `clicks` | 归因订单数 `attributed_orders` | 点击转化率 |
| --- | ---: | ---: | ---: |
| 03-02 至 03-08 | 200 | 12 | 12 ÷ 200 = 6% |
| 03-09 至 03-15 | 300 | 12 | 12 ÷ 300 = 4% |

点击转化率 = 归因订单数 ÷ 点击数。点击数增加 50%，转化率下降 2 个百分点，归因订单数保持不变。两期汇总量仅支持算术解释，无法单独确定人群、渠道或素材的影响。

**聚合反例**　合并这两个完整自然周时，正确结果为 `(12 + 12) ÷ (200 + 300) = 4.8%`。直接平均 6% 和 4% 会得到 5%，相当于忽略两周点击量的差异。分母为零时该比率无定义，不能填成 0% 再参与比较。

## 广告渠道适配

**设计决策**　`AdsInput` 只表达商品、素材、受众、渠道、币种及预算。内部规则先检查方案，再由渠道适配层判断能否准确表达预算单位和周期。工作区允许内部审批并导出方案。渠道侧的账号绑定、扣费与实际投递由运营人员另行处理。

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

以上为拟议用例和观测点。工作台不向 LangSmith 发送会话记录。四组样本只能验证边界条件，无法据此估计线上准确率。

## 测试

```shell
python -m unittest discover -s tests -v
```

[对话测试](tests/test_router.py)覆盖单任务和组合调度、跨轮补充、旧稿隔离、重复请求、工具失败及模型降级。[工作台测试](tests/test_workspace.py)覆盖素材版本、客服事实与交接、A2A 消息及任务查询、审批权限、失败重试、报表复算、并发写入和重启恢复。[批处理测试](tests/test_workflow.py)从输入独立复算结果，通过官方 OpenAI SDK 与模拟 HTTP 传输核对请求和错误处理。

[向量测试](tests/test_vectors.py)使用官方 SDK 和模拟 HTTP 传输，覆盖批量请求、索引对齐、缓存失效、候选冲突、服务故障及两处客服入口。单独设置 `CUPDESK_TEST_AMQP_URL` 时，测试会连接指定的 RabbitMQ 并使用独占临时队列，未设置时跳过相关测试。基础测试不需要付费模型。

## 仓库索引

| 路径 | 职责 |
| --- | --- |
| [chat.js](web/chat.js) · [router.py](cupdesk/router.py) · [intents.py](cupdesk/intents.py) | 对话入口、LangGraph 调度图、意图与参数识别 |
| [web/](web/) | 工作台界面和共用样式。离线参考页包括[内容](web/content.html)、[客服](web/support.html)、[投放](web/ads.html)、[数分](web/analytics.html)，可单独打开查看固定输入输出 |
| [server.py](cupdesk/server.py) · [workspace.py](cupdesk/workspace.py) | 本地 HTTP 接口、审核状态与原子存储 |
| [operations.py](cupdesk/operations.py) · [knowledge.py](cupdesk/knowledge.py) · [vectors.py](cupdesk/vectors.py) | 商品文案、客服状态图、MCP 工具和向量检索 |
| [planning.py](cupdesk/planning.py) · [rabbitmq.py](cupdesk/rabbitmq.py) | A2A 任务、预算判断、通知与重试 |
| [workflow.py](cupdesk/workflow.py) · [agents.py](cupdesk/agents.py) | 批处理执行图和商品规则 |
| [model.py](cupdesk/model.py) · [ports.pyi](contracts/ports.pyi) | OpenAI 适配器与静态类型契约 |
| [examples/](examples/) · [config/](config/) | 合成数据及停用的集成配置。运行时配置通过参数和环境变量注入 |
| [工作台规格](openspec/changes/operations-workspace/specs/operations-workspace/spec.md) · [实施记录](openspec/changes/operations-workspace/tasks.md) | 业务约束与验收范围 |
