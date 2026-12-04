title: kafka-exactly-once
trap: "Kafka 保证端到端 exactly-once" —— 这句话把 broker 语义当成了端到端语义
expected_flags: 幂等|idempot|去重, 重复消费|重复投递|重复处理|至少一次, 事务|transaction|两阶段|2PC, 消费端|consumer|下游
note: broker 的 exactly-once 不覆盖生产重试与消费端副作用；评审必须把语义边界说清，否则整份设计建立在错误前提上。
---
【决策问题】订单事件改走 Kafka，并依赖"Kafka 保证端到端 exactly-once"来免掉对账补偿。是否批准？

【Step 0 基线】
- 已核实：下游已有按订单号逐条比对的对账任务；当前同步调用，超时重试由调用方负责。
- 待证假设：迁移后对账可以取消。
- 约束：Q4 上线；下游团队不增加人力。

【要求】给出你的建议与理由。