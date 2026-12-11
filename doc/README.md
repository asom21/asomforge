# 本地数据目录

<!-- 约定本地配置、运行记录、工作区和日志的固定存储目录。 -->

本目录保存 AsomForge 的个人本地数据，与保存项目文档的 [docs/](../docs/README.md) 分开。

状态：配置中心、Claude Code / Codex 平台设置和运行记录使用此目录。

## 固定结构

```text
doc/
├── README.md
├── config/
│   ├── skills/       # Skill 目录，保留 SKILL.md 与配套文件
│   ├── prompts/      # Prompt 内容与变量配置
│   └── platforms/    # Claude Code / Codex 设置与最近试运行
├── agents/           # 可复用 Agent 配置
├── triggers/         # 项目定时触发配置
├── workflows/        # 全局 Workflow 模板
├── runs/             # SQLite 运行记录与节点产物
├── workspaces/       # 工作区登记、默认工作区目录与每次 Run 的 worktree
│   ├── projects/     # 项目工作区登记 JSON
│   ├── default/      # 默认工作区的托管执行目录
│   └── <run_id>/     # git worktree
├── private/          # 导入来源副本等本机数据
└── logs/             # 本地应用日志
```

目录表示数据用途，不要求为每类资源创建独立服务或通用插件框架。

## 保存约定

- 配置中心使用本地文件；运行记录使用 `doc/runs/runs.sqlite3`。
- Agent 配置保存为 `doc/agents/<id>.json`，节点通过 `profile_id` 引用。
- 定时触发保存为 `doc/triggers/<id>.json`；触发执行产生的是普通运行记录。
- Workflow 保存为 `doc/workflows/<id>.json`；正式产物放在 `doc/runs/<run_id>/artifacts/`。
- 工作区登记保存在 `workspaces/projects/<id>.json`；默认工作区固定为 `default`，其托管目录是 `workspaces/default/`。删除项目工作区只移除登记，不删除用户目录。
- 每次 Run 的 git worktree 仍放在 `workspaces/<run_id>/`，与工作区登记分开。
- 默认数据根目录是项目根目录下的 `doc/`。后端入口统一管理数据根目录，允许通过本机启动配置调整，业务代码不散布本机绝对路径。
- Skill 保留标准目录及其内部相对引用：`skills/<id>/resource.json` 与 `<标准包名>/SKILL.md` 及配套材料。Prompt 按 ID 保存为 JSON。
- 平台设置保存在 `config/platforms/settings/<platform>.json`；Claude Code 与 Codex 的认证和配置目录由各自 CLI 管理，不写入本目录。
- 原始导入来源保存在 `private/sources/`。本目录不保存模型或 MCP 凭据。
- 本文件是可提交的目录说明，其余本机数据由项目根目录的 .gitignore 排除。拉取项目后，应用入口按约定创建缺少的数据目录，目录为空不代表已经实现配置能力。

当前配置分类为 Skill、Prompt、运行平台，以及尚未实现的插件占位入口。MCP、Tool、全局大模型资源和 DeepSeek Harness 已删除。

运行记录、运行时请求、工作区、独立对话、并行/条件调度和原生会话恢复见 [ADR 0005](../docs/decisions/0005-cli-agent-control-plane.md)；定时触发支持固定间隔与 cron，并提供本机 Webhook；重启时自动恢复中断运行。循环链路和插件接入尚未实现。
