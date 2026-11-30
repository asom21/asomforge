# 验证平台原生模型摘要只读取允许展示的配置字段。
# @author tianjun
from asomforge.configuration.platforms.contracts import PlatformSettings
from asomforge.runtimes.codex.detect import codex_model_summary, detect_codex
from asomforge.runtimes.codex.smoke import result_from_codex_events
from asomforge.runtimes.harness.detect import detect_harness, harness_model_summary
from asomforge.runtimes.harness.smoke import harness_failure_code, result_from_harness_events


def test_codex_model_summary_reads_selected_provider_and_wire_protocol_without_secrets(tmp_path):
    config = tmp_path / "config.toml"
    config.write_text(
        'model = "gpt-test"\nmodel_provider = "gateway"\n'
        '[model_providers.gateway]\nname = "Local gateway"\nwire_api = "responses"\n'
        'base_url = "https://example.test/v1"\napi_key = "never-display-this"\n',
        encoding="utf-8",
    )

    summary = codex_model_summary(tmp_path)

    assert summary == {"provider": "Local gateway", "model": "gpt-test", "protocol": "responses"}
    assert "never-display-this" not in str(summary)


async def test_codex_detection_returns_manual_install_and_authentication(monkeypatch, tmp_path):
    executable = tmp_path / "codex.exe"
    executable.touch()
    (tmp_path / "config.toml").write_text('model = "model-fixture"\n', encoding="utf-8")

    async def fake_process(arguments, cwd, env):
        return (0, "codex-cli 1.2.3") if arguments[-1] == "--version" else (0, "Logged in")

    monkeypatch.setattr("asomforge.runtimes.codex.detect.run_process", fake_process)
    result = await detect_codex(
        PlatformSettings(
            platform="codex",
            executable_path=str(executable),
            config_dir=str(tmp_path),
        )
    )

    assert result.available
    assert result.authenticated is True
    assert result.version == "1.2.3"
    assert result.model == "model-fixture"


async def test_harness_detection_reads_effective_headless_model_without_auth_values(
    monkeypatch, tmp_path
):
    executable = tmp_path / "dsh.cmd"
    executable.touch()
    default_config = (
        "- id: agent-default-model\n  config:\n    provider: deepseek-official\n"
        "    model: deepseek-flash\n- id: llm-deepseek\n  config:\n"
        "    apiKeyEnv: DEEPSEEK_API_KEY\n"
    )

    async def fake_process(arguments, cwd, env):
        return (0, "0.2.1") if "--version" in arguments else (0, default_config)

    monkeypatch.setattr("asomforge.runtimes.harness.detect.run_process", fake_process)
    result = await detect_harness(
        PlatformSettings(
            platform="deepseek_harness",
            executable_path=str(executable),
            data_dir=str(tmp_path),
        )
    )

    assert result.available
    assert result.profile == "headless"
    assert result.model == "deepseek-flash"
    assert result.provider == "deepseek-official"
    assert "DEEPSEEK_API_KEY" not in str(result)


def test_harness_model_summary_ignores_dynamic_yaml_and_secrets(tmp_path):
    config = tmp_path / "cordis.patch.yml"
    config.write_text(
        """- id: agent-default-model
  config:
    provider: gateway
    model: harness-model
- id: llm-pi-ai
  config:
    providers:
      gateway:
        apiKey: never-display-this
        api: openai-responses
- id: runtime-expression
  config:
    value: !!js process.env.SECRET
""",
        encoding="utf-8",
    )

    summary = harness_model_summary(config)

    assert summary == {
        "provider": "gateway",
        "model": "harness-model",
        "protocol": "openai-responses",
    }
    assert "never-display-this" not in str(summary)
    assert "SECRET" not in str(summary)


def test_codex_smoke_requires_terminal_turn_and_assistant_text():
    result = result_from_codex_events(
        [
            {
                "method": "item/completed",
                "params": {"item": {"type": "agentMessage", "text": "Ready"}},
            },
            {"method": "turn/completed", "params": {"turn": {"status": "completed"}}},
        ]
    )

    assert result == ("passed", "Ready")
    assert result_from_codex_events([]) == ("failed", "")


def test_harness_smoke_requires_final_text_and_successful_exit():
    lines = ['{"type":"text","text":"Ready"}', '{"type":"final","text":"Ready"}']

    assert result_from_harness_events(lines, 0) == ("passed", "Ready")
    assert result_from_harness_events(lines[:-1], 0) == ("failed", "")
    assert result_from_harness_events(lines, 1) == ("failed", "")


def test_harness_authentication_errors_are_classified_without_echoing_provider_output():
    assert harness_failure_code("dsh: MISSING_CREDENTIAL: no API key for provider") == "auth"
    assert harness_failure_code("ACCOUNT_SIGN_IN_REQUIRED") == "auth"
    assert harness_failure_code("MODEL_UNSUPPORTED") == "model"
    assert harness_failure_code("unstructured provider response") == "runtime"
