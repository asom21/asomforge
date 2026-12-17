# 导出后端 OpenAPI 文档，供前端生成接口类型。
# @author tianjun
import json
import tempfile
from pathlib import Path

from asomforge.main import create_app


def main():
    """在临时数据目录中导出 OpenAPI 文档。"""
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        schema = create_app(root, root / "workspace").openapi()
    project_dir = Path(__file__).resolve().parents[2]
    (project_dir / "openapi.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2) + "\n", "utf-8"
    )


if __name__ == "__main__":
    main()
