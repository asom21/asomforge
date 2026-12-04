# 第一版 Agent 执行链路设计

<!-- 定义第一版执行链路的领域模型、存储、接口、状态与运行流程。 -->

状态：已实现基础闭环（2026-12-01）
范围：配置中心之后的第一个执行闭环；不接入 Codex / DeepSeek Harness。

## 1. 目标与非目标

第一版目标是跑通一条可重复使用的线性 Agent 链路：

- 画布创建、编辑并保存 Workflow；
- 手动启动 Run，由 AsomForge 自己执行 Agent；
- Agent 可绑定 Skill、MCP、模型，并使用节点自己的 Prompt；
- 上游产物按契约交给下游；
- 支持节点级人工提问与回答；
- 保存运行状态、消息和产物，支持手动重试失败节点。

第一版不做：

- Codex、DeepSeek Harness、Claude Code 等外部运行平台接入；
- A2A、外部 Agent、Agent 之间自由聊天；
- 条件分支、循环、并行汇合；
- 定时触发、调度、自动重试、自动崩溃恢复；
- 跨 Run 长期记忆；
- 云端、多用户、MySQL 等线上数据库。

## 2. 核心术语

| 术语 | 含义 |
| --- | --- |
| Workflow（流程） | 画布定义，包含节点和边 |
| AgentNode（Agent 节点） | 节点本身就是 Agent 使用定义：角色 Prompt、模型、Skill、MCP 绑定 |
| Edge（边） | 依赖关系与产物交接契约；不是聊天通道 |
| Run（运行/任务） | 一次完整执行；对应左侧一个任务对话 |
| NodeRun（节点运行） | 某个节点在该 Run 中的执行记录和对话 |
| Attempt（尝试） | 节点的一次实际执行；重试创建新 Attempt |
| PendingQuestion | NodeRun 通过 `ask_user` 提出的待回答问题 |
| Artifact（产物） | 节点最终提交的正式交付内容 |
| RunEvent | 带序号、用于 SSE 推送和断线补发的执行事件 |

## 3. Workflow 定义

Workflow 保存为 `doc/workflows/<uuid>.json`，使用原子写入和 `revision` 乐观锁。

```json
{
  "schema_version": 1,
  "id": "uuid",
  "name": "需求到执行",
  "description": "",
  "revision": 3,
  "created_at": "2026-12-01T10:00:00Z",
  "updated_at": "2026-12-01T10:00:00Z",
  "nodes": [
    {
      "id": "n1",
      "name": "需求明确",
      "description": "",
      "prompt": "你负责把需求整理为可执行任务。",
      "model_id": "model-resource-id",
      "skill_ids": ["skill-id"],
      "mcp_ids": ["mcp-id"],
      "allow_questions": true,
      "position": { "x": 120, "y": 80 }
    }
  ],
  "edges": [
    {
      "id": "e1",
      "source": "n1",
      "target": "n2",
      "contract": { "format": "text", "json_schema": null }
    }
  ]
}
```

### 3.1 节点

- `prompt` 属于节点；从配置中心选择 Prompt 时只复制内容，之后不再联动。
- `model_id` 只能选择已配置的大模型连接。
- `skill_ids`、`mcp_ids` 按 ID 绑定，运行时读取最新内容。
- `allow_questions` 控制是否向模型暴露 `ask_user` 工具。

### 3.2 边

- 只表达上游产物到下游输入的依赖和契约。
- 第一版支持 `text` 和 `json`；`json` 可选 JSON Schema，只校验结构。
- Agent 之间不直接自由聊天，不传递上游完整对话。

### 3.3 校验

保存和启动时校验：

- 线性链路：一个起点、一个终点、每个节点最多一进一出、无环、无分支；
- 单节点流程允许；
- 节点 ID、边 ID 唯一；
- 模型、Skill、MCP 存在且启用；
- Prompt 非空；边契约合法；
- 有活动 Run 的 Workflow 禁止删除。

## 4. 运行存储

配置与 Workflow 使用本地文件；运行记录使用 SQLite：`doc/runs/runs.sqlite3`。

| 表 | 主要内容 |
| --- | --- |
| `runs` | workflow_id、workflow_revision、workflow_snapshot、title、input、status、时间、错误 |
| `node_runs` | run_id、node_id、状态、当前 Attempt、输入/输出产物引用 |
| `attempts` | node_run_id、attempt_no、thread_id、状态、配置引用、时间、错误 |
| `messages` | run/node/attempt、序号、角色、内容、工具调用与结果 |
| `pending_questions` | 问题、状态、回答、时间 |
| `artifacts` | run/node/attempt、格式、路径、大小、校验和、契约 |
| `run_events` | 递增序号、事件类型、JSON 数据、时间 |

- SQLite 使用 WAL、外键和短事务。
- LangGraph checkpointer 单独放 `doc/runs/checkpoints.sqlite3`。
- 产物正文放 `doc/runs/<run_id>/artifacts/<node_run_id>/`。
- 私密凭据只保存引用，不进入数据库、消息或产物。

### 4.1 Workflow 定义快照与资源引用

Run 启动时保存一份 Workflow 定义快照（节点、连线、位置和交接契约），运行画布始终展示启动时的定义；旧 Run 缺少快照时回退到当前 Workflow 文件。

Run/Attempt 仍只记录 Skill、MCP 和模型的 ID + revision，不保存资源正文。因此资源之后被修改或删除时，旧 Run 可以显示使用了哪些 revision，但无法完整还原当时的 Skill/Prompt/MCP 内容。第一版接受这个限制。

有活动 Run（`running` 或 `waiting_input`）时，禁止修改和删除对应 Workflow 定义；Run 结束后恢复编辑。

## 5. 状态机

Run：

```text
running -> waiting_input -> running
running -> succeeded
running -> failed
running -> canceled
waiting_input -> canceled
```

NodeRun：

```text
pending -> ready -> running
running -> waiting_input -> running
running -> succeeded
running -> failed
* -> canceled
```

Attempt：

```text
running -> waiting_input -> running
running -> succeeded
running -> failed
* -> canceled
```

规则：

- 等待回答暂停当前 Run/NodeRun/Attempt，不占执行资源，没有超时；
- 其他 Run 照常执行；
- 失败 Run 停止推进，等待手动重试；
- 只重试失败节点，新建 Attempt，旧 Attempt 保留；
- 上游已成功产物复用，不重跑；
- 取消会取消当前 Task、关闭 MCP 客户端，并写入 `canceled`。

## 6. 执行流程

1. `POST /api/workflows/{id}/runs` 校验流程与资源，创建 Run、NodeRun 和初始消息，立即返回 `run_id`。
2. 后台 asyncio Task 启动第一个节点，创建 Attempt。
3. 用 Deep Agents `create_deep_agent` 构建节点 Agent：
   - LangChain ChatModel 映射三种模型协议；
   - `MultiServerMCPClient` 加载绑定的 MCP 工具，按需加入 `ask_user`；
   - system prompt = 节点 Prompt + 输出契约说明；Skill 清单由 SkillsMiddleware 注入；
   - 绑定的 Skill 包写入只读 `/skills/` 虚拟目录，模型按需读取 `SKILL.md` 与附件；
   - 输入 = Run 初始 input 或上游产物；
   - 默认 general-purpose 子 Agent 关闭。
4. 模型自行决定是否调用 MCP 工具；工具自动执行，不做逐次审批；节点总超时默认 10 分钟，图递归上限 60 步。
5. 工具执行错误作为工具结果返回模型；MCP 连接/协议级失败使节点失败。
6. 上下文接近模型预算时，使用 Deep Agents 内置摘要中间件压缩较早消息，保留最近消息。
7. 产物按交接契约生成：
   - `text` 取模型最终消息，保存为 `.md`；
   - `json` 通过 `response_format` 生成结构化结果，取 `structured_response` 并按 JSON Schema 校验；失败则节点失败。
8. 节点成功后保存产物，推进下一个节点；全部完成则 Run 成功。
9. `ask_user` 触发 LangGraph `interrupt`，写入待回答问题，Run/NodeRun 进入 `waiting_input`；回答后从同一 thread 继续。
10. 手动重试失败节点时重新读取最新资源，创建新 Attempt；旧 Attempt 保留。

## 7. 运行界面

### 7.1 入口与只读画布

- 左侧点击流程进入可编辑的流程画布；点击流程下的任务进入只读的运行画布。
- 运行画布展示该 Run 启动时的 Workflow 定义，不允许拖动节点、建立连线或修改配置。
- 活动 Run 期间锁定对应流程定义：前端禁用编辑操作，后端拒绝 Workflow 更新和删除。

### 7.2 节点状态与提问

- 节点状态：等待灰色、就绪/执行中蓝色、等待回答琥珀、完成绿色、失败红色、取消灰色。
- 节点完成后保持绿色，下一个节点自动进入执行中；连线随目标节点状态着色。
- Agent 调用 `ask_user` 时，运行画布右上角显示红色感叹号和“待回答”入口。
- 点击红色提醒打开回答弹窗，默认只展示当前提问和回答框，最近上下文可展开；提交后弹窗关闭、节点恢复执行。
- 回答弹窗的“历史记录”打开当前节点的完整问答，按尝试分组，只读，不跨节点。

### 7.3 详情与节点查看

- 页头显示任务标题、所属流程、状态和开始时间；操作包括“详情”“编辑流程”和“取消”。
- “编辑流程”在活动 Run 期间禁用；“取消”仅在活动 Run 期间显示。
- “详情”打开运行记录总览：每个节点显示状态、尝试次数和产物数量，点击节点查看该节点的对话、产物和尝试。
- 点击等待回答的节点直接打开回答弹窗；其他节点点击打开只读节点详情。
- 节点对话只包含该节点的消息，不混合其他节点的对话。

## 8. 模型与 MCP

### 8.1 模型协议

第一版支持三种协议的工具调用：

- OpenAI Chat Completions；
- OpenAI Responses；
- Anthropic Messages。

使用 LangChain `ChatOpenAI`（Chat Completions / Responses）和 `ChatAnthropic`，从现有大模型连接配置构造：

- `base_url`、API Key 引用、协议、模型 ID；
- 输出 token 字段、推理档位映射按现有配置转换；
- 模型不支持的参数不发送。

### 8.2 MCP

- 将现有 `McpConfig` 转换为 `MultiServerMCPClient` 的服务器配置；
- 支持 stdio、Streamable HTTP、SSE；
- 运行时解析 `env`、`headers` 的私密引用；
- 工具名冲突时使用 `server__tool` 前缀；
- 绑定 Agent 的所有 MCP 工具都暴露给模型；
- 不实现配置中心的 Tool 分类。

### 8.3 上下文

节点上下文只包含：

- 节点 Prompt；
- 绑定 Skill 的名称和描述；`SKILL.md` 正文与包内附件由模型按需读取；
- 上游正式产物；
- 本节点消息、工具结果、用户回答。

不传递上游完整对话，不跨节点或跨 Run 复用上下文。默认不启自主分派的子 Agent；节点内部执行过程由 Deep Agents 管理，平台仍只记录本节点消息和产物。

## 9. API 与事件

```text
GET    /api/workflows
POST   /api/workflows
GET    /api/workflows/{id}
PUT    /api/workflows/{id}
DELETE /api/workflows/{id}
GET    /api/workflows/{id}/runs

POST   /api/workflows/{id}/runs
GET    /api/runs/{id}
GET    /api/runs/{id}/events
GET    /api/runs/{id}/artifacts/{artifact_id}
POST   /api/runs/{id}/nodes/{node_run_id}/answer
POST   /api/runs/{id}/cancel
POST   /api/runs/{id}/nodes/{node_run_id}/retry
```

SSE 事件：

```text
run.updated
node.updated
attempt.started / attempt.completed
message.created
tool.started / tool.completed
question.asked / question.answered
artifact.created
run.completed / run.failed / run.canceled
```

事件写入 `run_events` 并带递增 `seq`；SSE 支持 `Last-Event-ID` 补发。模型输出不做 token 级流式。

## 10. 并发与等待

- 不设并发上限、不排队；每个 Run 立即启动；
- 等待回答的 Run 不执行、不占资源，也没有超时；
- 多个 Run 可以同时处于 `waiting_input`；
- 单个 NodeRun 同时最多一个待回答问题；
- 并发过高造成的模型限流或本机资源压力按运行错误处理，后续再增加可选限流。

## 11. 安全与边界

- 凭据只在运行时解析，不写入消息、事件、产物或运行记录；
- MCP 工具自动执行，没有逐次审批；工具副作用和幂等性由用户配置的 MCP 服务负责；
- Workflow 定义保存快照，Skill/MCP/Prompt 正文不保存，旧 Run 仍不保证完整复现资源内容；
- 不做自动恢复；进程停止时运行中断，手动重试；
- 不把运行历史自动注入下一次任务。

## 12. 测试

- 单元测试：Workflow 校验、状态转换、契约校验、消息/事件写入；
- 集成测试：使用伪 ChatModel 和伪 MCP 工具跑通单节点、双节点、人工提问、失败重试、取消；
- 不调用真实外部模型或真实 MCP 服务；
- 前端验证画布保存、运行画布状态、提问弹窗、节点详情与历史、SSE 断线补发。

## 13. 未决事项

- MCP 工具副作用的幂等与人工确认策略；
- LangGraph checkpointer 的保留、清理与备份；
- Run/Workflow 删除后的历史保留策略；
- 产物大小上限和大消息截断；
- 可选并发限流、供应商限流重试；
- 未来是否需要显式 WorkflowVersion 发布与回滚界面。
