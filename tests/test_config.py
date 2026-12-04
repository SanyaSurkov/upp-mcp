from pathlib import Path

import pytest
import yaml

from upp_mcp.config import UppConfig
from upp_mcp.server import UppMcp, create_mcp


def write_config(tmp_path: Path, **overrides) -> Path:
    data = {
        "base": r"server\infobase",
        "server": True,
        "exe": str(tmp_path / "1cv8.exe"),
        "user": "Test User",
        "password_env": "UPP_MCP_PASSWORD",
        "platform_version": "8.3.24.1000",
        "agent_desktop": str(tmp_path / "agent-desktop.exe"),
        "artifacts": str(tmp_path / "artifacts"),
        "wait": 300,
    }
    data.update(overrides)
    path = tmp_path / "upp-mcp.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def test_generic_absolute_config_without_source_tools(tmp_path):
    config = UppConfig.load(write_config(tmp_path))

    assert config.base == r"server\infobase"
    assert config.server is True
    assert config.exe == tmp_path / "1cv8.exe"
    assert config.user == "Test User"
    assert config.platform_version == "8.3.24.1000"
    assert config.artifacts == tmp_path / "artifacts"
    assert config.source_configured is False


def test_relative_paths_resolve_against_profile_directory(tmp_path):
    path = write_config(
        tmp_path,
        exe="tools/1cv8.exe",
        agent_desktop="tools/agent-desktop.exe",
        artifacts="state",
    )

    config = UppConfig.load(path)

    assert config.exe == tmp_path / "tools" / "1cv8.exe"
    assert config.agent_desktop == tmp_path / "tools" / "agent-desktop.exe"
    assert config.artifacts == tmp_path / "state"


def test_inline_password_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="password"):
        UppConfig.load(write_config(tmp_path, password="x"))


def test_create_mcp_uses_supplied_runtime_without_lab_profile(tmp_path):
    config = UppConfig.load(write_config(tmp_path))
    runtime = UppMcp(config, config.artifacts, desktop=object())

    app = create_mcp(runtime)

    assert app.name == "upp-mcp"


def test_source_tool_reports_not_configured_without_opening_provider(tmp_path):
    config = UppConfig.load(write_config(tmp_path))

    def forbidden_source_factory(_):
        raise AssertionError("SourceProvider must not be created")

    runtime = UppMcp(
        config,
        config.artifacts,
        desktop=object(),
        source_factory=forbidden_source_factory,
    )

    result = runtime.tc_source("status")

    assert result["ok"] is False
    assert result["code"] == "source_not_configured"
