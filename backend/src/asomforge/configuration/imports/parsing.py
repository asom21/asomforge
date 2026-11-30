# 解析导入来源、校验条目并生成导入项。
# @author tianjun
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from pydantic import ValidationError

from asomforge.configuration.errors import ConfigurationError, validation_message
from asomforge.configuration.imports.skills import skill_packages
from asomforge.configuration.resources.contracts import CONFIG_MODELS, Draft, Kind


@dataclass
class ImportItem:
    """表示一个待预览或提交的导入条目。"""

    name: str
    draft: Draft | None = None
    source: dict = field(default_factory=dict)
    assets: dict[str, bytes] | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def parse_json(text: str):
    """解析 JSON 并把格式错误转为业务错误。"""
    try:
        return json.loads(text)
    except (ValueError, TypeError) as error:
        raise ConfigurationError("JSON 格式错误，请检查引号、逗号和括号") from error


def parse_items(
    kind: Kind,
    text: str,
    files: dict[str, bytes],
    size_limit: int,
    validate: Callable[[Kind, dict], dict],
) -> list[ImportItem]:
    """按类型解析导入来源并校验每个条目。"""
    if kind == "skills" and files:
        return [
            _item(kind, draft, {}, validate, assets)
            for draft, assets in skill_packages(files, size_limit)
        ]
    sources = [(name, value.decode("utf-8-sig")) for name, value in files.items()]
    if text:
        sources.append(("import.json", text))
    if not sources:
        raise ConfigurationError("请选择导入文件或粘贴配置内容")
    items = []
    for filename, content in sources:
        if kind == "prompts" and PurePosixPath(filename).suffix.lower() in (".md", ".txt"):
            items.append(
                _item(
                    kind,
                    {
                        "name": PurePosixPath(filename).stem,
                        "config": {"content": content},
                    },
                    {},
                    validate,
                )
            )
            continue
        source = parse_json(content)
        if kind == "mcp":
            servers = source.get("mcpServers") if isinstance(source, dict) else None
            if not isinstance(servers, dict) or not servers:
                raise ConfigurationError("MCP 导入需要非空的 mcpServers 对象")
            for name, config in servers.items():
                if not isinstance(config, dict):
                    items.append(ImportItem(name, error="MCP 配置必须是对象"))
                    continue
                known = CONFIG_MODELS[kind].model_fields
                unknown = sorted(set(config) - set(known))
                item = _item(
                    kind,
                    {
                        "name": name,
                        "config": {key: value for key, value in config.items() if key in known},
                    },
                    config,
                    validate,
                )
                if unknown:
                    item.warnings.append(
                        "扩展字段仅保留在私有来源文件，不参与连接：" + "、".join(unknown)
                    )
                items.append(item)
        else:
            entries = source.get("resources", [source]) if isinstance(source, dict) else source
            if not isinstance(entries, list):
                raise ConfigurationError("导入内容需要资源对象或 resources 数组")
            for entry in entries:
                if not isinstance(entry, dict):
                    items.append(ImportItem("无效条目", error="资源必须是对象"))
                    continue
                if entry.get("schema_version", 1) != 1 or entry.get("kind", kind) != kind:
                    items.append(
                        ImportItem(
                            entry.get("name", "未命名"),
                            error="资源版本或类型与当前导入分类不匹配",
                        )
                    )
                    continue
                items.append(
                    _item(
                        kind,
                        {
                            key: entry[key]
                            for key in ("name", "description", "config", "enabled")
                            if key in entry
                        },
                        entry,
                        validate,
                    )
                )
    return items


def _item(
    kind: Kind,
    payload: dict,
    source: dict,
    validate: Callable[[Kind, dict], dict],
    assets: dict[str, bytes] | None = None,
) -> ImportItem:
    """构造单个导入项，捕获校验错误。"""
    name = payload.get("name", "未命名")
    try:
        draft = Draft.model_validate(payload)
        if not draft.name.strip():
            raise ConfigurationError("名称不能为空")
        draft.config = validate(kind, draft.config)
        return ImportItem(name, draft, source, assets)
    except (ValidationError, ConfigurationError) as error:
        message = validation_message(error) if isinstance(error, ValidationError) else error.message
        return ImportItem(name, error=message)
