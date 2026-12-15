# Spec Delta

## ADDED Requirements

### Requirement: 从本地样本执行工作流

工作流 SHALL 在不连接数据库或外部服务的默认模式下执行四类业务判断。

#### Scenario: 使用合成样本

- **WHEN** 输入商品、事实和四组业务输入，不提供预期输出
- **THEN** 产生与样本一致的候选稿、客服结果、待审方案、历史指标及事件，保温追问待核实

#### Scenario: 超预算对照

- **WHEN** 日预算调整为 45 欧元
- **THEN** 输出拦截结果，不生成审核事件，也不连接队列

### Requirement: 显式启用集成

外部请求 MUST 仅在显式选择对应功能后发起。

#### Scenario: 选择模型

- **WHEN** 为文案指定模型
- **THEN** 通过 OpenAI Responses API 请求结构化内容，缺少有效输出时停止，不发布事件

#### Scenario: 选择消息队列

- **WHEN** 预算合规且显式选择 RabbitMQ
- **THEN** 发布独立事件，消费端按事件编号在同一进程内去重，处理完成后确认
