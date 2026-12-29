# 本地数据目录

<!-- 约定本地配置、运行记录、工作区和日志的固定存储目录。 -->

本目录保存 AsomForge 的个人本地数据，与保存项目文档的 [docs/](../docs/README.md) 分开。

状态：配置中心、Claude Code / Codex 平台设置、组织与定时任务配置和运行记录使用此目录。开发模式（`python -m asomforge`）默认数据根目录为本目录 `doc/`；桌面应用默认数据根目录为用户文档目录下的 `Documents\AsomForge\data`，内部布局与本目录一致，另含桌面状态文件 `desktop-state.json`（后端端口、窗口位置尺寸与上次选择目录）。桌面应用不自动迁移已有 `doc/`，需要时可手动拷贝或用 `--data-dir` 指回旧目录；两者都可用 `--data-dir` 或 `ASOMFORGE_DATA_DIR` 覆盖。

## 固定结构

```text
doc/
├── README.md
├── config/
│   ├── skills/       # Skill 目录，保留 SKILL.md 与配套文件
│   ├── prompts/      # Prompt 内容与变量配置
│   └── platforms/    # Claude Code / Codex 设置与最近试运行
├── agents/           # 可复用 Agent 配置（含自动生成名片）
├── organizations/    # 全局组织模板
├── instances/        # 工作区中的组织实例与模板版本快照
├── schedules/        # 定时任务与 Webhook 令牌
├── runs/             # SQLite 运行记录与节点产物
├── workspaces/       # 工作区登记与组织实例 worktree
│   ├── projects/     # 工作区登记 JSON
│   └── instances/    # git 项目的组织实例 worktree
├── private/          # 导入来源副本等本机数据
└── logs/             # 本地应用日志（桌面运行日志为 desktop.log）
```

目录表示数据用途，不要求为每类资源创建独立服务或通用插件框架。

## 保存约定

- 配置中心使用本地文件；运行记录使用 `doc/runs/runs.sqlite3`。
- Agent 配置保存为 `doc/agents/<id>.json`，自动生成名片并随配置保存；组织成员通过 `profile_id` 引用。
- 组织模板保存为 `doc/organizations/<id>.json`；组织实例保存为 `doc/instances/<id>.json`，内含安装时固定的模板快照。
- 定时任务保存为 `doc/schedules/<id>.json`；到期或 Webhook 触发产生的是普通运行记录。
- 正式产物放在 `doc/runs/<run_id>/artifacts/`，为自由文本 Markdown；运行、节点访问、交接、对话与事件记录在 `doc/runs/runs.sqlite3`。
- 工作区登记保存在 `workspaces/projects/<id>.json`；默认工作区固定为 `default`，其目录默认位于用户文档目录下的 `AsomForge/default-workspace/`，不等同于应用数据根，可用 `--workspace-dir` 或 `ASOMFORGE_WORKSPACE_DIR` 覆盖。空旧目录会自动迁移登记，非空旧目录保留原路径。删除项目工作区只移除登记，不删除用户目录。
- git 项目的组织实例在安装时创建稳定 worktree，位于 `workspaces/instances/<instance_id>/`，分支为 `asomforge/org-<id 前 8 位>`；删除实例移除 worktree 但保留分支。非 git 项目直接共享工作区目录，不创建 worktree。
- 开发模式默认数据根目录是项目根目录下的 `doc/`，桌面应用默认为用户文档目录下的 `AsomForge/data`。后端入口统一管理数据根目录，允许通过本机启动配置调整，业务代码不散布本机绝对路径。
- Skill 保留标准目录及其内部相对引用：`skills/<id>/resource.json` 与 `<标准包名>/SKILL.md` 及配套材料。Prompt 按 ID 保存为 JSON。
- 平台设置保存在 `config/platforms/settings/<platform>.json`；Claude Code 与 Codex 的认证和配置目录由各自 CLI 管理，不写入本目录。
- 原始导入来源保存在 `private/sources/`。本目录不保存模型或 MCP 凭据。
- 本文件是可提交的目录说明，其余本机数据由项目根目录的 .gitignore 排除。拉取项目后，应用入口按约定创建缺少的数据目录，目录为空不代表已经实现配置能力。

当前配置分类为 Skill、Prompt、运行平台，以及尚未实现的插件占位入口。MCP、Tool、全局大模型资源和 DeepSeek Harness 已删除。

组织协作、交接与持久会话、定时任务和原生会话恢复见 [ADR 0005](../docs/decisions/0005-cli-agent-control-plane.md) 与 [技术路线](../docs/decisions/technology-direction.md)；桌面端交付形态与数据位置见 [ADR 0008](../docs/decisions/0008-desktop-delivery.md)；插件接入尚未实现。
