# 验证节点 Skill 物化只替换平台暂存内容并保留用户目录。
# @author tianjun
import pytest

from asomforge.adapters.skills import stage_skills
from asomforge.configuration.errors import ConfigurationError


def test_stage_skills_replaces_previous_node_packages(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    assert stage_skills("codex", str(workspace), {"alpha/SKILL.md": b"alpha"}) == ["alpha"]
    assert (workspace / ".agents/skills/alpha/SKILL.md").read_bytes() == b"alpha"

    assert stage_skills("codex", str(workspace), {"beta/SKILL.md": b"beta"}) == ["beta"]
    assert not (workspace / ".agents/skills/alpha").exists()
    assert (workspace / ".agents/skills/beta/SKILL.md").read_bytes() == b"beta"

    user_skill = workspace / ".agents/skills/user-skill/SKILL.md"
    user_skill.parent.mkdir(parents=True)
    user_skill.write_bytes(b"user")
    assert stage_skills("codex", str(workspace), {}) == []
    assert user_skill.read_bytes() == b"user"


def test_stage_skills_rejects_paths_outside_the_workspace(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    with pytest.raises(ConfigurationError):
        stage_skills("codex", str(workspace), {"../escape/SKILL.md": b"bad"})
