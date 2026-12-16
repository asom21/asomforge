# 原子保存节点产物文件并读取产物正文。
# @author tianjun
import hashlib
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from asomforge.configuration.errors import ConfigurationError


class ArtifactStore:
    """管理 doc/runs 下的正式产物文件。"""

    def __init__(self, root: Path):
        """保存数据根目录。"""
        self.root = root.resolve()
        self.runs = self.root / "runs"

    def write(self, run_id: str, node_run_id: str, content: str) -> tuple[str, int, str]:
        """原子写入自由文本产物，返回相对路径、大小和校验和。"""
        directory = self.runs / run_id / "artifacts" / node_run_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{uuid4()}.md"
        descriptor, temporary = tempfile.mkstemp(prefix=".artifact-", dir=directory)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as output:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, path)
        finally:
            Path(temporary).unlink(missing_ok=True)
        raw = content.encode("utf-8")
        relative = path.relative_to(self.root).as_posix()
        return relative, len(raw), hashlib.sha256(raw).hexdigest()

    def read(self, relative_path: str) -> str:
        """读取产物正文并阻止越出运行目录的路径。"""
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.runs.resolve()):
            raise ConfigurationError("产物路径不合法", 422)
        return path.read_text("utf-8")
