# 处理导入预览与同名配置的跳过、替换和另存。
# @author tianjun
from asomforge.configuration.errors import ConfigurationError
from asomforge.configuration.imports.parsing import ImportItem, parse_items
from asomforge.configuration.resources.contracts import Kind
from asomforge.configuration.resources.service import ConfigurationService


class ImportService:
    """处理导入预览、冲突策略和批量保存。"""

    def __init__(self, service: ConfigurationService, size_limit: int):
        """注入配置服务与导入大小限制。"""
        self.service = service
        self.size_limit = size_limit

    def parse(self, kind: Kind, text: str, files: dict[str, bytes]) -> list[ImportItem]:
        """调用解析器生成导入条目。"""
        return parse_items(kind, text, files, self.size_limit, self.service.validate)

    def preview(self, kind: Kind, items: list[ImportItem]) -> dict:
        """检查同名冲突并返回逐条预览。"""
        if not any(item.draft for item in items):
            errors = [item.error for item in items if item.error]
            raise ConfigurationError("；".join(errors) or "没有可导入的条目")
        existing = self.service.repository.list(kind)
        return {
            "items": [
                {
                    "name": item.name,
                    "warnings": item.warnings,
                    "error": item.error,
                    "conflict": next((row.id for row in existing if row.name == item.name), None),
                    "files": list(item.assets or {}),
                }
                for item in items
            ]
        }

    def commit(self, kind: Kind, items: list[ImportItem], policy: str) -> dict:
        """按跳过、替换或另存策略保存导入条目。"""
        if policy not in ("skip", "replace", "copy"):
            raise ConfigurationError("冲突策略必须为 skip、replace 或 copy")
        if not items:
            raise ConfigurationError("没有可导入的条目")
        results = []
        for item in items:
            if item.error:
                results.append({"name": item.name, "status": "failed", "error": item.error})
                continue
            with self.service.repository.transaction():
                existing = self.service.repository.list(kind)
                conflicts = [row for row in existing if row.name == item.name]
                if len(conflicts) > 1 and policy == "replace":
                    results.append(
                        {
                            "name": item.name,
                            "status": "failed",
                            "error": "存在多个同名配置，请先重命名后再替换",
                        }
                    )
                    continue
                previous = conflicts[0] if conflicts else None
                if previous and policy == "skip":
                    results.append({"name": item.name, "status": "skipped", "id": previous.id})
                    continue
                draft = item.draft.model_copy(deep=True)
                if previous and policy == "copy":
                    names = {row.name for row in existing}
                    suffix = 2
                    while f"{item.name} ({suffix})" in names:
                        suffix += 1
                    draft.name = f"{item.name} ({suffix})"
                    previous = None
                draft.revision = previous.revision if previous else None
                try:
                    resource = self.service.save(
                        kind, draft, previous.id if previous else None, item.assets
                    )
                    row = {"name": resource.name, "status": "saved", "id": resource.id}
                    if item.source:
                        try:
                            self.service.repository.preserve_source(resource.id, item.source)
                        except OSError:
                            row["warning"] = "配置已保存，但原始来源副本写入失败"
                    results.append(row)
                except (ConfigurationError, OSError) as error:
                    message = (
                        error.message if isinstance(error, ConfigurationError) else "文件保存失败"
                    )
                    results.append({"name": item.name, "status": "failed", "error": message})
        return {"results": results}
