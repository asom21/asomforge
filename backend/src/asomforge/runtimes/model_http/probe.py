# 将模型发现与生成适配为配置检查探针。
# @author tianjun
from asomforge.configuration.checks.contracts import CheckOutcome
from asomforge.configuration.models.contracts import ModelConfig, ModelEntry
from asomforge.runtimes.model_http import discovery, generation


class HttpModelProbe:
    """把 HTTP 模型发现与生成适配为配置探针。"""

    async def discover(self, config: ModelConfig, timeout: float) -> list[ModelEntry]:
        """调用发现模块读取模型目录。"""
        return await discovery.discover_models(config, timeout)

    async def generate(
        self,
        config: ModelConfig,
        model: ModelEntry,
        reasoning_effort: str | None,
        timeout: float,
    ) -> CheckOutcome:
        """调用生成模块执行文本测试。"""
        return await generation.generate_text(config, model, reasoning_effort, timeout)
