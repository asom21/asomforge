# 检查结果类型化设计

<!-- 明确检查结论、详情、事件与内部错误的类型和边界。 -->

日期：2026-11-30。状态：用户通过 grilling 确认并授权实现。

## 已确认约定

1. 固定结果使用 Pydantic 模型，不增加全局 HTTP 响应外壳，保留现有 JSON 字段与普通接口行为。
2. 适配器返回 CheckOutcome(status/code/message/details)，应用层补齐 resource_id/revision/cwd/checked_at 形成 CheckResult；平台已有 PlatformTestResult 继续使用，应用层返回对象而非字典。
3. MCP 详情与模型生成详情分别建模，拒绝未知字段和无效类型；MCP 未声明能力与计数0、模型可选名称/档位/响应预览的省略语义保持。允许模型草稿 resource_id=''、revision=0，配置失败 model_id=''。
4. SSE 的 running 与终态均使用明确类型，输出前校验并统一序列化；覆盖草稿、结果过期、资源删除而未登记的路径。
5. 不保留旧检查记录兼容，不迁移、不自动改写或删除文件。旧详情不符合新类型时读取报校验错误。仅清理检查结果的历史兼容，不删除其他仍有使用场景的配置兼容。
6. 已知认证/网络/协议/超时等业务失败返回正常结果。实现缺陷、结果验证或持久化异常以安全 internal_error 失败终态通知前端；不登记该错误为配置检查记录，日志不回显密钥、输入或外部输出。取消不转成失败，清理继续执行。

## 模块与契约

新增 domain/checks.py，集中定义 CheckOutcome、CheckResult、McpCheckDetails、ModelResponseDetails（适配器预览）、ModelCheckDetails（generation元数据）、EmptyCheckDetails、CheckRunningEvent 和安全内部错误文案。详情使用严格字段，CheckResult不接受仅有响应预览的详情。通用字段仍维持 status passed/limited/failed，code/message 字符串；不增加未经确认的错误码迁移。

现有配置模块导入 CheckResult。应用服务尽早构造和验证最终模型，再进行当前版本登记；record_check接收模型，不再承担输出结果首次验证。SSE共享函数接收终态模型类型与安全失败构造回调，统一验证、序列化、记录安全诊断和清理任务。各路由用自己的资源版本/平台形状构造内部错误，普通HTTP异常格式及204保持。

OpenAPI以 text/event-stream 声明事件体联合类型并注明 data JSON 帧；前端直接从生成结构使用running和终态类型。前端只移除历史检查结果显示分支及适配类型收紧，不改产品布局。

## 验证与边界

测试固定结构/严格详情、0与缺省、草稿0版本、旧文件校验失败且字节不变、异常与无效输出safe internal_error不登记、取消独立、当前版本合并/过期/删除、真实HTTP与进程清理。平台结果不强行迁移到资源检查字段。不调用真实外部模型、不读取用户密钥，不启动或停止其他本地服务。当前文档默认开发端口5174/8001保持。
