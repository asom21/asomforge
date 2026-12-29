# ADR 0008：桌面端交付形态

<!-- 记录以 pywebview + PyInstaller 打包单进程桌面应用、托盘常驻与数据根目录的决策。 -->

- 状态：已采纳
- 日期：2026-12-28
- 影响范围：`desktop/` 桌面外壳模块、仓库根 `desktop/` 打包脚本、后端可选依赖组、启动参数与环境变量、前端桌面桥与原生入口
- 修订：落地[桌面应用设计](../superpowers/specs/2026-12-28-desktop-app-design.md)；不打包 CLI 的来源策略沿用 [ADR 0007](./0007-local-claude-code-cli.md)

## 背景

此前 AsomForge 只有开发态：`python -m asomforge` 默认把数据根目录放在仓库 `doc/`，界面靠浏览器标签页，后端靠终端维持；关闭终端后调度器与运行引擎一起停止，登记本地项目只能手输绝对路径。

目标是让 AsomForge 以桌面应用作为日常入口：双击启动、系统原生窗口、关窗驻留托盘、数据与仓库分离，并在登记项目、打开工作树或产物目录、收件箱通知时提供本机原生能力。浏览器开发模式（Vite 5174 + 后端 8001）原样保留用于开发与调试。不改变领域模型、运行语义、HTTP/SSE 契约与现有页面结构。

## 决策

- **技术路线**：pywebview 6.x（Windows 使用 EdgeChromium/WebView2 后端）承载主窗口，PyInstaller onedir 打包为免安装目录与 `AsomForge.exe`；不使用 onefile（启动更慢）。
- **单进程运行形态**：主线程运行 pywebview（`webview.start()` 必须在主线程）；后台 daemon 线程运行 `uvicorn.Server`，挂载与开发模式相同的 FastAPI 应用，直接传入预先绑定的监听套接字。uvicorn 0.54 已无 `install_signal_handlers` 方法，且非主线程不注册信号处理；退出靠设置 `server.should_exit` 并等待线程结束（lifespan 收尾停止调度器、取消运行中的 CLI 进程）。启动时轮询 `/api/health` 就绪后再创建窗口。
- **窗口与页面**：窗口标题 `AsomForge`，默认 1280×820 居中、最小 1024×680，记住上次位置与尺寸；恢复时由桌面外壳把位置约束到当前虚拟屏幕内（尺寸大于屏幕时固定在屏幕左上角，尺寸不变）。窗口加载 `http://127.0.0.1:<port>/`，与页面同源，现有 origin 校验不需要放宽；前端产物通过 `--ui-dir` / `ASOMFORGE_UI_DIR` 指定，冻结包内位于 `_MEIPASS/ui/dist`。
- **关闭与退出**：关闭窗口只保存位置并隐藏到托盘，运行中任务与定时任务继续；托盘“退出”才停止后端并结束窗口，直接退出不二次确认，沿用现有语义（活动任务标记中断，下次启动自动恢复一次）。
- **托盘**：pystray 托盘图标，默认项单击（含双击）切换主窗口显隐，带 0.35s 防抖门控避免双击反复切换；右键菜单提供显示/隐藏主窗口、开机自启（勾选，默认关）、打开数据目录、退出。
- **系统通知**：使用 pystray 托盘气泡 `icon.notify(body, title)`（pystray 签名为 `notify(message, title=None)`，正文在前、标题在后），Windows 10+ 显示为系统通知。pystray 的 Windows 气泡点击不回调应用，因此“点击通知唤起窗口”只在平台允许时成立，第一版不注册额外通知协议，也不为此引入 toast 库。前端只对新增收件箱事项、应用处于后台（窗口隐藏或未聚焦）且桌面桥存在时通知；启动时已有事项记为基线不补弹，同一事项只弹一次。
- **桌面桥**：pywebview 的 `js_api` 对象暴露固定名称的方法：`select_directory(initial?)`、`open_in_explorer(path)`、`notify(title, body)`、`get_autostart()`、`set_autostart(enabled)`。`open_in_explorer` 只允许数据根目录与已登记工作区根目录内的现有目录，越界返回 `False`；目录选择初值依次取有效当前路径、上次成功选择、用户主目录，取消返回 `null` 且不改变状态。前端 `ui/src/desktop.ts` 统一检测桥是否存在并降级为空实现，相关按钮只在桌面桥可用时渲染。
- **数据根目录**：桌面入口默认使用用户文档目录下的 `Documents\AsomForge\data`（不存在则创建），`--data-dir` 或 `ASOMFORGE_DATA_DIR` 覆盖；布局与 `doc/` 一致。不自动迁移已有 `doc/`。开发模式 `python -m asomforge` 默认仍为仓库 `doc/`；默认工作区仍为 `Documents\AsomForge\default-workspace`。
- **状态文件**：数据根目录下 `desktop-state.json` 保存 `port`、`window`（`x`、`y`、`width`、`height`）与 `last_directory`，原子写入，缺失或损坏时回退默认值。
- **端口策略**：首次启动优先绑定 127.0.0.1 的 17801，被占用则改绑系统分配的空闲端口，实际端口写入状态文件；后续启动优先复用保存的端口，被占用时换新并更新状态文件。监听套接字不启用 `SO_REUSEADDR`，避免 Windows 上多进程抢占同一端口。端口稳定时 Webhook 地址跨重启不变。
- **单实例**：Windows 命名互斥量 `Local\AsomForge.Desktop.SingleInstance`；已有实例时枚举顶层窗口，找到标题为 `AsomForge` 的窗口并 `ShowWindow(SW_RESTORE)` + `SetForegroundWindow` 前置，新进程随即退出。
- **开机自启**：写当前用户 `HKCU\Software\Microsoft\Windows\CurrentVersion\Run` 下的值 `AsomForge`，默认关闭；冻结态命令为 `"<exe>" --autostart`，开发态为 `"<python>" -m asomforge.desktop --autostart`；`--autostart` 启动时隐藏主窗口，直接驻留托盘。
- **依赖分组**：桌面依赖放在 `server/pyproject.toml` 的可选依赖组 `desktop = ["pywebview>=6,<7", "pystray>=0.19", "Pillow>=11", "pyinstaller>=6.10"]`，不混入默认后端依赖，用 `uv sync --project server --extra desktop` 安装。项目依赖与安装包不包含 Claude Code 与 Codex CLI，二者只检测并使用用户本机安装的 CLI。
- **打包与构建**：仓库根 `desktop/` 存放打包材料：`make_icon.py` 用 Pillow 由 favicon 图案生成多尺寸 `asomforge.ico`；`asomforge.spec` 为 PyInstaller onedir 配置，窗口模式无控制台，打入 `ui/dist` 与图标，并显式声明 uvicorn、pystray、pywebview 的动态导入；`build_desktop.py` 一条命令先执行 `pnpm --dir ui build` 再调用 PyInstaller，输出 `dist/desktop/AsomForge/AsomForge.exe`；`rthook_stdio.py` 运行时钩子在无控制台模式下把为 `None` 的 `sys.stdout`/`sys.stderr` 接到空设备，避免 uvicorn 等库调用 `isatty` 或写流时崩溃。构建产物 `dist/`、`build/` 不提交。
- **交付边界**：不签名、不做安装器与自动更新；后端仍只监听 127.0.0.1；平台设置的可执行文件路径不增加原生选择按钮。

## 后果

- 正面：单 Python 进程同时承担窗口、托盘与后端，无需额外运行时；窗口使用系统 WebView2，前端与 HTTP/SSE 契约零改动，浏览器开发模式与桌面模式共用同一套页面；数据默认与源码仓库分离；打包可复现，安装包不携带 Claude Code 本体。
- 代价：pywebview、pystray 与 WebView2 的行为受 Windows 版本约束；托盘气泡点击不回调，无法通过点击通知直接唤起窗口；桌面外壳需要少量 Win32 互操作（命名互斥量、窗口枚举前置、注册表读写），已通过可注入后端与单元测试覆盖；打包需维护隐藏导入清单与运行时钩子，依赖升级时需回归打包冒烟。
- 排查：桌面运行时错误写入 `<数据根>/logs/desktop.log`（数据根不可用时退回 `%LOCALAPPDATA%/AsomForge/desktop.log`）；缺少前端产物、后端未就绪或启动异常等致命错误在记录日志后弹出系统原生错误对话框（附日志路径）；图标、托盘/通知失败均记录警告而不中断主流程；状态文件损坏时回退默认值。
- 外部契约：HTTP 接口、运行记录结构、配置中心目录布局与领域模型不变；新增启动参数 `--data-dir`、`--workspace-dir`、`--ui-dir`、`--autostart` 与环境变量 `ASOMFORGE_UI_DIR`。

## 备选方案

- **Tauri v2 + Python sidecar**：插件齐全、体积更小，但需要 Rust 工具链、sidecar 生命周期编排（PID、退出清理、origin 白名单）与三步构建；当前没有自动更新或分发需求，等出现时再考虑换壳，HTTP 契约不变，未采用。
- **Electron + Python sidecar**：原生 API 成熟，但多一个 Node 运行时、体积增加约 100MB，且不需要它的环境编排能力，未采用。
- **PyInstaller onefile**：单文件分发但每次启动需解压到临时目录，启动更慢，未采用；改用 onedir。
- **winotify 等 toast 库做通知**：依赖 PowerShell 通知模板，且点击回调同样不能可靠跨平台；统一用 pystray 托盘气泡，少一个依赖，未采用。
- **纯浏览器 + 后端弹系统对话框**：只解决文件夹选择，不解决常驻、窗口、托盘与数据独立，未采用。

## 验证范围

- 自动测试：`server/tests/unit/test_desktop_{state,paths,system,backend,bridge,runtime}.py` 覆盖默认数据目录解析、状态文件读写与损坏回退、端口选择与复用、后端线程启停、桌面桥参数与路径白名单、开机自启读写（替身注册表）、单实例锁与窗口前置判定（替身后端）以及启动参数解析；`ui/tests/desktop.test.ts` 覆盖桥检测与浏览器模式降级、通知文案与去重、后台判定。
- 打包冒烟：`desktop/build_desktop.py` 产出 `dist/desktop/AsomForge/AsomForge.exe`，启动后 `/api/health` 可访问。
- 手动验收：打包后的应用覆盖窗口尺寸与位置记忆、端口跨重启稳定、文件夹选择、资源管理器打开、关闭到托盘继续运行、二次启动聚焦已有窗口、托盘退出后自动恢复、开机自启读写、后台通知与浏览器模式兼容，清单见设计文档“验证与验收”。
