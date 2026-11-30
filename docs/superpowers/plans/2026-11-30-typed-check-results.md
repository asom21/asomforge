# 检查结果类型化 Implementation Plan

<!-- 定义结果建模、调用链改造、事件输出及验收的实施步骤。 -->

> **For agentic workers:** REQUIRED SUB-SKILL: Use executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** 检查结果从创建到保存与SSE输出均使用明确类型，安全处理内部错误。

**Architecture:** domain/checks.py定义结论、详情、最终结果与running事件。MCP/模型适配器返回结论，应用服务生成完整结果；平台复用现有模型。共享SSE输出统一验证、序列化和安全错误终态，不增加HTTP包装。

**Tech Stack:** Python3.12+、Pydantic2、FastAPI、pytest、HTTPX；TypeScript、OpenAPI、pnpm。

**Spec:** [设计](../specs/2026-11-30-typed-check-results-design.md)

## Global Constraints

- 用户授权直接实施；本次不自动提交、合入或推送。
- 在当前目录的新分支工作，不创建新worktree、不改运行数据或其他服务。
- 不保留旧检查记录兼容；不删除/改写用户文件，不删除其他配置兼容。
- 保留JSON字段及省略语义，默认端口5174/8001不变，无全局HTTP外壳。
- 内部错误safe internal_error且不登记，取消独立；保留并发、超时、密钥隔离和版本检查。

## Review Focus

- details union不能吞掉错误字段，MCP计数0与未声明能力不同。
- 草稿/已删/过期结果也必须校验，无需依赖持久化触发验证。
- 已发running后异常仍有安全终态，finally不能二次抛错；取消不发internal_error。
- typed对象可被绕过构造/赋值，登记前与输出前验证，诊断不能暴露异常文本或凭据。
- 旧检查详情读取应报错且保留文件；SSE与GET序列化可选字段不应产生无意义null。

---

### Task 1: 结果与详情建模，贯穿检查与登记

**Files:** 新建 backend/src/asomforge/domain/checks.py、backend/tests/unit/test_check_results.py；修改 domain/configurations.py、domain/model_connections.py、runtimes/{mcp,checks,model_connections}.py、application/{configurations,model_connections,platforms}.py 以及现有相关测试。

**Interfaces:** CheckOutcome四字段；CheckResult补resource_id/revision/cwd/checked_at，details仅允许空、MCP或完整模型详情。check_mcp/generate_text返回CheckOutcome；CheckService.run/ModelConnectionService.run/run_default返回CheckResult；record_check(resource,result:CheckResult)->bool；PlatformService.test返回PlatformTestResult。

- [x] 新增失败测试 test_details_reject_unknown_fields_and_invalid_counts、test_optional_details_preserve_zero_and_omission、test_draft_zero_metadata_allowed、test_legacy_details_rejected_without_rewriting；运行unit专项确认失败。
- [x] 实现严格模型、最早构造及最终结果校验；details optional只在详情字段层省略None，不全局exclude_none/defaults。
- [x] 将adapter/应用层/登记调用改为模型属性访问，保留失败分类，ValidationError及实现异常不伪装成连接失败；声明应用层typed返回。
- [x] 调整只因内部接口变成对象而变化的测试访问方式；运行领域、模型、MCP、平台集成测试，确认正常保存及过期/删除不回写。

### Task 2: typed SSE、安全内部错误与契约

**Files:** 修改 api/{checks,model_connections,platforms}.py，新增 backend/tests/integration/test_check_events.py；修改 domain/platforms.py（仅必要校验配置）、backend/openapi.json、frontend/src/api/{schema.d.ts,client.ts,models.ts,platforms.ts} 及必要组件。

**Interfaces:** check_stream(request,run,result_type,on_error)->StreamingResponse；run返回终态模型，on_error只构造安全失败且不登记；CheckRunningEvent仅status='running'/message。路由显式提供资源/平台版本元数据。OpenAPI的text/event-stream body为running|对应终态，生成前端联合类型。

- [x] 写失败测试 test_invalid_and_unexpected_results_emit_safe_terminal_without_persistence、test_platform_internal_failure_preserves_shape、test_sse_cancellation_is_not_internal_error、test_openapi_exposes_event_models，运行确认红灯。
- [x] 共享输出校验终态并模型序列化；捕获普通Exception返回internal_error，安全记录异常类型及代码位置，绝不记录输入/异常原文；finally仅取消/等待未完成task，已处理异常不二次抛出。
- [x] 路由声明事件模型，平台保持自身字段。序列化准备在登记前校验；取消不被捕获为失败。更新前端generated类型使用并清理手工running联合。
- [x] 运行事件与真实取消/超时/并发测试；导出OpenAPI、生成前端类型、运行前端测试及build。

### Task 3: 旧结果分支清理、文档与最终审查

**Files:** frontend/src/features/configuration/{ResourceList.tsx,models/ModelProbe.tsx,models/ModelCatalogEditor.tsx}及相关旧记录分支（先查调用）；docs/{configuration-center.md,decisions/technology-direction.md}、backend/README.md、frontend/README.md。

- [x] 删除历史发现结果显示/接受逻辑与过时测试预期，不增加迁移fallback，旧文件测试明确GET/list422且字节不变。
- [x] 文档说明typed边界、安全internal_error、不兼容旧检查详情的报错策略，更新设计旧约定的继承关系。
- [x] 全量pytest、Ruff check/format、pnpm test/format:check/build、git diff --check均通过；只用隔离测试数据。
- [x] 一次全范围独立审查；重要问题以失败回归测试先复现再修正，再运行相关及完整检查。
- [x] 汇报完成内容、验证证据、剩余限制；保留未提交改动等待用户后续操作。
