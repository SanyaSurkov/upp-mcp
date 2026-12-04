import hashlib
import importlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import upp_mcp.bsl as bsl_module
from upp_mcp.bsl import bsl_config_path, bsl_status, bsl_symbol_db_path
from upp_mcp.source import SourceError


def ready_files(config, platform_version="8.3.24.1000", with_config=True):
    bsl_symbol_db_path(config).write_bytes(b"db")
    sidecar = {
        "generation_id": "g1",
        "db_sha256": hashlib.sha256(b"db").hexdigest(),
        "platform_version": platform_version,
    }
    (config.source_work / "bsl-symbols.json").write_text(json.dumps(sidecar), encoding="utf-8")
    if with_config:
        bsl_config_path(config).parent.mkdir(parents=True, exist_ok=True)
        bsl_config_path(config).write_text('[symbol_source]\nkind = "lite"\n', encoding="utf-8")


def test_build_rejects_generation_switch_and_restores_current_config(tmp_path, monkeypatch):
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000", source_configured=True, bsl_configured=True, bsl_platform_path=tmp_path)
    generation_a = SimpleNamespace(generation_id="A", root=tmp_path / "generations" / "A")
    generation_b = SimpleNamespace(generation_id="B", root=tmp_path / "generations" / "B")
    active = [generation_a]
    seen = []

    async def rebuild(current, generation=None):
        seen.append(generation)
        bsl_symbol_db_path(current).write_bytes(b"db-from-A")
        active[0] = generation_b
        return {"ok": True}

    monkeypatch.setattr(bsl_module, "current_generation", lambda current: active[0])
    monkeypatch.setattr(bsl_module, "_rebuild", rebuild)

    with pytest.raises(SourceError) as error:
        bsl_module.build_bsl_symbol_index(config)

    assert error.value.code == "stale_symbols"
    assert seen == [generation_a]
    assert not (tmp_path / "bsl-symbols.json").exists()
    normal_config = bsl_config_path(config).read_text(encoding="utf-8")
    assert json.dumps(str(generation_b.root / "source")) in normal_config
    assert str(generation_a.root / "source") not in normal_config
    assert "rebuild_symbol_index" not in normal_config


@pytest.mark.parametrize("platform_version", [None, "8.3.27.1989"])
def test_status_rejects_missing_or_wrong_platform_version(tmp_path, monkeypatch, platform_version):
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000", source_configured=True, bsl_configured=True, bsl_platform_path=tmp_path)
    monkeypatch.setattr(
        bsl_module, "current_generation", lambda current: SimpleNamespace(generation_id="g1")
    )
    ready_files(config, platform_version=platform_version)

    status = bsl_status(config)

    assert status["ok"] is False
    assert status["code"] == "stale_symbols"
    assert status["reason"] == "platform_changed"


def test_status_rejects_missing_normal_config(tmp_path, monkeypatch):
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000", source_configured=True, bsl_configured=True, bsl_platform_path=tmp_path)
    monkeypatch.setattr(
        bsl_module, "current_generation", lambda current: SimpleNamespace(generation_id="g1")
    )
    ready_files(config, with_config=False)

    status = bsl_status(config)

    assert status == {"ok": False, "code": "symbols_not_ready", "reason": "config_missing"}


def test_cli_bsl_index_error_is_json_and_preserves_normal_config(tmp_path, monkeypatch, capsys):
    module = importlib.import_module("upp_mcp.source_cli")
    config = SimpleNamespace(source_work=tmp_path, platform_version="8.3.24.1000", source_configured=True, bsl_configured=True, bsl_platform_path=tmp_path)
    monkeypatch.setattr(module.UppConfig, "load", lambda path: config)

    def fail(current):
        bsl_config_path(current).parent.mkdir(parents=True, exist_ok=True)
        bsl_config_path(current).write_text("normal-config", encoding="utf-8")
        raise ValueError("rebuild-failed")

    monkeypatch.setattr(module, "build_bsl_symbol_index", fail)

    assert module.main(["bsl-index"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["ok"] is False
    assert result["code"] == "bsl_index_failed"
    assert "rebuild-failed" in result["error"]
    assert bsl_config_path(config).read_text(encoding="utf-8") == "normal-config"
