# 校验交接契约并原子保存节点产物。
# @author tianjun
import hashlib
import json
import os
import tempfile
from pathlib import Path
from uuid import uuid4

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from asomforge.configuration.errors import ConfigurationError
from asomforge.workflow.contracts import HandoffContract


class ArtifactStore:
    """管理 doc/runs 下的正式产物文件。"""

    def __init__(self, root: Path):
        """保存数据根目录。"""
        self.root = root.resolve()
        self.runs = self.root / "runs"

    def validate(self, contract: HandoffContract | None, content: str) -> dict | None:
        """按契约校验文本或 JSON 产物。"""
        if contract is None:
            return None
        if contract.format == "text":
            return contract.model_dump(mode="json")
        try:
            data = json.loads(content)
        except ValueError as error:
            raise ConfigurationError("产物不是合法 JSON，节点执行失败") from error
        if contract.json_schema is not None:
            try:
                Draft202012Validator(contract.json_schema).validate(data)
            except ValidationError as error:
                raise ConfigurationError(f"产物不符合交接契约：{error.message}") from error
        return contract.model_dump(mode="json")

    def write(
        self,
        run_id: str,
        node_run_id: str,
        format: str,
        content: str,
        contract: HandoffContract | None,
    ) -> tuple[str, int, str, dict | None]:
        """校验并原子写入产物，返回相对路径、大小、校验和与契约。"""
        contract_data = self.validate(contract, content)
        suffix = "json" if format == "json" else "md"
        directory = self.runs / run_id / "artifacts" / node_run_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{uuid4()}.{suffix}"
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
        return relative, len(raw), hashlib.sha256(raw).hexdigest(), contract_data

    def read(self, relative_path: str) -> str:
        """读取产物正文。"""
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.runs.resolve()):
            raise ConfigurationError("产物路径不合法", 422)
        return path.read_text("utf-8")
