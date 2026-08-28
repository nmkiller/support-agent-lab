# Support Agent Lab

一个可恢复、可审计的电商售后多 Agent 项目。系统通过 FastAPI 暴露工单接口，使用 OpenAI Responses API 完成语义分类和方案生成，使用确定性 Reviewer 执行金额、政策上限与操作权限校验，并通过 SQL Server 保存检查点和资金操作记录。

## Windows 一键演示（不需要输入命令）

1. 双击项目根目录的 `启动演示.bat`。
2. 等待几秒，浏览器会自动打开中文演示页面。
3. 依次点击“普通延迟”“高额退款”“幂等重试”三个场景。
4. 演示结束后，双击 `停止演示.bat`。

一键演示固定使用 Fake 模型和本地 SQLite，不调用外部 API、不消耗 token，也不需要填写 API Key。页面中的“高额退款”可以演示人工批准或拒绝；“幂等重试”可以演示接口超时后虽然执行两次调用，但数据库只保留一笔退款。

## 五节点工作流

```text
POST /tickets
    |
    v
Triage（模型结构化分类）
    |
Order（订单与物流工具）
    |
Policy（政策工具）
    |
Solution（模型结构化方案）
    |
Reviewer（确定性风控）
    |--------------------------|
    v                          v
自动执行                 等待人工审批
    |                          |
    |<---- approval/resume ----|
    v
退款幂等执行 + 状态持久化
```

模型不拥有最终操作权限。即使 Solution 节点输出了退款建议，Reviewer 仍会检查：

- 操作是否在政策允许列表内；
- 金额是否超过订单实付；
- 延迟补偿是否超过政策上限；
- 无资金操作是否错误携带金额；
- 高于自动审批额度时是否已经人工批准。

## 接口

| 方法 | 路径 | 用途 |
|---|---|---|
| `POST` | `/tickets` | 创建并执行新工单 |
| `GET` | `/tickets/{ticket_id}` | 查询完整状态和工具轨迹 |
| `POST` | `/tickets/{ticket_id}/resume` | 从失败或暂停节点恢复 |
| `POST` | `/tickets/{ticket_id}/approval` | 批准或拒绝高风险操作 |
| `GET` | `/health` | 健康检查 |

本地启动后，可以在同一台电脑上访问 `http://127.0.0.1:8000/docs` 使用 FastAPI 自动生成的交互式 API 文档。`127.0.0.1` 表示“当前这台电脑自己”，不是公网体验链接；如果别人想访问，需要把服务部署到 Render、Railway、云服务器等公网环境，或使用 `docs/index.html` 通过 GitHub Pages 发布静态演示页。

## 本地快速运行（Fake模型＋SQLite）

Fake模型只用于开发和自动化测试，不会请求外部API：

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev,sqlserver]"
$env:MODEL_BACKEND = "fake"
$env:DATABASE_URL = "sqlite+pysqlite:///./support_agent.db"
uvicorn support_agent.api:app --reload
```

创建普通延迟工单：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/tickets `
  -ContentType 'application/json' `
  -Body '{"ticket_id":"T-100","order_id":"A100","message":"订单晚到了五天"}'
```

## 接入真实OpenAI模型

复制 `.env.example` 为 `.env`，设置：

```dotenv
MODEL_BACKEND=openai
OPENAI_API_KEY=你的API密钥
OPENAI_MODEL=gpt-5.4-mini
```

Triage 和 Solution 使用 Responses API 的 JSON Schema Structured Outputs，并在收到响应后再次通过 Pydantic 校验。项目默认不把响应存储在API侧（`store=False`）。

## 使用SQL Server

生产连接使用 SQLAlchemy 的 `mssql+pyodbc` 方言和 Microsoft ODBC Driver 18。下面示例里的 `localhost:1433` 表示 SQL Server 运行在当前电脑或当前容器网络中，真实部署时需要替换为实际数据库地址：

```dotenv
DATABASE_URL=mssql+pyodbc://sa:YourStrongPassword%21123@localhost:1433/support_agent?driver=ODBC+Driver+18+for+SQL+Server&TrustServerCertificate=yes&LongAsMax=Yes
```

仓库提供 `compose.yaml`。已安装 Docker 时可启动本地 SQL Server Developer Edition：

```powershell
$env:MSSQL_SA_PASSWORD = "YourStrongPassword!123"
docker compose up -d
```

当前数据约束包括：

- `workflow_checkpoints.ticket_id` 主键：防止重复创建工单；
- `refunds.idempotency_key` 唯一约束：防止重复退款；
- 每个节点后保存完整 Pydantic 状态：进程重启后可恢复；
- 退款响应超时后重试：数据库已提交时返回原退款记录。

## 测试

```powershell
python -m pytest -q
```

测试覆盖：

- 自动补偿；
- 高金额人工审批；
- 退款提交后响应超时与幂等重试；
- 中断后从检查点恢复；
- 模型输出超额金额被 Reviewer 拒绝；
- FastAPI创建、查询、恢复、审批和重复工单冲突。

SQL Server集成测试默认跳过。配置真实测试库后运行：

```powershell
$env:TEST_SQLSERVER_URL = $env:DATABASE_URL
python -m pytest -m sqlserver -q
```

## 目录

```text
src/support_agent/
  api.py            # FastAPI 路由
  config.py         # 环境配置
  models.py         # Pydantic请求、响应和工作流状态
  model_client.py   # OpenAI结构化输出与Fake模型
  agents.py         # 五个节点
  workflow.py       # 调度、审批、恢复、重试
  database.py       # SQLAlchemy/SQL Server持久化与幂等约束
tests/
  test_workflow.py
  test_api.py
  test_sqlserver_integration.py
```

旧版确定性基线说明保存在 `README.baseline.md`；旧代码审查示例也保留在仓库中，便于展示项目演进。

## 当前验证边界

自动化测试在 Fake模型和SQLite上运行。当前开发机没有 `OPENAI_API_KEY`、Docker和已确认的SQL Server ODBC运行环境，因此真实模型调用与SQL Server集成测试尚未在本机执行；对应代码、环境配置和可选集成测试已经提供。

参考资料：

- [OpenAI Responses API](https://developers.openai.com/api/reference/resources/responses)
- [FastAPI Response Model](https://fastapi.tiangolo.com/tutorial/response-model/)
- [SQLAlchemy Microsoft SQL Server](https://docs.sqlalchemy.org/en/20/dialects/mssql.html)
- [Microsoft SQL Server容器快速入门](https://learn.microsoft.com/zh-cn/sql/linux/install-upgrade/quickstart-install-docker)
