# 配置中心使用说明

<!-- 说明配置中心的操作、导入格式、平台检测、执行配置与数据备份。 -->

配置中心管理 Skill、Prompt 和运行平台，并提供尚未实现的插件占位入口。没有登录，也不需要数据库。启动方式见[README](../README.md)。

## 配置与保存

左侧选择分类，右侧使用全宽表格管理配置。顶部按关键词和启用状态筛选，点击搜索生效，重置恢复全部；底部支持分页。新建和编辑使用弹窗，Skill 使用较大的正文编辑窗口，并列出包内配套文件。每条配置有稳定 ID 和 revision；修改时校验版本，避免两个窗口互相覆盖。

列表中的启用开关用于 Skill 和 Prompt；停用保留正文与 Skill 配套文件。切换会更新版本。编辑已有配置时保留当前启用状态。

## 运行平台

运行平台固定为 Claude Code 和 Codex。平台设置只保存可执行文件路径和默认模型，认证与配置目录由各 CLI 自己管理。

- 检测会读取程序路径、版本和认证状态，并返回适配器声明的模型候选。
- Claude Code 使用 Claude Agent SDK，需要原生可执行文件；SDK 自带的 `claude.exe` 会作为回退。`.cmd`/`.bat` 包装不能交给 SDK 启动。
- Codex 使用 `codex app-server` 的 stdio JSON-RPC。
- 试运行在系统临时目录执行一次最小会话，不读取项目文件。它会真实调用模型，必须由用户明确发起。
- 检测通过不代表 Agent 链路一定成功；账号额度、网络、模型可用性仍可能导致试运行失败。

## 节点配置

画布节点可以选择平台、模型、Skill、Prompt、权限模式和是否允许提问。

- 模型留空时使用平台默认模型；节点可以填写模型 ID 覆盖。
- 逐次确认模式把 CLI 原生工具审批转成界面按钮；全自动模式直接放行。
- 允许提问时，Claude 的 `AskUserQuestion` 和 Codex 的 `requestUserInput` 会转成运行时请求，回答后回到同一个 CLI 会话。
- 一个 Workflow 绑定一个项目工作区。默认每次 Run 创建独立 git worktree；非 git 项目或共享模式直接使用项目目录。

## 导入格式

先选择文件或粘贴 JSON，再解析预览。预览不保存配置、不启动程序。确认时会再次校验来源。

| 类型 | 支持的输入 |
| --- | --- |
| Skill | SKILL.md、完整目录或 ZIP；保留配套文件和包内相对路径 |
| Prompt | .md、.txt 或本平台资源 JSON |

Skill 的 SKILL.md 需要 YAML frontmatter，包含标准 name 和 description。name 使用小写字母、数字和单连字符，最多 64 个字符；名称与描述直接从 frontmatter 读取，无需重复填写。ZIP 不能包含路径越界、符号链接或嵌套 Skill。编辑正文会保留包内配套文件。

本平台资源 JSON 可以是单个 `{ "name": "名称", "config": { ... } }`，也可以是 `{ "resources": [ ... ] }`。导入忽略外部 ID，生成自己的 ID。

遇到同名配置，默认跳过已有项；也可选择替换或另存。替换保留原 ID，另存创建新 ID 并区分名称。批量结果逐项显示保存、跳过和失败。

## 执行与恢复

运行记录、运行时请求、产物索引和事件保存在 `doc/runs/runs.sqlite3`。正式产物在 `doc/runs/<run_id>/artifacts/`。

应用停止时 CLI 进程结束，未完成的 Run 标记为 `interrupted`。重启后由用户点击“恢复运行”，平台使用最后尝试保存的 Claude session ID 或 Codex thread ID 继续。进程死亡期间没有完成的回合不承诺精确断点，也不自动重放工具副作用。

失败节点可以手动重试，旧尝试和失败记录保留。运行事件通过 SSE 推送到界面。

## 数据与备份

Skill 和 Prompt 在 doc/config/ 按 ID 保存；Skill 使用 `skills/<id>/resource.json` 和 `<标准包名>/SKILL.md` 及配套材料。导入来源在 doc/private/sources/。详见[固定目录约定](../doc/README.md)。

平台认证与凭据不写入 AsomForge 数据目录，由 Claude Code 和 Codex 自己保存。在应用停止后备份整个数据根目录；恢复时保持 config/、workflows/、runs/ 和 workspaces/ 配套。

同一数据根目录只运行一个后端实例；单进程内协调写入，更新核对 revision，文件使用临时写入和替换。应用默认仅接受本机访问，并拒绝外部页面的跨域请求。

MCP、Tool、全局大模型和 DeepSeek Harness 已删除，不再提供配置入口。并发链路、定时调度和自动恢复留待后续设计。
