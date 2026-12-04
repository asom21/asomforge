# ADR 0004：自托管 Langfuse 承载 Agent 运行观测

<!-- 记录使用自托管 Langfuse、SSH 隧道访问和低侵入回调观测节点运行的决策。 -->

- 状态：已采纳并部署
- 日期：2026-12-04
- 影响范围：`runtimes/agent/tracing.py`、节点执行回调、后端环境变量、服务器 /opt/langfuse

## 背景

节点 Agent 的模型调用、工具调用和中间消息目前只能通过运行记录与日志排查，缺少按 Run 聚合的调用链、耗时和 Token 视图。需要在不改变执行流程、不把敏感凭据写入观测数据的前提下，增加一个可自托管、对代码侵入低的观测平台。

## 决策

- 采用 Langfuse 自托管（v4.93.0，Docker Compose），部署在自有服务器 `/opt/langfuse`，只监听服务器回环地址，经 SSH 隧道访问。
- 不使用 LangSmith：其自托管版本需要企业授权，云端版本会把运行数据上传出本地环境，与“数据在本地”的边界冲突。
- 观测接入放在 `runtimes/agent/tracing.py`：为每次尝试的 LangGraph 调用挂 LangChain `CallbackHandler`，通过 metadata 关联 `run_id`、`node_run_id`、`attempt_id`，Langfuse 会话即 Run。
- 凭据脱敏在 SDK 侧完成：递归屏蔽 api key、authorization、password、token、cookie 等键，值替换为 `***`。
- 观测是尽力而为：未配置环境变量或 Langfuse 不可用时跳过回调并记录警告，不改变 Run/NodeRun/Attempt 状态和执行结果。
- 环境变量只有 `LANGFUSE_HOST`、`LANGFUSE_PUBLIC_KEY`、`LANGFUSE_SECRET_KEY`，实际密钥保存在 `doc/private/`，不提交仓库；`LANGFUSE_HOST` 指向隧道地址 `http://127.0.0.1:3000`。
- 服务器资源受限（3.5GB）：容器设置内存上限（web 768MB、worker 384MB、ClickHouse 1GB、Postgres 160MB、Redis 96MB、MinIO 128MB）；Milvus、Qdrant 容器已停止但保留数据卷；MySQL 与宝塔面板保持运行。

## 后果

- 正面：每次节点执行产生完整 trace，可按 Run 查看节点、模型与工具调用；执行层不改动，只在图调用处附加回调配置。
- 代价：服务器常驻约 2.9GB 内存，剩余空间有限；ClickHouse 在大批量写入时可能触发内存上限，需要按实际使用观察。
- 数据保留：Langfuse OSS v4 的自动数据保留属于企业功能，项目设置中不提供 30 天保留项，API 返回 `data-retention entitlement` 与 `project:update` 权限错误。当前不做自动清理，先观察数据量；需要时再评估 ClickHouse TTL 或定期清理脚本，并说明其非官方支持的性质。
- 外部契约：HTTP 接口、OpenAPI 与前端不变；未设置环境变量时行为与之前一致。

## 备选方案

- LangSmith 云端：接入最省事，但运行数据离开本地，且需要账号与额度。
- LangSmith 自托管：功能完整，但需要企业授权，超出个人本机范围。
- Arize Phoenix：可自托管且更轻，但 LangChain 回调与按会话聚合的使用体验不如 Langfuse。
- 直接接入 OpenTelemetry：最通用，但需要自行搭建后端与界面，相当于重新实现观测平台。
