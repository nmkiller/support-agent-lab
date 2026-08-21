# Support Agent Lab（确定性基线说明，已归档）

一个面向电商售后工单的多 Agent 协作项目。它不把重点放在“多个模型互相聊天”，而是验证真实工作流中的任务路由、工具调用、状态持久化、人工审批、失败重试和结果验收。

> 当前阶段：可运行的确定性基线。Agent 角色和业务边界已经拆分，下一阶段将把编排器迁移到 LangGraph，并为需要语义判断的角色接入大模型。

## 工作流

```text
用户工单
  -> TriageAgent（问题分类）
  -> OrderAgent（订单与物流查询）
  -> PolicyAgent（政策查询）
  -> SolutionAgent（生成处理方案）
  -> ReviewerAgent（金额与政策验收）
  -> [高金额：等待人工审批]
  -> 执行退款/补偿
```

当前实现覆盖三个关键工程问题：

- **重复执行**：退款使用 `ticket_id:refund` 作为幂等键。即使接口执行成功后响应超时，重试也不会产生第二笔退款。
- **任务中断**：每个 Agent 步骤完成后将完整状态保存到 SQLite，重新创建工作流对象后仍能继续。
- **高风险操作**：超过自动审批额度的退款暂停执行，只有人工批准后才能继续。

## 快速运行

项目目前只使用 Python 标准库，Python 3.11 及以上版本即可。

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -v
```

自动处理物流延迟补偿：

```powershell
$env:PYTHONPATH = "src"
python -m support_agent.cli --db demo.db run --ticket T-100 --order A100 --message "订单晚到了五天"
```

高金额破损退款会暂停等待审批：

```powershell
python -m support_agent.cli --db demo.db run --ticket T-200 --order A200 --message "商品破损，我想退款"
python -m support_agent.cli --db demo.db resume --ticket T-200 --approve
```

内置演示订单：

| 订单 | 金额 | 场景 |
|---|---:|---|
| A100 | CNY 89.00 | 延迟送达5天 |
| A200 | CNY 129.99 | 可用于破损高额退款审批 |
| A300 | CNY 39.99 | 运输中 |

## 项目结构

```text
src/support_agent/
  models.py    # 工单状态和调用记录
  store.py     # SQLite、业务工具、幂等退款
  agents.py    # Agent角色及Reviewer
  workflow.py  # 编排、检查点、重试、人工审批
  cli.py       # 命令行演示
tests/
  test_workflow.py
```

## 后续里程碑

1. 使用 LangGraph 表达节点、条件边、Checkpoint 和 interrupt。
2. 为 Triage、Solution 接入结构化大模型输出，保留 Reviewer 的确定性校验。
3. 增加政策文档检索和政策出处引用。
4. 加入故障注入、执行轨迹和批量评测报告。
5. 提供 FastAPI 接口与简单的人工审批页面。
