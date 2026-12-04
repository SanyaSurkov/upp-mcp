import json
import subprocess
import sys

import pytest

from test_config import write_config
from upp_mcp.bsl import bsl_stdio_parameters, render_bsl_config
from upp_mcp.config import UppConfig
from upp_mcp.form_modules import run_extraction
from upp_mcp.source import GenerationRef


def source_config(tmp_path, **overrides):
    values = {
        "source_dump": str(tmp_path / "dump"),
        "source_work": str(tmp_path / "work"),
        "gyrfalcon": str(tmp_path / "gyrfalcon.exe"),
        "bsl_executable": str(tmp_path / "bsl-context.exe"),
        "bsl_platform_path": str(tmp_path / "platform"),
    }
    values.update(overrides)
    return UppConfig.load(write_config(tmp_path, **values))


def test_extraction_uses_packaged_module_and_config_platform(tmp_path, monkeypatch):
    config = source_config(tmp_path)
    building = tmp_path / ".building-test"
    building.mkdir()
    commands = []

    def fake_run(command, **kwargs):
        commands.append(command)
        (building / "form-modules.json").write_text(json.dumps({
            "ok": True, "summary": {"errors": 0}
        }), encoding="utf-8")
        (building / "form-events.json").write_text(json.dumps({
            "ok": True, "summary": {"errors": 0}
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)

    result = run_extraction(config, building)

    command = commands[0]
    assert command[:3] == [sys.executable, "-m", "upp_mcp.form_extract"]
    assert command[command.index("--platform-version") + 1] == config.platform_version
    assert result["ok"] is True


def test_bsl_config_and_executable_come_from_user_config(tmp_path):
    config = source_config(tmp_path)
    generation = GenerationRef(
        generation_id="g1",
        root=tmp_path / "generation",
        source_root=tmp_path / "generation" / "source",
        source_fingerprint="hash",
        manifest_path=tmp_path / "manifest.json",
        index_path=tmp_path / "index.json",
        db_path=tmp_path / "index.db",
    )

    text = render_bsl_config(config, generation.root / "source")
    parameters = bsl_stdio_parameters(config, generation=generation)

    assert json.dumps(str(config.bsl_platform_path)) in text
    assert str(config.bsl_executable) == parameters.command
    assert "1c" + "-lab" not in text


def test_any_parse_error_requires_explicit_review(tmp_path):
    from upp_mcp.form_modules import SourceError
    from upp_mcp.source import _parse_coverage

    with pytest.raises(SourceError) as caught:
        _parse_coverage(tmp_path, 1, "source-hash")
    assert caught.value.code == "parse_review_required"
