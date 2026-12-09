# 定义配置目录和导入结果的 HTTP 响应结构。
# @author tianjun
from typing import Literal

from pydantic import BaseModel

from asomforge.configuration.resources.contracts import Kind


class Catalog(BaseModel):
    """描述配置目录、资源计数和固定平台。"""

    data_directory: str
    counts: dict[Kind, int]
    platforms: list[str]


class ImportPreviewItem(BaseModel):
    """描述单个导入条的预览结果。"""

    name: str
    warnings: list[str]
    error: str | None = None
    conflict: str | None = None
    files: list[str]


class ImportPreview(BaseModel):
    """包装导入预览条目列表。"""

    items: list[ImportPreviewItem]


class ImportOutcome(BaseModel):
    """描述单条导入的保存、跳过或失败结果。"""

    name: str
    status: Literal["saved", "skipped", "failed"]
    id: str | None = None
    error: str | None = None
    warning: str | None = None


class ImportResults(BaseModel):
    """包装批量导入结果。"""

    results: list[ImportOutcome]
