# ADR 0001：配置中心采用模块优先的后端结构

<!-- 记录后端按产品上下文分包并删除旧数据兼容的决策。 -->

- 状态：已采纳；包位置后由 [ADR 0006](./0006-server-ui-app-roots.md) 调整，模块划分保持不变
- 日期：2026-11-30
- 影响范围：Python 包的模块结构、依赖方向、旧数据兼容与相关测试文档

## 背景

配置中心此前按 `api / application / domain / infrastructure / runtimes` 分层组织。该结构在约 2500 行规模内可运行，但同一概念分散在多层：`checks`、`model_connections`、`platforms` 各出现三到四次，查找“模型测试在哪一层”需要在同名文件间跳转。`runtimes/checks.py` 实际承担应用编排，`application/` 直接依赖 `runtimes/` 的具体实现，依赖方向不干净。

项目后续要增加画布定义与运行执行能力，并作为通用架构供他人使用。若继续只在顶层分层，`application/` 和 `domain/` 会继续混装配置、链路、运行与调度用例；执行入口也无法只依赖运行模块。

## 决策

后端改为模块优先：一个业务模块一个文件夹，模块内把契约/类型与行为分开；适配器按生命周期拆分。

```text
asomforge/
├── api/                       # 入站 HTTP/SSE 适配器
├── configuration/             # 配置中心模块
│   ├── resources/             # 配置资源：contracts.py + service.py
│   ├── checks/                # 检查：contracts.py + service.py
│   ├── models/                # 大模型连接：contracts.py + service.py
│   ├── platforms/             # 固定平台设置：contracts.py + service.py
│   ├── imports/               # 导入：parsing.py + skills.py + service.py
│   ├── errors.py              # 跨主题共享错误
│   └── ports.py               # 仓储、设置与检查探针接口
├── infrastructure/            # 文件仓储与平台设置存储
├── runtimes/                  # 出站适配器
│   ├── codex/                 # detect.py + smoke.py
│   ├── harness/               # detect.py + smoke.py + patch.py
│   ├── model_http/            # transport.py + discovery.py + generation.py + probe.py
│   ├── mcp.py                 # 单文件模块保持平铺
│   ├── processes.py
│   ├── prompts.py
│   └── platform_probe.py
├── main.py                    # 组合根
└── worker/                    # 预留执行入口
```

- `configuration/` 不导入 `api/`、`infrastructure/`、`runtimes/` 的具体实现；所需能力通过 `ports.py` 的 `Protocol` 声明。
- `api/` 只做协议输入输出；`infrastructure/` 与 `runtimes/` 实现端口；`main.py` 组装注入。
- 模块有多个文件时使用文件夹；单文件模块不强行建目录。文件按职责命名：`contracts.py`（类型/校验）、`service.py`（用例）、`detect.py`/`smoke.py`（适配器生命周期）、`parsing.py` 等。
- 检查编排从 `runtimes/` 迁入 `configuration/`，运行时只保留协议与进程适配。
- 画布定义、运行执行等后续上下文在实现时新增模块，沿用同一文件夹与契约/行为分离模式，不预建空包。
- 删除旧单模型字段归一化、旧平台资源条目及其前端展示；严格读取校验（旧检查详情不符合新类型时报错且不改写文件）保留。
- 新增依赖方向守卫由代码审查与 Ruff 保证，本轮不引入 import-linter 或额外架构测试。

## 后果

- 正面：同名概念集中到单一模块；契约与行为分离；适配器可替换；后续执行入口只依赖运行模块；文档与目录职责一致。
- 代价：迁移涉及导入路径、测试和文档；模块文件夹增加一层目录。单个文件约 180 行以内且职责单一时不再拆分，避免为拆而拆。
- 外部契约：除已确认删除的旧兼容外，HTTP 路由、SSE 事件与落盘格式保持不变；OpenAPI 与前端生成类型随 `legacy` 字段移除而更新。

## 备选方案

- 保持纯分层：迁移成本最低，但无法阻止跨模块依赖和同名文件继续增加。
- 按功能垂直切片：画布、运行与配置共享 Workflow/Run/Artifact 等领域概念，切片会复制概念或产生共享垃圾袋。
- 完整 DDD 限界上下文或前端 FSD：对当前规模和单用户场景属于过度设计。
