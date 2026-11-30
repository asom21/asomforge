# 读取模型目录并生成候选模型。
# @author tianjun
from asomforge.configuration.models.contracts import (
    ModelConfig,
    ModelConnectionFailure,
    ModelEntry,
)
from asomforge.runtimes.model_http.transport import request_json


def discovery_entries(data: dict) -> list[ModelEntry]:
    """把端点模型列表转换为模型目录条目。"""
    candidates = data.get("data", data.get("models"))
    if isinstance(candidates, dict):
        candidates = [
            {**(value if isinstance(value, dict) else {}), "id": key}
            for key, value in candidates.items()
        ]
    if not isinstance(candidates, list):
        raise ModelConnectionFailure("protocol", "端点不支持标准模型列表发现，可手动配置模型并测试")
    models = []
    seen = set()
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        model_id = candidate.get("id")
        if not isinstance(model_id, str) or not model_id.strip() or model_id.strip() in seen:
            continue
        values = {"id": model_id.strip()}
        name = candidate.get("name", candidate.get("display_name"))
        if isinstance(name, str) and name.strip():
            values["name"] = name
        for field in ("context_window", "max_output_tokens"):
            capacity = candidate.get(field)
            if type(capacity) is int and capacity > 0:
                values[field] = capacity
        if values.get("max_output_tokens", 0) > values.get("context_window", float("inf")):
            values.pop("max_output_tokens", None)
        modalities = candidate.get("input_modalities")
        if isinstance(modalities, list) and modalities:
            valid = list(dict.fromkeys(item for item in modalities if item in ("text", "image")))
            if valid:
                values["input_modalities"] = valid
        models.append(ModelEntry.model_validate(values))
        seen.add(values["id"])
    return models


async def discover_models(config: ModelConfig, timeout: float) -> list[ModelEntry]:
    """读取模型目录并隐藏凭据文本。"""
    models = discovery_entries(await request_json(config, "GET", "models", timeout))
    if not config.api_key:
        return models
    safe_models = []
    for model in models:
        if config.api_key in model.id:
            continue
        if model.name:
            model.name = model.name.replace(config.api_key, "[已隐藏凭据]")
        safe_models.append(model)
    return safe_models
