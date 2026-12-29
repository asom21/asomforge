# 文档导航

<!-- 汇总项目说明、技术决策、配置中心与示例的文档入口。 -->

## 项目与产品

- [项目介绍](../AsomForge-项目介绍.md)
- [项目说明、系统架构与核心概念](../AsomForge-项目说明与架构设计.md)
- [配置中心使用说明](./configuration-center.md)
- [配置导入示例](./examples/)

## 工程与技术

- [系统全景架构（最终形态）](./architecture/final-architecture.html)：五层架构全景，含 PNG 版本。
- [工程结构与模块边界](./architecture/project-structure.md)
- [本地数据目录与保存约定](../doc/README.md)
- [技术路线与待确认项](./decisions/technology-direction.md)
- [ADR 0001：模块优先后端结构](./decisions/0001-module-first-backend.md)
- [ADR 0002：第一版执行链路运行时](./decisions/0002-v1-execution-runtime.md)
- [ADR 0005：以 Claude Code / Codex CLI 为执行内核](./decisions/0005-cli-agent-control-plane.md)
- [ADR 0006：采用 server/ 与 ui/ 两个应用根](./decisions/0006-server-ui-app-roots.md)
- [ADR 0007：直接驱动本机 Claude Code CLI](./decisions/0007-local-claude-code-cli.md)
- [ADR 0008：桌面端交付形态](./decisions/0008-desktop-delivery.md)
- [第一版执行链路设计](./superpowers/specs/2026-12-01-v1-execution-design.md)
- [接口与产物契约目录](./contracts/README.md)
- [开发协作规范](../AGENTS.md)

## 目录约定

- `architecture/`：系统职责、工程结构与模块关系。
- `decisions/`：选型、取舍和正式技术决策，明确决策状态。
- `contracts/`：后续 API、事件和 Agent 产物交接约定。

已有产品与架构文档保留在项目根目录，不重复复制。详细设计应引用已有概念，避免相同概念产生互相矛盾的版本。
