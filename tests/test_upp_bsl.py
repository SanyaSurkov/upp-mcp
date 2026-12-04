import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import upp_mcp.bsl as bsl_module
from upp_mcp.bsl import (
    bsl_config_path,
    bsl_status,
    bsl_stdio_parameters,
    bsl_symbol_db_path,
    current_generation,
    render_bsl_config,
    symbol_status_is_valid,
)
from upp_mcp.config import UppConfig

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tests" / "ui" / "upp-mcp.yaml"


def test_bsl_config_uses_upp_platform_and_separate_lite_source(tmp_path):
    config = UppConfig.load(PROFILE)
    source = tmp_path / "source"

    text = render_bsl_config(config, source)
    setup_text = render_bsl_config(config, source, maintenance=True)

    assert json.dumps(str(config.bsl_platform_path)) in text
    assert f"log_dir = {json.dumps(str(config.source_work / 'bsl-context' / 'logs'))}" in text
    assert 'platform_cache_path = "platform-index.cache"' in text
    assert 'kind = "lite"' in text
    assert f"root = {json.dumps(str(source))}" in text
    assert f"db_path = {json.dumps(str(bsl_symbol_db_path(config)))}" in text
    assert "rebuild_symbol_index" not in text
    assert "rebuild_symbol_index" in setup_text
    assert bsl_config_path(config) == config.source_work / "bsl-context" / "config.toml"
    assert bsl_symbol_db_path(config) == config.source_work / "bsl-symbols.db"


def test_bsl_maintenance_and_reload_tools_are_hidden():
    config = UppConfig.load(PROFILE)

    text = render_bsl_config(config, ROOT / "source")

    assert "reload_config" not in text
    assert "reconnect_symbol_source" not in text
    assert "rebuild_symbol_index" not in text


def test_bsl_stdio_uses_separate_config_and_sanitized_environment(monkeypatch):
    monkeypatch.setenv("UPP_MCP_TEST_PASSWORD", "do-not-send")
    config = UppConfig.load(PROFILE)
    monkeypatch.setattr(
        "upp_mcp.bsl.write_bsl_config",
        lambda current, maintenance=False, generation=None: bsl_config_path(current),
    )

    parameters = bsl_stdio_parameters(config)

    assert parameters.command == str(config.bsl_executable)
    assert parameters.args == ["--transport", "stdio", "--config", str(bsl_config_path(config))]
    assert "UPP_MCP_TEST_PASSWORD" not in parameters.env


def test_bsl_status_fresh_and_stale(tmp_path, monkeypatch):
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000")
    monkeypatch.setattr(
        bsl_module,
        "current_generation",
        lambda current: SimpleNamespace(generation_id="g1"),
    )
    bsl_symbol_db_path(config).write_bytes(b"db")
    db_sha256 = hashlib.sha256(b"db").hexdigest()
    sidecar = tmp_path / "bsl-symbols.json"
    sidecar.write_text(json.dumps({
        "generation_id": "g1",
        "db_sha256": db_sha256,
        "platform_version": config.platform_version,
    }), encoding="utf-8")
    bsl_config_path(config).parent.mkdir(parents=True)
    bsl_config_path(config).write_text('[symbol_source]\nkind = "lite"\n', encoding="utf-8")

    assert bsl_status(config)["ok"] is True

    sidecar.write_text(json.dumps({
        "generation_id": "old",
        "db_sha256": db_sha256,
        "platform_version": config.platform_version,
    }), encoding="utf-8")
    stale = bsl_status(config)
    assert stale["ok"] is False
    assert stale["code"] == "stale_symbols"


def test_bsl_kind_none_is_degraded_even_with_sidecar(tmp_path, monkeypatch):
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000")
    monkeypatch.setattr(
        bsl_module,
        "current_generation",
        lambda current: SimpleNamespace(generation_id="g1"),
    )
    bsl_symbol_db_path(config).write_bytes(b"db")
    db_sha256 = hashlib.sha256(b"db").hexdigest()
    (tmp_path / "bsl-symbols.json").write_text(
        json.dumps({
            "generation_id": "g1",
            "db_sha256": db_sha256,
            "platform_version": config.platform_version,
        }), encoding="utf-8"
    )
    bsl_config_path(config).parent.mkdir(parents=True)
    bsl_config_path(config).write_text('[symbol_source]\nkind = "none"\n', encoding="utf-8")

    status = bsl_status(config)

    assert status["ok"] is False
    assert status["degraded"] is True
    assert status["code"] == "degraded_symbols"


def test_current_generation_uses_active_upp_pointer(tmp_path, monkeypatch):
    config = UppConfig.load(PROFILE)
    expected = SimpleNamespace(
        generation_id="g1",
        root=tmp_path / "generations" / "g1",
    )
    monkeypatch.setattr(
        bsl_module.GenerationStore, "current", lambda self: expected
    )

    assert current_generation(config) is expected


def test_symbol_health_is_required():
    assert symbol_status_is_valid({"sources": {"upp": {"healthy": True, "thin": False}}}) is True
    assert symbol_status_is_valid({"sources": {"upp": {"healthy": False, "thin": False}}}) is False
    assert symbol_status_is_valid({"sources": {"upp": {"healthy": True, "thin": True}}}) is False
    assert symbol_status_is_valid({"sources": {"upp": {"healthy": True, "symbols_available": False}}}) is False
    assert symbol_status_is_valid({}) is False


def test_rebuild_rejects_degraded_symbols(monkeypatch, tmp_path):
    calls = []

    class Context:
        async def __aenter__(self):
            return None, None

        async def __aexit__(self, *args):
            return None

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def initialize(self):
            return None

        async def call_tool(self, name, arguments):
            calls.append((name, arguments))
            payload = {"ok": True} if name == "rebuild_symbol_index" else {
                "sources": {"upp": {"healthy": True, "thin": True}}
            }
            return SimpleNamespace(structuredContent=payload, content=[], isError=False)

    monkeypatch.setattr(bsl_module, "stdio_client", lambda parameters: Context())
    monkeypatch.setattr(bsl_module, "ClientSession", lambda read, write: Session())
    monkeypatch.setattr(bsl_module, "bsl_stdio_parameters", lambda config, setup, generation=None: None)

    with pytest.raises(ValueError, match="degraded_symbols"):
        asyncio.run(bsl_module._rebuild(
            UppConfig.load(PROFILE), generation=SimpleNamespace(root=tmp_path)
        ))
    assert calls[0] == ("rebuild_symbol_index", {"repo": "default"})
