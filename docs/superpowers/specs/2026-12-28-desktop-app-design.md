# 桌面应用设计

<!-- 说明 AsomForge 桌面端的范围、已定决策、结构约定与验收要求。 -->

状态：已批准（2026-12-28）；排在 P1（[Claude Code 本地 CLI 适配器设计](./2026-12-28-claude-local-cli-design.md)）之后实施。
范围：把 AsomForge 从"仓库内开发服务 + 浏览器"变为可日常使用的本地桌面应用；不改变领域模型与 HTTP/SSE 契约。

## 背景与为什么

当前形态是开发态：

- 启动 `python -m asomforge` 不传 `--data-dir` 时，数据根目录默认是仓库 `doc/`（`server/src/asomforge/main.py`），配置、运行记录、组织实例工作树都住在源码仓库里。
- 界面靠浏览器标签页，后端靠终端维持；关掉终端，调度器与运行引擎一起停止。
- 登记本地项目（项目工作区）的"项目目录"只能手输绝对路径。

目标是让 AsomForge 以桌面应用运行：双击启动、系统原生窗口、关窗驻留托盘、数据与仓库分离，并能在"登记本地项目"时直接弹出系统文件夹选择框。开发模式（vite 5174 + 后端 8001 + 浏览器）原样保留用于开发与调试。

## 目标

1. 桌面应用是日常使用入口：免安装目录 + `AsomForge.exe`，双击启动；窗口与后端同进程；托盘常驻；单实例。
2. 数据与仓库分离：桌面模式默认数据根目录 `Documents\AsomForge\data`；不自动迁移现有 `doc/`。
3. 原生能力：系统文件夹选择器（项目目录）、在资源管理器中打开（组织工作树 / 数据根目录 / 产物目录）、收件箱系统通知、开机自启开关。
4. 打包可复现：一条构建脚本产出 PyInstaller onedir 目录。

## 非目标

- 不做登录、多用户、局域网或远程访问；后端仍只监听 127.0.0.1。
- 不做自动更新、安装器（Inno Setup）、代码签名。
- 不改领域模型、运行语义（中断、自动恢复、定时任务）、HTTP/SSE 契约与现有页面结构。
- 不打包 Claude Code 与 Codex CLI：两者都只检测并使用用户本机安装的 CLI，项目依赖与桌面安装包都不包含 Claude Code 本体（依赖来源见 P1）；首次使用的前提是本机已安装并登录 Claude Code（与 Codex 相同），桌面端不做登录引导。
- 浏览器模式不增加"后端弹系统对话框"接口；平台设置的可执行文件路径不加原生选择按钮。
- 第一版不重做界面风格，只增加上述原生入口。

## 已定决策

| 主题 | 决定 |
| --- | --- |
| 技术路线 | pywebview（6.x，Windows 用 EdgeChromium/WebView2 后端）+ PyInstaller onedir。 |
| 运行形态 | 桌面端替代"两个终端 + 浏览器"成为日常入口；开发模式保留。 |
| 数据根目录 | 桌面默认 `Documents\AsomForge\data`；`--data-dir` / `ASOMFORGE_DATA_DIR` 可覆盖；开发模式默认仍为仓库 `doc/`；默认工作区保持 `Documents\AsomForge\default-workspace`。 |
| 旧数据 | 全新开始，不自动迁移 `doc/`；需要时手动拷贝或 `--data-dir` 指回旧目录。 |
| 窗口 | 默认 1280×820 居中，最小 1024×680，可自由拉动缩放；标题 "AsomForge"；记住上次大小与位置。 |
| 关闭与退出 | 关闭窗口 = 隐藏到托盘继续运行；托盘"退出"才停止，直接退出不二次确认，沿用现有语义（活动任务标记中断，下次启动自动恢复一次）。 |
| 托盘 | 单击/双击切换主窗口显隐；右键菜单：显示主窗口 / 开机自启（勾选，默认关）/ 打开数据目录 / 退出。 |
| 单实例与端口 | 再次启动聚焦已有窗口；桌面模式后端监听 127.0.0.1 的端口并尽量保持稳定：首次启动优先用默认 17801，被占则由系统分配空闲端口，写入数据根目录状态文件；后续启动优先复用，被占用时换新并更新状态文件。 |
| 文件夹选择器 | 项目目录输入框右侧"选择文件夹"按钮 → 系统原生"选择文件夹"对话框（Vista+ IFileOpenDialog 样式，与 DeepSeek Harness 相同）；初值：当前有效路径 → 上次成功选择 → 用户主目录；选中回填，取消保留原值；输入框仍可手输、粘贴；按钮仅在桌面桥存在时显示。 |
| 资源管理器打开 | 组织实例页（打开组织工作树）、托盘菜单（打开数据根目录）、运行详情产物区（打开产物目录）。 |
| 系统通知 | 收件箱新增事项（待回答、待验收、上限暂停、失败）；仅应用在后台（窗口隐藏或未聚焦）时弹；启动时已有事项不补弹；应用运行期间同一事项只弹一次；文案含事项类型 + 工作区/实例/节点名；用 pystray 托盘气泡发送（Windows 10+ 显示为系统通知），点击通知若平台允许则显示并聚焦主窗口；Windows 下 pystray 气泡点击不回调，不额外注册通知协议。 |
| 开机自启 | 托盘菜单勾选开关，写当前用户注册表 Run 项；默认关；自启时静默启动到托盘不弹窗口。 |
| 分发形态 | PyInstaller onedir 免安装目录 + `AsomForge.exe`；不签名、不做自动更新。 |
| 平台设置 | 可执行文件路径保持"手输 + 自动检测"，不加原生选择按钮。 |
| Claude Code 来源 | 与 Codex 相同：只检测本机安装（手填路径 → PATH 原生 exe → npm 全局 → 官方安装位置），不内置、不打包、不做登录引导。 |

## 考虑过的路线

- **pywebview + PyInstaller（采用）**：单 Python 进程，窗口用系统 WebView2；前端加载后端地址，前端代码零改动；托盘与通知用 pystray 托盘气泡，开机自启用 winreg 读写当前用户 Run 项；依赖只有 `pywebview`、`pystray`、`Pillow`、`pyinstaller` 四个。同类样本（uvicorn 线程 + pywebview 窗口 + PyInstaller）：m-prosody-desktop-v2、win-toolbox、Zy-DevBase、kotobako。
- **Tauri v2 + Python sidecar**：插件齐全（托盘/自启/对话框/通知/更新）、体积最小；但需要 Rust 工具链、sidecar 生命周期编排（onefile PID、退出清理、origin 白名单）与三步构建。等有自动更新或分发需求时再考虑换壳，HTTP 契约不变。
- **Electron + Python sidecar**：同类大项目的主流（ComfyUI Desktop、InvokeAI、Langflow Desktop），原生 API 成熟；但多一个 Node 运行时、体积多约 100MB，且我们已冻结依赖，不需要它的"环境编排"能力。
- **纯浏览器 + 后端弹系统对话框**：只解决文件夹选择，不解决常驻、窗口、托盘与数据独立，因此不做。

## 结构约定

### 进程与生命周期

- 单进程：主线程跑 pywebview（`webview.start()` 必须在主线程）；后台 daemon 线程跑 `uvicorn.Server`，挂载与开发模式相同的应用并直接传入预先绑定的 127.0.0.1 监听套接字。uvicorn 0.54 在非主线程运行时不注册信号处理，退出靠设置 `server.should_exit` 并等待线程结束；轮询 `/api/health` 就绪后再创建并显示窗口。
- 窗口加载 `http://127.0.0.1:<port>/`：与页面同源，现有 `local_requests` origin 校验不需要放宽（只查 hostname，随机端口无影响）。
- 端口策略：首次启动优先尝试默认 17801，被占用则绑定 `127.0.0.1:0` 取系统分配的空闲端口，并把端口写入数据根目录状态文件；后续启动优先复用该端口，被占用时换新并更新状态文件。Webhook 地址由页面 origin 拼出，端口稳定时跨重启不变。
- 退出顺序：托盘"退出" → 设 `server.should_exit` → 等 uvicorn 线程结束（现有 lifespan 收尾：停定时调度器、取消运行中的 CLI 进程）→ 结束托盘与窗口 → 进程退出。
- 单实例：Windows 命名互斥量；已有实例时将其主窗口显示并前置，新进程退出。
- 开机自启启动时隐藏窗口，直接驻留托盘。

### 数据目录

- 桌面入口 `python -m asomforge.desktop [--data-dir ...] [--workspace-dir ...] [--ui-dir ...] [--autostart]`：`data_dir` 未指定且无环境变量时默认 `Documents\AsomForge\data`，不存在则创建。
- 与现有 `doc/` 布局一致：`config/`、`agents/`、`organizations/`、`instances/`、`schedules/`、`workspaces/`、`runs/` 等都在数据根目录下。
- 桌面状态文件 `desktop-state.json` 存在数据根目录，字段为 `port`、`window`（`x`、`y`、`width`、`height`）与 `last_directory`（上次选择的目录）；缺失或损坏时回退默认值。
- 开发模式 `python -m asomforge` 的默认数据目录仍为仓库 `doc/`，行为不变。

### 桌面桥

- pywebview 的 `js_api` 对象，页面通过 `window.pywebview.api.*` 调用（导航完成后注入；已核实 pywebview 6.2.1 对 http 页面生效）。前端 `ui/src/desktop.ts` 统一封装：检测桥是否存在、类型化调用方法；浏览器模式返回空实现。
- 第一版方法（命名可由构建者调整，语义固定）：
  - `select_directory(initial?) -> str | null`：弹系统"选择文件夹"对话框，返回有效路径或取消。始终传有效初始目录（pywebview 不传时会用无盘符的 `HOMEPATH`）；Windows 下 `FileDialog.FOLDER` 已核实是 `OpenFileDialog.CreateVistaDialog` + `FOS_PICKFOLDERS` 的现代对话框。
  - `open_in_explorer(path)`：只允许数据根目录与已登记工作区根目录内的现有目录（组织工作树与产物目录均位于数据根目录之下，因此由数据根覆盖）；其他路径拒绝。
  - `notify(title, body)`：系统通知，经 pystray 托盘气泡 `icon.notify` 发送（Windows 10+ 显示为系统通知）；pystray 的 Windows 气泡点击不回调应用，不额外注册通知协议。
  - `get_autostart()` / `set_autostart(enabled)`：读写当前用户 Run 注册表项，返回当前状态。
- 桌面桥只做 UI 层的本机能力，业务仍走 HTTP/SSE。

### 界面改动

- `WorkspaceDialog`（登记本地项目）：项目目录改成"输入框 + 选择文件夹按钮"组合，按钮仅在桌面桥可用时显示；点击以当前输入值为初值；选中回填，取消不变；仍可手输。
- 组织实例页面加"在资源管理器中打开"。
- 运行详情产物区加"打开产物目录"。
- 收件箱通知：基于现有收件箱轮询或 SSE 对比新增事项；只在应用处于后台（窗口隐藏或未聚焦）时发送；启动时已有事项记为基线不通知；应用运行期间同一事项只通知一次（进程内记录）。
- 窗口、托盘与 exe 图标：从现有品牌 mark / `ui/public/favicon.svg` 生成 `.ico` 作为第一版占位。

### 打包与构建

- 新模块 `server/src/asomforge/desktop/`：入口 `__main__.py` 与窗口、后端、托盘、桥实现；遵循 AGENTS.md 的文件头与中文 docstring 约定。
- 新增依赖归入单独的 `desktop` 可选依赖组（`pywebview>=6,<7`、`pystray>=0.19`、`Pillow>=11`、`pyinstaller>=6.10`），不混入默认后端依赖。
- PyInstaller 用 onedir，不用 onefile（启动更快）；窗口模式，无控制台。项目依赖与安装包不包含 Claude Code 本体（P1 已移除 `claude-agent-sdk`）；Claude Code 与 Codex CLI 都由用户在本机安装。
- 打包后 `main.py` 解析的 `ui/dist` 与 `project_root` 不能依赖仓库布局：桌面入口显式指定前端产物目录（`--ui-dir` 或 `ASOMFORGE_UI_DIR`，冻结包内为包内 `ui/dist`）；`ui/dist` 一并打入。
- 构建脚本一条命令：`pnpm --dir ui build` → PyInstaller spec → 输出 `dist/desktop/AsomForge/AsomForge.exe`（具体输出路径可由构建者调整，保持仓库忽略规则）。
- spec、构建脚本与图标入库；构建产物不提交。

## 对文档的影响

- 更新 AGENTS.md、README.md、docs/decisions/technology-direction.md、doc/README.md（桌面数据位置）。
- 术语表新增：桌面应用、桌面桥、数据根目录（已写入 GLOSSARY.md）。
- 新增 [ADR 0008](../../decisions/0008-desktop-delivery.md)（`docs/decisions/0008-desktop-delivery.md`）记录桌面端交付方式：pywebview + PyInstaller、数据根目录、不选 Tauri/Electron 的原因。

## 验证与验收

自动化：

- 后端单元/集成测试：桌面默认数据目录解析、状态文件读写与损坏回退、桌面桥参数与路径白名单校验、开机自启读写（mock 注册表）、单实例锁判定（可注入 fake）。
- 前端测试：桌面桥检测与浏览器模式空实现、文件夹按钮仅在桥可用时出现。
- 现有检查全部通过：pytest、ruff check/format、pnpm test/typecheck/format:check/build。
- 打包冒烟：构建脚本产出目录存在；`AsomForge.exe` 启动后 `/api/health` 可访问。

手动验收（打包后的应用）：

0. 平台检测只识别本机安装的 Claude Code（本机 npm 全局安装），未安装时提示安装或手填路径，无内置回退；安装包内不含 Claude Code 本体。
1. 双击 exe 打开窗口；首次启动创建 `Documents\AsomForge\data`；默认 1280×820，可拉动缩放，重启记住大小与位置；重启后端口（Webhook 地址）保持不变。
2. 登记本地项目：点"选择文件夹"弹出 Windows 现代"选择文件夹"对话框（地址栏、搜索框、"选择文件夹"按钮），选中回填；取消不变；仍可手输。浏览器模式无按钮、手输可用。
3. 实例页"在资源管理器中打开"定位到组织工作树；托盘菜单打开数据根目录；运行详情打开产物目录。
4. 关闭窗口到托盘：运行中任务与定时任务继续；再次双击 exe 聚焦已有窗口。
5. 托盘"退出"后再启动：被中断任务自动恢复一次；无二次确认。
6. 开机自启勾选写入注册表且下次登录静默驻留托盘；取消勾选移除。
7. 应用在后台时新收件箱事项弹系统提示（Windows 10+ 显示为系统通知）；启动时已有事项不弹。点击气泡唤起窗口受平台限制（pystray 气泡点击不回调），不作为验收项。
8. 浏览器模式（dev：vite 5174 + 后端 8001）行为与现在一致。

## 留给构建者的决定

- 桌面桥方法的具体命名与返回结构；状态文件名与字段。
- 托盘与通知库的具体选择及降级路径（已定为 pystray 托盘气泡，见 ADR 0008）。
- 单实例时唤起已有窗口的实现（Win32 找窗口前置或本地控制端点）。
- 依赖组命名、spec 与脚本路径、输出目录名、图标生成方式。
- 打包后 `ui/dist` 与包内资源路径的适配细节。
