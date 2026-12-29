# AsomForge 桌面应用实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 把 AsomForge 从"两个终端 + 浏览器"变成免安装目录 + `AsomForge.exe` 的本地桌面应用：pywebview 窗口 + 同进程后端 + 托盘常驻 + 单实例 + 原生文件夹选择/资源管理器/系统通知/开机自启，数据默认在 `Documents\AsomForge\data`。

**Architecture:** 新增后端包 `server/src/asomforge/desktop/`：`contracts.py` / `state.py`（状态文件与窗口几何）、`paths.py`（数据目录/前端目录/白名单根）、`singleinstance.py`（命名互斥量 + 前置已有窗口）、`autostart.py`（HKCU Run 注册表）、`backend.py`（端口选择与 uvicorn 后台线程）、`bridge.py`（暴露给页面的 `js_api`）、`tray.py`（pystray 托盘与气泡通知）、`runtime.py`（编排：锁 → 后端 → 窗口 → 托盘 → 退出清理）、`__main__.py`（CLI 入口）。前端新增 `ui/src/desktop.ts`（桥检测与类型化封装），改动 `WorkspaceDialog`（选择文件夹）、`InstancePage`（打开工作树）、`NodeDetailDialog`（打开产物目录）、`App.tsx`（后台新收件箱事项系统通知）。打包用 `desktop/` 目录下的 spec + 构建脚本 + 图标，输出 `dist/desktop/AsomForge/AsomForge.exe`。

**Tech Stack:** Python 3.12、pywebview 6.x（EdgeChromium/WebView2）、pystray、Pillow、PyInstaller onedir、uvicorn、React/TypeScript/Vite。

**Spec:** `docs/superpowers/specs/2026-12-28-desktop-app-design.md`（执行前先读；状态已改为已批准）

## Global Constraints

- 不改领域模型、运行语义、HTTP/SSE 契约；后端只监听 `127.0.0.1`。不打包 Claude Code / Codex CLI。
- 桌面数据根目录默认 `Documents\AsomForge\data`（`--data-dir` / `ASOMFORGE_DATA_DIR` 可覆盖）；开发模式 `python -m asomforge` 默认仍为仓库 `doc/`；默认工作区仍是 `Documents\AsomForge\default-workspace`。
- 桌面状态文件在数据根目录，名为 `desktop-state.json`，字段 `port: int = 0`、`window: WindowBounds | None = None`（`x, y, width, height`，默认 1280×820 居中）、`last_directory: str = ""`；缺失/损坏回退默认值。
- 端口：首次优先 17801，被占则绑定 `127.0.0.1:0` 取系统端口并写入状态文件；后续启动优先复用状态文件端口，被占用时换新并更新。
- 窗口：标题 `AsomForge`；默认 1280×820 居中，最小 1024×680，可自由缩放，记住上次大小与位置；关闭窗口 = 隐藏到托盘继续运行；托盘"退出"才停止，不二次确认；隐藏/自启不弹窗。
- 单实例：再次启动将已有主窗口显示并前置，新进程退出。
- 桥方法（`window.pywebview.api.*`，名称固定）：`select_directory(initial?) -> str | null`、`open_in_explorer(path) -> bool`、`notify(title, body) -> void`、`get_autostart() -> bool`、`set_autostart(enabled) -> bool`。`open_in_explorer` 只允许数据根目录、已登记工作区根目录、组织工作树与产物目录（均落在前两者内）；其他路径返回 False。
- 文件夹选择初值：当前有效路径 → 上次成功选择 → 用户主目录；始终传有效目录（空串会让 pywebview 用无盘符的 `HOMEPATH`）；取消返回 null 且不改状态。
- 开机自启：HKCU `Software\Microsoft\Windows\CurrentVersion\Run` 值名 `AsomForge`；冻结态命令 `"<exe>" --autostart`，开发态 `"<python>" -m asomforge.desktop --autostart`；默认关。
- 通知：pystray 托盘气泡（`icon.notify`，Windows 10+ 显示为系统通知）；点击通知唤起窗口属"平台允许时"行为，pystray 气泡点击不回调时不做额外协议注册（在 ADR 记录该限制）。同一事项运行期间只通知一次；启动时已有事项为基线不补弹；仅应用在后台（`document.hidden || !document.hasFocus()`）且桥存在时调用。
- 前端按钮（选择文件夹 / 在资源管理器中打开 / 打开产物目录）仅在桌面桥存在时显示；浏览器模式不显示、不新增后端弹窗接口。
- 依赖：`pywebview>=6,<7`、`pystray>=0.19`、`Pillow>=11`、`pyinstaller>=6.10` 放入 `server/pyproject.toml` 的 `[project.optional-dependencies] desktop`，不混入默认依赖。安装/运行：`uv sync --project server --extra desktop`。
- 遵循 AGENTS.md：后端文件头两行（一句话职责 + `# @author tianjun`）、类与函数中文 docstring（1–2 句）、测试函数不加 docstring、行宽 100、Ruff；前端 Prettier、文件头一句话中文注释。
- 不执行 git commit（最后统一整理提交与推送由控制器负责）。不要修改与任务无关的文件；不删除既有未提交改动。
- 测试命令：`uv run --project server pytest server/tests -q`（涉及桌面依赖的测试需用 `uv run --project server --extra desktop ...`）；前端 `pnpm --dir ui typecheck|test|format:check|build`。

## Review Focus

1. `select_directory` 初始目录必须总能落到一个存在的目录（当前值无效→上次→主目录），取消不改状态（Task 6）。
2. `open_in_explorer` 拒绝越界路径（`..`、前缀混淆如 `data2`、不存在、文件而非目录）（Task 6）。
3. 状态文件损坏/字段类型错时不能崩溃，回退默认并允许覆盖保存（Task 2）。
4. 端口被占时自动换新端口并写回状态文件；已有健康服务时不得误用（Task 5）。
5. 单实例判定失败（已有实例）时调用前置窗口并正常退出，不启动第二个后端（Task 4、Task 7）。
6. 窗口关闭事件被拦截并隐藏到托盘；真正退出时放行并停止后端线程（Task 7）。
7. 前端桥检测在浏览器模式返回空实现且不抛错；新事项通知只在首次基线之后、后台、且同一事项仅一次（Task 9、Task 10）。

---

### Task 1: 桌面依赖组与入口占位

**Files:**
- Modify: `server/pyproject.toml`
- Create: `server/src/asomforge/desktop/__init__.py`（仅两行文件头）

**Interfaces:**
- Produces：`[project.optional-dependencies] desktop = ["pywebview>=6,<7", "pystray>=0.19", "Pillow>=11", "pyinstaller>=6.10"]`；后续任务的测试与运行用 `uv run --project server --extra desktop ...`。

- [ ] **Step 1: 改 `server/pyproject.toml`**

在 `[project]` 下 `dependencies` 之后加：

```toml
[project.optional-dependencies]
desktop = ["pywebview>=6,<7", "pystray>=0.19", "Pillow>=11", "pyinstaller>=6.10"]
```

- [ ] **Step 2: 更新锁并同步环境**

Run: `uv lock --project server` → `uv sync --project server --extra desktop --locked --link-mode copy`
Expected: 成功；`uv run --project server --extra desktop python -c "import webview, pystray, PIL, PyInstaller; print('ok')"` 输出 `ok`；默认 `uv run --project server python -c "import importlib.util; print(importlib.util.find_spec('webview'))"` 输出 `None`（额外依赖不装进默认同步——若 uv 环境里因 `--extra` 已存在，改为在锁文件里断言 webview 记录存在即可）。

- [ ] **Step 3: 基线验证**

Run: `uv run --project server pytest server/tests -q` → 全部通过（128 项基线）。

---

### Task 2: desktop/contracts.py 与 desktop/state.py

**Files:**
- Create: `server/src/asomforge/desktop/contracts.py`
- Create: `server/src/asomforge/desktop/state.py`
- Test: `server/tests/unit/test_desktop_state.py`

**Interfaces:**
- `contracts.py`：
  - `DEFAULT_WINDOW_WIDTH = 1280`、`DEFAULT_WINDOW_HEIGHT = 820`、`MIN_WINDOW_WIDTH = 1024`、`MIN_WINDOW_HEIGHT = 680`
  - `class WindowBounds(BaseModel)`（`model_config = ConfigDict(extra="forbid")`）：`x: int`、`y: int`、`width: int`、`height: int`
  - `class DesktopState(BaseModel)`（extra forbid）：`port: int = 0`、`window: WindowBounds | None = None`、`last_directory: str = ""`
  - `STATE_FILE_NAME = "desktop-state.json"`
- `state.py`：
  - `class StateStore`：`__init__(self, data_root: Path)`（`self.path = data_root / STATE_FILE_NAME`）、`load(self) -> DesktopState`（缺失、非 JSON、校验失败一律返回 `DesktopState()`）、`save(self, state: DesktopState) -> None`（`atomic_json(self.path, state.model_dump(mode="json"))`）。

- [ ] **Step 1: 写失败测试** `server/tests/unit/test_desktop_state.py`（两行文件头 + `# @author tianjun`）：缺失文件 → 默认；写入含 port/window/last_directory 的 JSON 往返一致；损坏 JSON（`"{not json"`）→ 默认；字段类型错（`{"port": "abc"}`）→ 默认；`save` 后目录自动创建、可再 `load` 回相同值；`window=None` 往返保持 None。
- [ ] **Step 2: 运行失败**：`uv run --project server pytest server/tests/unit/test_desktop_state.py -q` → FAIL（模块不存在）。
- [ ] **Step 3: 实现 contracts.py 与 state.py**。
- [ ] **Step 4: 运行通过**（同上命令）并 `uv run --project server ruff check server/src/asomforge/desktop server/tests/unit/test_desktop_state.py`。

---

### Task 3: desktop/paths.py 与 main.py 的 ui_dir 支持

**Files:**
- Create: `server/src/asomforge/desktop/paths.py`
- Modify: `server/src/asomforge/main.py`（`create_app` 增加 `ui_dir: Path | None = None` 参数与解析）
- Test: `server/tests/unit/test_desktop_paths.py`、在 `server/tests/unit/test_desktop_paths.py` 中测试 create_app 的静态目录选择（用 monkeypatch 临时目录，不真的请求页面）

**Interfaces:**
- `paths.py`：
  - `DEFAULT_PORT = 17801`
  - `def default_data_directory() -> Path`：`documents_directory() / "AsomForge" / "data"`（复用 `asomforge.workspace.service.documents_directory`）
  - `def resolve_data_directory(cli_value: Path | None = None) -> Path`：优先级 `cli_value` → 环境变量 `ASOMFORGE_DATA_DIR`（非空）→ `default_data_directory()`；`expanduser()`，并 `mkdir(parents=True, exist_ok=True)`；返回绝对路径（不强制 resolve 符号链接）。
  - `def resolve_ui_directory(explicit: Path | None = None) -> Path`：`explicit` → 环境变量 `ASOMFORGE_UI_DIR`（非空）→ 冻结态（`getattr(sys, "frozen", False)` 且 `sys._MEIPASS` 存在）返回 `Path(sys._MEIPASS) / "ui" / "dist"` → 开发态返回 `Path(__file__).resolve().parents[4] / "ui" / "dist"`（`paths.py` 位于 `server/src/asomforge/desktop/`，`parents[4]` 为仓库根）。
  - `def allowed_roots(data_root: Path) -> list[Path]`：`[data_root]` 加上 `data_root/workspaces/projects/*.json` 里每个 `root_path`（文件坏/缺字段则跳过）；全部 `expanduser().resolve()`，去重保序。
- `main.py`：`def create_app(data_dir: Path | None = None, workspace_dir: Path | None = None, ui_dir: Path | None = None) -> FastAPI`；静态目录解析顺序：`ui_dir` 参数 → 环境变量 `ASOMFORGE_UI_DIR`（非空）→ 现有 `project_root / "ui" / "dist"`；其余行为不变（`uv` 中 `exclusive` 注意：默认参数兼容既有调用与测试）。

- [ ] **Step 1: 写失败测试** `test_desktop_paths.py`：`resolve_data_directory(None)` 在 monkeypatch `ASOMFORGE_DATA_DIR` 为空且 `default_data_directory` 指向 `tmp_path/"Documents/AsomForge/data"` 时创建并返回该目录；`cli_value` 优先于环境变量；环境变量优先于默认；`resolve_ui_directory(explicit)` 返回 explicit；monkeypatch 环境变量 `ASOMFORGE_UI_DIR` 生效；冻结态（monkeypatch `sys.frozen=True`、`sys._MEIPASS=str(tmp_path)`）返回 `tmp_path/"ui"/"dist"`；`allowed_roots` 读取 `workspaces/projects/a.json` 的 `root_path` 并入列表、坏 JSON 被忽略；`create_app(..., ui_dir=tmp_path/"ui")` 在 `ui/index.html` 存在时 `GET /` 返回 200 且含该文件内容（用 httpx `ASGITransport`/同步 `TestClient` 需 httpx；可只验证 `app` 挂载了 StaticFiles 且 routes 末尾 path 为空——用 `TestClient` 发 `GET /` 200）。
- [ ] **Step 2: 运行失败**：`uv run --project server pytest server/tests/unit/test_desktop_paths.py -q` → FAIL。
- [ ] **Step 3: 实现** `paths.py` 与 `main.py` 改动（`main.py` 原模块头说明同步补充"可显式指定前端产物目录"）。
- [ ] **Step 4: 运行通过**，并跑 `uv run --project server pytest server/tests -q` 确认既有 128 项不受影响。

---

### Task 4: desktop/singleinstance.py 与 desktop/autostart.py

**Files:**
- Create: `server/src/asomforge/desktop/singleinstance.py`
- Create: `server/src/asomforge/desktop/autostart.py`
- Test: `server/tests/unit/test_desktop_system.py`

**Interfaces:**
- `singleinstance.py`：
  - `MUTEX_NAME = "Local\\AsomForge.Desktop.SingleInstance"`、`WINDOW_TITLE = "AsomForge"`、`ERROR_ALREADY_EXISTS = 183`
  - `class InstanceLock`：`__init__(self, name: str = MUTEX_NAME, backend: MutexBackend | None = None)`；`acquire(self) -> bool`（默认后端：Windows 用 `ctypes.windll.kernel32.CreateMutexW(None, False, name)` 并 `GetLastError()`，句柄保存到 `self._handle`；`last_error == ERROR_ALREADY_EXISTS` → False；非 Windows 恒 True）；`release(self) -> None`（`CloseHandle`）。`MutexBackend` 协议：`create_mutex(name) -> int`、`last_error() -> int`、`close_handle(handle) -> None`。
  - `def focus_existing_window(title: str = WINDOW_TITLE, user32=None) -> bool`：枚举顶层窗口（`EnumWindows` 回调），用 `GetWindowTextW` 找标题等于 `title` 的窗口，找到后 `ShowWindow(hwnd, 9)`（SW_RESTORE）与 `SetForegroundWindow(hwnd)`，返回 True；非 Windows 或未找到返回 False。`user32` 可注入 fake（测试提供 `EnumWindows(cb, lparam)`、`GetWindowTextW(hwnd, buf, size)`、`ShowWindow`、`SetForegroundWindow`）。
- `autostart.py`：
  - `RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"`、`VALUE_NAME = "AsomForge"`
  - `def autostart_command(executable: str | None = None, frozen: bool | None = None) -> str`：`frozen` 缺省取 `getattr(sys, "frozen", False)`、`executable` 缺省取 `sys.executable`；冻结态 `f'"{exe}" --autostart'`，开发态 `f'"{exe}" -m asomforge.desktop --autostart'`。
  - `class RegistryBackend` 协议：`read(name) -> str | None`、`write(name, value) -> None`、`delete(name) -> None`；默认实现 `WinRegistry` 延迟导入 `winreg` 读写 `HKCU/RUN_KEY`（非 Windows 读返回 None、写删为空操作）。
  - `def get_autostart(registry: RegistryBackend | None = None) -> bool`（值存在且非空为 True）；`def set_autostart(enabled: bool, command: str | None = None, registry: RegistryBackend | None = None) -> bool`（True → `write(VALUE_NAME, command or autostart_command())`；False → `delete(VALUE_NAME)`；返回 `get_autostart(registry)`）。

- [ ] **Step 1: 写失败测试** `test_desktop_system.py`：
  - fake mutex backend：`last_error` 0 → `acquire()` True 且保存句柄；`last_error` 183 → False；`release()` 调 `close_handle`。
  - fake user32：枚举到标题 `AsomForge` 的窗口 42 → `focus_existing_window` 返回 True 且调用了 `ShowWindow(42, 9)` 与 `SetForegroundWindow(42)`；标题不匹配 → False。
  - `autostart_command(executable="C:/x/AsomForge.exe", frozen=True)` == `"C:/x/AsomForge.exe" --autostart`（带引号）；开发态包含 `-m asomforge.desktop --autostart`。
  - fake registry（dict 支持）：`get_autostart` 空 → False；`set_autostart(True)` → True 且写入值以引号路径开头、含 `--autostart`；`set_autostart(False)` → False 且删除；`read` 抛 `OSError` 时 `get_autostart` 返回 False（不崩溃）。
  - 非 Windows 测试环境（本机是 Windows，可 monkeypatch 模块内平台判断）至少覆盖 `InstanceLock` 注入 backend 的分支。
- [ ] **Step 2: 运行失败**。 [ ] **Step 3: 实现**。 [ ] **Step 4: 通过** + ruff。

---

### Task 5: desktop/backend.py —— 端口选择与 uvicorn 后台线程

**Files:**
- Create: `server/src/asomforge/desktop/backend.py`
- Test: `server/tests/unit/test_desktop_backend.py`（将需要 webview 无关；只用标准库 + uvloop？uvicorn 已装）

**Interfaces:**
- `def bind_listening_socket(port: int, host: str = "127.0.0.1") -> socket.socket`：`AF_INET/SOCK_STREAM`，`SO_REUSEADDR` 不开（Windows 上 `SO_REUSEADDR` 会造成抢占），`bind((host, port))`，`listen(128)`，`setblocking(False)`。
- `def choose_port(preferred: int, host: str = "127.0.0.1") -> tuple[socket.socket, int]`：先试 `bind_listening_socket(preferred)`，`OSError` 则 `bind_listening_socket(0)`；返回 `(sock, sock.getsockname()[1])`。
- `class BackendServer`：
  - `__init__(self, app, sock: socket.socket, port: int)`：保存；`self._server: uvicorn.Server | None = None`；`self._thread: threading.Thread | None = None`。
  - `def start(self) -> None`：启动 daemon 线程跑 `self._run()`；`_run` 中 `config = uvicorn.Config(app, log_level=os.getenv("ASOMFORGE_LOG_LEVEL", "warning"), access_log=False)`；`server = uvicorn.Server(config)`；`server.install_signal_handlers = lambda: None`；`self._server = server`；`server.run(sockets=[self._sock])`。
  - `def wait_ready(self, timeout: float = 30.0, probe=None) -> bool`：轮询 `http://127.0.0.1:{port}/api/health`（`urllib.request.urlopen(..., timeout=1)`，状态 200 即就绪），每 0.1s 一次，超时返回 False；`probe` 可注入（测试用）。
  - `def stop(self, timeout: float = 10.0) -> None`：幂等；`if self._server: self._server.should_exit = True`；`thread.join(timeout)`；若线程仍活着 `sock.close()`。
  - 属性 `running -> bool`（线程活着）。
- `def load_or_save_port(state_store: StateStore, preferred: int = DEFAULT_PORT) -> tuple[socket.socket, int, DesktopState]`：读状态，`preferred_port = state.port or preferred`，`sock, port = choose_port(preferred_port)`；`port != state.port` 时更新并 `save`（返回最新状态）。——放 `backend.py` 便于测试。

- [ ] **Step 1: 写失败测试** `test_desktop_backend.py`：
  - 占用一个端口：先用 `bind_listening_socket(0)` 拿端口 p 并保持监听，`choose_port(p)` 返回的 sock 端口 ≠ p 且能监听；关闭两个 sock。
  - `choose_port(空闲端口)` 返回同一端口。
  - `load_or_save_port`：状态文件 port=0 时保存实际端口；已保存端口被占用时换新并写回；已保存端口空闲时复用不变。
  - 集成：用真实 `create_app(data_dir=tmp_path, ui_dir=tmp_path/"ui")`（建最小 `ui/index.html`）+ `choose_port(0)` + `BackendServer.start()` + `wait_ready(15)` 为 True + `urllib` 取 `/api/health` 含 `"ok"`；`stop()` 后 `running` 为 False。
- [ ] **Step 2: 运行失败**。 [ ] **Step 3: 实现**（注意 uvicorn `serve(sockets=[sock])` 的实参名与版本 API，实测通过为准）。 [ ] **Step 4: 通过** + ruff。

---

### Task 6: desktop/bridge.py —— 桌面桥

**Files:**
- Create: `server/src/asomforge/desktop/bridge.py`
- Test: `server/tests/unit/test_desktop_bridge.py`

**Interfaces:**
- `def resolve_initial_directory(initial: str, last_directory: str, home: Path) -> Path`：`initial` 非空且 `Path(initial).expanduser().is_dir()` → 返回它；否则 `last_directory` 有效目录 → 返回它；否则 `home`。
- `def is_allowed_directory(path: str, roots: Sequence[Path]) -> Path | None`：`Path(path).expanduser()` 存在且是目录；`resolved = candidate.resolve()`；若任一 `root.resolve()` 满足 `resolved == root` 或 `resolved.is_relative_to(root)`（按 `os.path.normcase` 比较路径字符串规避大小写）→ 返回 `resolved`，否则 None。
- `class DesktopBridge`：
  - `__init__(self, *, state_store: StateStore, roots: Callable[[], list[Path]], pick_directory: Callable[[str], str | None], reveal: Callable[[str], bool], notify: Callable[[str, str], None], autostart_get: Callable[[], bool], autostart_set: Callable[[bool], bool])`
  - `def select_directory(self, initial: str = "") -> str | None`：用 `state_store.load()` 的 `last_directory` 与 `Path.home()`；调用 `pick_directory(str(start))`；结果为真且是目录 → 更新状态 `last_directory=result` 并保存 → 返回 `result`；否则返回 None（不改状态）。
  - `def open_in_explorer(self, path: str) -> bool`：`allowed = is_allowed_directory(path, self.roots())`；None → False；否则 `bool(self.reveal(str(allowed)))`。
  - `def notify(self, title: str, body: str) -> None`：调用注入的 `notify`（空 title/body 仍转发，由上层决定文案）。
  - `def get_autostart(self) -> bool` / `def set_autostart(self, enabled: bool) -> bool`：委托注入函数（`set_autostart` 返回其结果）。
- 注意：`notify`/`get_autostart`/`set_autostart` 是 js_api 方法名，构造参数用 `notifier`/`autostart_get`/`autostart_set` 避免遮蔽。

- [ ] **Step 1: 写失败测试**（用 `tmp_path` 构造数据根、工作区根、子目录、越界目录 `data2` 前缀、普通文件、不存在路径）：
  - `resolve_initial_directory`：初值有效 → 初值；初值空/不存在 → 上次有效；都无效 → home。
  - `is_allowed_directory`：数据根内子目录允许；已登记工作区根允许；`..` 逃逸拒绝；前缀混淆目录（`<data_root>2/x`）拒绝；不存在的目录拒绝；文件拒绝。
  - `select_directory`：pick 返回有效目录 → 保存 last_directory 并返回；取消（None/空串/非存在路径）→ 返回 None 且状态文件不改；传入无效 initial 时 pick 收到的初始目录是上次选择（或 home）。
  - `open_in_explorer`：白名单内 → reveal 收到解析后路径并返回 True；越界 → 不调用 reveal 且返回 False。
  - `notify`、`get_autostart`、`set_autostart` 委托正确。
- [ ] **Step 2: 运行失败**。 [ ] **Step 3: 实现**。 [ ] **Step 4: 通过** + ruff。

---

### Task 7: desktop/tray.py、desktop/runtime.py、desktop/__main__.py —— 编排

**Files:**
- Create: `server/src/asomforge/desktop/tray.py`
- Create: `server/src/asomforge/desktop/runtime.py`
- Create: `server/src/asomforge/desktop/__main__.py`
- Test: `server/tests/unit/test_desktop_runtime.py`（只测可纯化的部分：参数解析、`ToggleGate` 防抖、`WindowStateRecorder` 之类；以及用 fakes 验证编排顺序）

**Interfaces:**
- `tray.py`：
  - `class ToggleGate`：`should_toggle(self, now: float | None = None, interval: float = 0.35) -> bool`（`time.monotonic()` 比较，首次通过，间隔内第二次返回 False 防双击连触发）。
  - `class Tray`：`__init__(self, *, icon_path: Path | None, on_toggle: Callable[[], None], on_open_data: Callable[[], None], on_quit: Callable[[], None], autostart_get: Callable[[], bool], autostart_set: Callable[[bool], bool], visible_get: Callable[[], bool])`；`start()` 创建 `pystray.Icon("asomforge", image, "AsomForge", menu=Menu(...))` 并 `run_detached()`（图像加载失败/无 pystray 时 `start()` 成为空操作并记录 warning，不抛异常）；菜单项：动态文案 `MenuItem(lambda item: "隐藏主窗口" if visible_get() else "显示主窗口", on_toggle, default=True)`、`MenuItem("开机自启", lambda: _toggle_autostart(), checked=lambda item: autostart_get())`、`MenuItem("打开数据目录", ...)`、`Menu.SEPARATOR`、`MenuItem("退出", on_quit)`；`notify(title, body)`：`icon.notify(body, title)`（icon 未启动则忽略）；`stop()`：`icon.stop()`。
- `runtime.py`：
  - `@dataclass class DesktopOptions`: `data_dir: Path | None = None`、`workspace_dir: Path | None = None`、`ui_dir: Path | None = None`、`autostart: bool = False`、`preferred_port: int = DEFAULT_PORT`
  - `def parse_args(argv: Sequence[str]) -> DesktopOptions`（`--data-dir`、`--workspace-dir`、`--ui-dir`、`--autostart` 标志；未知参数报错退出）。
  - `def run_desktop(options: DesktopOptions) -> int`：
    1. `data_dir = resolve_data_directory(options.data_dir)`；`ui_dir = resolve_ui_directory(options.ui_dir)`；若 `not (ui_dir / "index.html").is_file()` → 打印错误并返回 1。
    2. `lock = InstanceLock()`；`if not lock.acquire(): focus_existing_window(); return 0`。
    3. `state_store = StateStore(data_dir)`；`sock, port, state = load_or_save_port(state_store, options.preferred_port)`。
    4. `app = create_app(data_dir, options.workspace_dir, ui_dir=ui_dir)`；`backend = BackendServer(app, sock, port)`；`backend.start()`；`if not backend.wait_ready(): backend.stop(); return 1`。
    5. 延迟导入 `webview`；`quitting = threading.Event()`；`window` 先创建：几何 `state.window`（None → 1280×820 居中不传 x/y）；`hidden=options.autostart`；`min_size=(1024, 680)`；`js_api=bridge`；`url=f"http://127.0.0.1:{port}/"`；`title="AsomForge"`。
    6. `bridge` 的注入项：`pick_directory` = 在窗口 UI 线程上调用 `window.create_file_dialog(webview.FileDialog.FOLDER, directory=start)` 并取首个结果（通过 `window.native.Invoke` 编组到 UI 线程，不能直接用则退回直接调用）；`reveal` = `os.startfile(path)` 成功 True；`notifier` = `tray.notify`（延迟引用）；`autostart_get`/`autostart_set` = `autostart.get_autostart/set_autostart`；`roots = lambda: allowed_roots(data_dir)`。
    7. 关闭拦截：`window.events.closing += on_closing`：先保存窗口 bounds 到状态；若 `quitting.is_set()` 返回 True（放行），否则返回 False（取消关闭并 `window.hide()`）——`closing` 处理器返回 False 表示取消，需要 `window.hide()` 移到后台线程或直接调用（winforms hide 用 Invoke 线程安全）。
    8. `show_window()`：`window.show(); window.restore()`；`hide_window()`：`window.hide()`；`toggle_window()`：`ToggleGate` 防抖后按 `window.native.Visible`（或本地 `visible` 标志）切换。
    9. 托盘：`Tray(..., on_toggle=toggle_window, on_open_data=lambda: os.startfile(str(data_dir)), on_quit=quit_app, autostart_get=..., autostart_set=..., visible_get=...)`；`tray.start()`。
    10. `quit_app()`：`quitting.set()`；`tray.stop()`；`window.destroy()`（`backend.stop()` 也可在此调用或等主线程收尾）。
    11. `webview.start(gui="edgechromium", icon=str(icon_path) if icon_path.exists() else None, private_mode=False, storage_path=str(data_dir / "webview"))`（主线程阻塞直到窗口销毁）。
    12. 收尾（主线程）：`tray.stop()`；`backend.stop()`；保存窗口 bounds 到状态；`lock.release()`；返回 0。
  - `def icon_path() -> Path | None`：冻结态 `Path(sys._MEIPASS)/"desktop"/"asomforge.ico"`，开发态 `Path(__file__).resolve().parents[4] / "desktop" / "asomforge.ico"`；存在才返回。
  - `__main__.py`：`import argparse`？用 `parse_args(sys.argv[1:])` → `sys.exit(run_desktop(options))`；保留 `main()` 供 PyInstaller 入口调用，文件头两行。提供 `# 桌面应用入口：解析参数并启动窗口、托盘与同进程后端。`。
  - `runtime.py` 内 `run_desktop` 的测试：把 `webview`、`InstanceLock`、`focus_existing_window`、`BackendServer`、`Tray`、`create_app` 的导入/构造设计为可在测试中 monkeypatch 模块级名字；写 2 个编排测试（fake 模块）：(a) 已有实例 → 调 `focus_existing_window`、不启动 backend、返回 0；(b) 正常路径 → 启动 backend、创建窗口（hidden=autostart 时 True）、绑定 closing 处理器后模拟触发返回 False 且调用 hide，模拟退出后调 `backend.stop()` 且返回 0。
- [ ] Step 1 写测试 → [ ] Step 2 失败 → [ ] Step 3 实现 → [ ] Step 4 通过 + ruff（`uv run --project server --extra desktop pytest server/tests/unit/test_desktop_runtime.py -q`）。真实 GUI 冒烟留到 Task 11。

---

### Task 8: 图标与 PyInstaller 打包

**Files:**
- Create: `desktop/make_icon.py`（Pillow 生成图标，入库脚本）
- Create: `desktop/asomforge.ico`（生成后入库）
- Create: `desktop/asomforge.spec`
- Create: `desktop/build_desktop.py`
- Modify: `.gitignore` 若需要（`dist/` 已忽略，无需改）

**Interfaces:**
- `desktop/make_icon.py`：不依赖外部资源，用 Pillow `Image.new("RGBA")` 画 256×256 深色圆角方块（#1a1a1a）+ 白色 A 形折线（对齐 `ui/public/favicon.svg` 视觉），保存多尺寸 ico（`sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)]`）到 `desktop/asomforge.ico`；`uv run --project server --extra desktop python desktop/make_icon.py` 可复现。
- `desktop/asomforge.spec`：
  - `Analysis(['server/src/asomforge/desktop/__main__.py'], pathex=['server/src'], datas=[('ui/dist', 'ui/dist'), ('desktop/asomforge.ico', 'desktop')], hiddenimports=[uvicorn 子模块: 'uvicorn.logging','uvicorn.loops','uvicorn.loops.auto','uvicorn.loops.asyncio','uvicorn.protocols','uvicorn.protocols.http','uvicorn.protocols.http.auto','uvicorn.protocols.http.h11_impl','uvicorn.protocols.websockets','uvicorn.protocols.websockets.auto','uvicorn.lifespan','uvicorn.lifespan.on','uvicorn.lifespan.off','pystray._win32','webview.platforms.winforms','webview.platforms.edgechromium'], ...)`
  - `EXE(..., name='AsomForge', console=False, icon='desktop/asomforge.ico', exclude_binaries=True)`；`COLLECT(..., name='AsomForge')`；`distpath='dist/desktop'`（spec 内 `DISTPATH`/`workpath` 可用默认 cwd 相对；构建脚本以仓库根为 cwd 运行）。
- `desktop/build_desktop.py`：一条命令：先 `pnpm --dir ui build`（subprocess，失败退出非 0），再 `uv run --project server --extra desktop pyinstaller --noconfirm --clean --distpath dist/desktop --workpath build/desktop desktop/asomforge.spec`（保证 `dist/desktop/AsomForge/AsomForge.exe` 存在，否则非 0）。入库脚本文件头说明职责。
- [ ] Step 1: 生成图标并检查 `desktop/asomforge.ico` 存在（`PIL.Image.open(...).size`）→ [ ] Step 2: 写 spec 与构建脚本 → [ ] Step 3: 运行 `uv run --project server --extra desktop python desktop/build_desktop.py` 成功产出 `dist/desktop/AsomForge/AsomForge.exe`（如缺 hidden import / data 文件，按运行时错误补全后重跑，直至成功启动且 `/api/health` 返回 200——可配合 `--data-dir` 临时目录与 `--autostart` 或后台启动短时探测后结束进程）。

---

### Task 9: 前端 desktop.ts 与 WorkspaceDialog 选择文件夹

**Files:**
- Create: `ui/src/desktop.ts`
- Create: `ui/tests/desktop.test.ts`
- Modify: `ui/src/features/workflows/WorkspaceDialog.tsx`
- Modify: `ui/src/styles/workspace.css` 或 `editor.css`（路径行与按钮样式，按现有 `.wf-field` 风格）

**Interfaces:**
- `desktop.ts`：
  - `export interface DesktopApi { select_directory(initial?: string): Promise<string | null>; open_in_explorer(path: string): Promise<boolean>; notify(title: string, body: string): Promise<void>; get_autostart(): Promise<boolean>; set_autostart(enabled: boolean): Promise<boolean> }`
  - `export function bridgeFrom(host: unknown): DesktopApi | null`：从任意对象（浏览器为 `window`）读 `pywebview.api`，五个方法均为函数才返回 api 对象，否则 null。
  - 模块内响应式存储：订阅 `window.addEventListener('pywebviewready', ...)` 与初始化检查；`export function subscribeDesktop(listener): () => void`、`export function desktopAvailable(): boolean`、`export function useDesktopAvailable(): boolean`（`useSyncExternalStore`）。
  - `export async function selectDirectory(initial: string): Promise<string | null>`：无桥返回 null；有桥调用 `api.select_directory(initial)`，异常返回 null。
  - `export async function openInExplorer(path: string): Promise<boolean>`：无桥返回 false；有桥调用 `api.open_in_explorer(path)`，异常返回 false。
  - `export function artifactDirectory(dataDirectory: string, artifactPath: string): string`：`artifactPath` 为数据根相对 POSIX 路径（如 `runs/r/artifacts/n/file.md`），取父目录并拼到 `dataDirectory` 后（统一用 `/` 连接，去掉尾部斜杠）。
  - `export interface InboxNotice { title: string; body: string }`、`export function buildInboxNotice(item: { kind: string; request_kind?: string | null; workspace_name?: string; workspace_id?: string; node_name: string; run_title: string }): InboxNotice`：标题 `AsomForge · <类型>`（request+permission→等待授权、request→等待回答、review→待确认、limit→已达上限、failed→执行失败）；正文包含工作区名（缺则 id）、节点名与任务标题（如 `工作区：节点名 · run_title` 合理拼接）。
  - `export async function notify(title: string, body: string): Promise<void>`。
  - `export function appInBackground(): boolean`：`typeof document !== 'undefined' && (document.hidden || !document.hasFocus())`；纯函数测试通过注入 fake global（导出 `detectBackground(doc: { hidden: boolean; hasFocus(): boolean }): boolean`）。
- `WorkspaceDialog.tsx`：`项目目录` 字段改为 `<div className="path-input-row"><input ... /><button type="button" className="path-pick-button" onClick={...}><FolderOpen size={15} />选择文件夹</button></div>`；`const desktop = useDesktopAvailable()`；按钮只在 `desktop` 时渲染；点击时 `const picked = await selectDirectory(rootPath); if (picked) setRootPath(picked)`；期间按钮 disabled（`picking` 状态）；输入框仍可手输。
- 测试 `ui/tests/desktop.test.ts`（node:test，无 DOM：构造 fake window/host 对象）：`bridgeFrom` 对完整 fake 返回对象、缺方法/空对象/`pywebview` 非对象返回 null；`artifactDirectory('/data/root', 'runs/r/artifacts/n/a.md') === '/data/root/runs/r/artifacts/n'`；`buildInboxNotice` 各 kind 的标题与正文含工作区/节点/任务；`detectBackground({hidden:true, hasFocus:()=>true})===true`、`{hidden:false, hasFocus:()=>false}===true`、两者都前台为 false；无桥时 `selectDirectory` 返回 null、`openInExplorer` 返回 false（测试时确保 `globalThis.window` 无 pywebview）。
- 注意：node 测试不加载 React 组件（无 DOM）；`desktop.ts` 顶层访问 `window` 必须做 `typeof window !== 'undefined'` 防护。

- [ ] Step 1: 写失败测试 `desktop.test.ts` → `pnpm --dir ui test` 失败 → [ ] Step 2: 实现 desktop.ts 与 WorkspaceDialog + 样式 → [ ] Step 3: `pnpm --dir ui typecheck && pnpm --dir ui test && pnpm --dir ui exec prettier --check src/desktop.ts tests/desktop.test.ts src/features/workflows/WorkspaceDialog.tsx src/styles/*.css`（必要时 prettier --write 对应文件）→ [ ] Step 4: 浏览器模式截图确认无按钮（运行中的开发服务，通过 shot2.mjs 打开并点击"登记本地项目"弹窗验证按钮不存在）。

---

### Task 10: 打开工作树 / 产物目录与收件箱系统通知

**Files:**
- Modify: `ui/src/features/workspaces/InstancePage.tsx`（`instance-worktree-bar` 加"在资源管理器中打开"按钮，仅 `useDesktopAvailable()` 时显示，点击 `void openInExplorer(instance.worktree_path)`）
- Modify: `ui/src/features/runs/NodeDetailDialog.tsx`（产物 tab 顶部加"打开产物目录"按钮，仅桌面桥可用且 `artifacts.length > 0` 时显示；点击先 `api.catalog()` 取 `data_directory`，再 `openInExplorer(artifactDirectory(dataDir, artifacts[0].path))`；用 busy 状态防重复点击）
- Modify: `ui/src/app/App.tsx`（收件箱轮询改为维护 `seenIds`/`notified` 集合：首次成功拉取仅建立基线；之后新 id 若 `desktopAvailable() && appInBackground()` 且未通知 → `void notify(...buildInboxNotice(item))` 并记入 notified；无论前后台都把新 id 记入 seenIds；轮询周期保持 5s，仍更新 `inboxCount`）
- Modify: `ui/src/styles/workspace.css`（`.instance-worktree-bar` 按钮及产物区按钮样式；参考现有小按钮尺寸）
- Test: 复用 `ui/tests/desktop.test.ts` 中纯函数（Task 9 已涵盖）；Task 10 的新增判断逻辑如需纯化可加导出函数 `collectNewInboxIds(seen: Set<string>, items: InboxItem[]): InboxItem[]` 并在 `desktop.test.ts` 或新测试中验证"首次基线不返回新项、之后只返回新 id、重复不返回"。

**Interfaces:**
- `App.tsx` 通知逻辑用 `desktop.ts` 的 `notify`、`appInBackground`、`buildInboxNotice`、`desktopAvailable`；以及 `inboxApi.list()` 返回的 item 含 `kind/request_kind/workspace_name/workspace_id/node_name/run_title/id`。
- "打开产物目录"仅在桌面模式有意义：`openInExplorer` 在浏览器模式返回 false，按钮不渲染。
- [ ] Step 1: 写 `collectNewInboxIds` 测试（先失败）→ [ ] Step 2: 实现三处 UI 改动与 helper → [ ] Step 3: `pnpm --dir ui typecheck && pnpm --dir ui test && pnpm --dir ui exec prettier --check`（改动文件）→ [ ] Step 4: `pnpm --dir ui build` 成功；用 shot2 截取实例/运行详情页确认（无数据时验证按钮不出现/不破坏布局）。

---

### Task 11: 文档与 ADR 0008

**Files:**
- Modify: `docs/superpowers/specs/2026-12-28-desktop-app-design.md`（状态行改"已批准（2026-12-28）"；"新增 ADR 0007 记录桌面端交付方式"改为 ADR 0008）
- Create: `docs/decisions/0008-desktop-delivery.md`
- Modify: `AGENTS.md`（当前阶段与产品边界补充桌面端；模块约定补 `desktop/`；运行形态/验证命令）
- Modify: `README.md`（运行方式：开发模式保留；桌面模式 `uv sync --project server --extra desktop`、`pnpm --dir ui build`、`uv run --project server --extra desktop python -m asomforge.desktop`；打包 `uv run --project server --extra desktop python desktop/build_desktop.py`；输出 `dist/desktop/AsomForge/AsomForge.exe`）
- Modify: `doc/README.md`（桌面数据位置 `Documents\AsomForge\data`）
- Modify: `docs/decisions/technology-direction.md`（桌面交付形态行）
- Modify: `docs/architecture/project-structure.md`（`desktop/` 目录与 `desktop/` 构建目录）
- Modify: `docs/README.md`、`README.md` 项目资料（ADR 0008 链接）
- [ ] Step 1: 按设计文档"对文档的影响"逐项更新；ADR 0008 写明：pywebview 6.x + PyInstaller onedir、单进程（uvicorn 线程 + 主线程 pywebview）、pystray 托盘气泡通知（点击通知不回调的 Windows 限制）、数据根目录与状态文件、不选 Tauri/Electron 的原因、桌面依赖组、单实例互斥量 + 窗口前置、开机自启 HKCU Run 值名 AsomForge。
- [ ] Step 2: 验证：`grep -rn "ADR 0007" docs/superpowers/specs/2026-12-28-desktop-app-design.md` 无旧表述；相对链接目标文件存在。

---

### Task 12: 全量验证、打包与本地运行冒烟

**Files:** 无新增（只读验证 + 运行）

- [ ] **Step 1: 后端**：`uv run --project server --extra desktop pytest server/tests -q` 全通过；`uv run --project server ruff check server/src server/tests`；`uv run --project server ruff format --check server/src server/tests`。
- [ ] **Step 2: 前端**：`pnpm --dir ui typecheck`、`pnpm --dir ui test`、`pnpm --dir ui format:check`、`pnpm --dir ui build` 全通过。
- [ ] **Step 3: 打包**：`uv run --project server --extra desktop python desktop/build_desktop.py` 产出 `dist/desktop/AsomForge/AsomForge.exe`；确认 `dist/desktop/AsomForge` 内无 `claude.exe` / `claude_agent_sdk`（`ls` / 递归搜索为空）。
- [ ] **Step 4: 本地运行冒烟（打包 exe）**：用临时数据目录（`--data-dir <临时目录> --autostart` 启动隐藏窗口，避免打扰）启动 `dist/desktop/AsomForge/AsomForge.exe`；等待若干秒后请求 `http://127.0.0.1:17801/api/health`（或状态文件中端口）得到 200；再启动第二个进程验证单实例直接退出不报错；结束进程（`taskkill /PID <pid> /T /F`）并确认状态文件写入。记录输出与结果。
- [ ] **Step 5: 本地运行冒烟（开发态桌面）**：`uv run --project server --extra desktop python -m asomforge.desktop --data-dir <临时目录>`，观察无 traceback、端口就绪、窗口创建（若当前会话允许截图，用 PowerShell 截图或至少进程/端口/日志确认），然后结束进程。
- [ ] **Step 6: 汇总**：向控制器报告各命令输出与问题。

---

## Self-review 记录

- **Spec 覆盖**：数据目录默认与覆盖→Task 3/7；状态文件→Task 2；端口策略→Task 5；单实例→Task 4/7；托盘与关闭隐藏→Task 7；开机自启→Task 4/7；文件夹选择→Task 6/9；资源管理器（实例页/托盘/产物区）→Task 7/10；系统通知→Task 9/10；桌面桥白名单→Task 6；打包与图标→Task 8；文档与 ADR→Task 11；验证→Task 12。
- **类型一致性**：`DesktopBridge` 方法名与前端 `DesktopApi` 一致；`StateStore`/`DesktopState`/`WindowBounds` 字段一致；`BackendServer`/`choose_port`/`load_or_save_port` 在 Task 5 与 Task 7 一致；`Tray`/`ToggleGate` 在 Task 7 内自洽。
- **Review Focus 测试落点**：1、2→Task 6；3→Task 2；4→Task 5；5→Task 4+7；6→Task 7；7→Task 9+10。
- **Ruling（写在计划内）**：ADR 编号用 0008（0007 已被本地 CLI ADR 占用，spec 原写 0007 需同步改）；通知采用 pystray 气泡而非 winotify（避免 PowerShell/winsdk 依赖），点击气泡唤起窗口属平台允许范围，在 ADR 记录限制。
