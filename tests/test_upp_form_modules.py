from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from upp_mcp.config import UppConfig

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tests" / "ui" / "upp-mcp.yaml"


def make_form(source_root: Path, object_name: str, form_name: str) -> Path:
    path = source_root / "Catalogs" / object_name / "Forms" / form_name / "Ext" / "Form.bin"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"test-container")
    return path


def write_extraction_manifest(source: Path, building: Path, modules) -> None:
    entries = []
    for form, data in modules:
        shadow_relative = form.parent.relative_to(source) / "Form" / "Module.bsl"
        shadow = extended_windows_path(building / "source" / shadow_relative)
        shadow.parent.mkdir(parents=True, exist_ok=True)
        shadow.write_bytes(data)
        entries.append(
            {
                "module_id": "ordinary://" + form.relative_to(source).as_posix() + "#module",
                "source_path": form.relative_to(source).as_posix(),
                "source_size": form.stat().st_size,
                "source_mtime_ns": form.stat().st_mtime_ns,
                "source_sha256": hashlib.sha256(form.read_bytes()).hexdigest(),
                "shadow_path": shadow_relative.as_posix(),
                "container_member": "module",
                "module_sha256": hashlib.sha256(data).hexdigest(),
                "module_bytes": len(data),
                "encoding": "utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8",
                "status": "nonempty" if data.decode("utf-8-sig").strip() else "empty",
                "error": None,
            }
        )
    statuses = [entry["status"] for entry in entries]
    manifest = {
        "schema_version": 1,
        "generation_id": building.name.removeprefix(".building-"),
        "deep_hash_verified": False,
        "ok": True,
        "summary": {
            "forms": len(entries),
            "nonempty": statuses.count("nonempty"),
            "empty": statuses.count("empty"),
            "errors": 0,
            "unique_module_ids": len(entries),
        },
        "entries": entries,
    }
    building.mkdir(parents=True, exist_ok=True)
    (building / "form-modules.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )


def extraction_module():
    return importlib.import_module("upp_mcp.form_extract")


def form_modules():
    return importlib.import_module("upp_mcp.form_modules")


def ordinary_form_data():
    def event(event_id, handler):
        return [
            str(event_id),
            "e1692cc2-605b-4535-84dd-28440238746c",
            ["3", f'"{handler}"', ["0"]],
        ]

    return [[
        "27",
        [],
        ["0"],
        [
            "00000000-0000-0000-0000-000000000000",
            "1",
            ["0", "0", ["0"], "1"],
        ],
        ["2", event(70000, "ПередОткрытием"), event(70001, "ПриОткрытии")],
        [],
    ]]


def test_extracts_nonempty_and_empty_modules_with_provenance(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    projection = tmp_path / "projection"
    first = make_form(source, "A", "First")
    second = make_form(source, "B", "Second")
    module_bytes = b"\xef\xbb\xbf\xd0\x9f\xd1\x80\xd0\xbe\xd1\x86\xd0\xb5\xd0\xb4\xd1\x83\xd1\x80\xd0\xb0"
    payloads = {first: module_bytes, second: b"\xef\xbb\xbf"}

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(payloads[Path(source_path)])

    entries = module.extract_modules(source, projection, container_extract=container_extract)

    assert [entry["status"] for entry in entries] == ["nonempty", "empty"]
    assert entries[0]["module_id"].endswith("Ext/Form.bin#module")
    assert entries[0]["module_sha256"] == hashlib.sha256(module_bytes).hexdigest()
    assert entries[0]["source_sha256"] == hashlib.sha256(b"test-container").hexdigest()
    assert entries[0]["source_size"] == len(b"test-container")
    assert entries[0]["source_mtime_ns"] == first.stat().st_mtime_ns
    assert entries[0]["container_member"] == "module"
    assert entries[1]["module_bytes"] == 3
    assert entries[1]["encoding"] == "utf-8-sig"
    assert not (first.parent / "Form" / "Module.bsl").exists()
    first_shadow = projection / entries[0]["shadow_path"]
    assert first_shadow.read_bytes() == module_bytes


def test_extraction_reports_corrupt_and_missing_member_for_every_form(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    projection = tmp_path / "projection"
    make_form(source, "A", "Corrupt")
    make_form(source, "B", "Missing")
    make_form(source, "C", "Valid")

    def container_extract(source_path, temp_dir, *args):
        form_name = Path(source_path).parent.parent.name
        if form_name == "Corrupt":
            raise ValueError("corrupt container")
        if form_name == "Missing":
            return
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")

    entries = module.extract_modules(source, projection, container_extract=container_extract)

    assert len(entries) == 3
    assert [entry["status"] for entry in entries] == ["error", "error", "nonempty"]
    assert sum(entry["status"] == "error" for entry in entries) == 2
    assert "corrupt container" in entries[0]["error"]
    assert "expected one module member" in entries[1]["error"]
    assert (projection / entries[2]["shadow_path"]).exists()


def test_extraction_rejects_duplicate_module_members(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    make_form(source, "A", "Duplicate")

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"first")
        nested = Path(temp_dir) / "nested"
        nested.mkdir()
        (nested / "module").write_bytes(b"second")

    entries = module.extract_modules(
        source, tmp_path / "projection", container_extract=container_extract
    )

    assert entries[0]["status"] == "error"
    assert "got 2" in entries[0]["error"]


def test_extraction_rejects_invalid_utf8_without_shadow_file(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    make_form(source, "A", "Invalid")

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"\xff\xfe\x00")

    entries = module.extract_modules(
        source, tmp_path / "projection", container_extract=container_extract
    )

    assert entries[0]["status"] == "error"
    assert not (tmp_path / "projection" / entries[0]["shadow_path"]).exists()


def test_run_extraction_uses_sidecar_and_reads_error_manifest(tmp_path, monkeypatch) -> None:
    module = form_modules()
    config = replace(
        UppConfig.load(PROFILE),
        source_dump=tmp_path / "source",
    )
    building = tmp_path / "generations" / ".building-test"
    building.mkdir(parents=True)
    calls = []
    error_manifest = {
        "schema_version": 2,
        "generation_id": "test",
        "events_manifest": "form-events.json",
        "ok": False,
        "summary": {"forms": 1, "nonempty": 0, "empty": 0, "errors": 1},
        "entries": [{"module_id": "ordinary://A/Ext/Form.bin#module", "status": "error"}],
    }

    def run(command, **kwargs):
        calls.append((command, kwargs))
        (building / "form-modules.json").write_text(
            json.dumps(error_manifest), encoding="utf-8"
        )
        (building / "form-events.json").write_text(
            json.dumps({"ok": True, "summary": {"errors": 0}, "entries": []}),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=1, stdout="", stderr="extraction failed")

    monkeypatch.setattr(module.subprocess, "run", run)
    assert importlib.util.find_spec("v8unpack") is None

    result = module.run_extraction(config, building)

    assert calls[0][0][:3] == [sys.executable, "-m", "upp_mcp.form_extract"]
    assert str(config.source_dump) in calls[0][0]
    assert str(building) in calls[0][0]
    assert result["return_code"] == 1
    assert result["ok"] is False
    assert result["summary"]["errors"] == 1
    assert result["entries"] == error_manifest["entries"]
    assert "v8unpack" not in sys.modules


def test_new_building_dir_is_unique_and_nested_under_generations(tmp_path) -> None:
    module = form_modules()

    first = module.new_building_dir(tmp_path)
    second = module.new_building_dir(tmp_path)

    assert first.parent == tmp_path / "generations"
    assert second.parent == first.parent
    assert first.name.startswith(".building-")
    assert second.name.startswith(".building-")
    assert first != second
    assert first.is_dir() and second.is_dir()


def test_cli_extract_reports_literal_building_and_errors(monkeypatch, capsys, tmp_path) -> None:
    module = importlib.import_module("upp_mcp.source_cli")
    building = tmp_path / "generations" / ".building-cli"
    config = SimpleNamespace(source_work=tmp_path, source_configured=True)
    monkeypatch.setattr(module.UppConfig, "load", lambda path: config)
    monkeypatch.setattr(module, "new_building_dir", lambda work: building)
    monkeypatch.setattr(
        module,
        "run_extraction",
        lambda config, path: {"ok": False, "summary": {"errors": 2}, "entries": []},
    )

    assert module.main(["extract"]) == 1
    result = json.loads(capsys.readouterr().out)
    assert result["building_dir"] == str(building)
    assert result["summary"]["errors"] == 2


def test_cli_resume_prints_activated_generation(monkeypatch, capsys, tmp_path) -> None:
    module = importlib.import_module("upp_mcp.source_cli")
    config = SimpleNamespace(source_work=tmp_path, source_configured=True)
    ref = SimpleNamespace(generation_id="generation-1", root=tmp_path / "generation-1")
    calls = []
    store = SimpleNamespace(
        resume=lambda current, generation_id: calls.append((current, generation_id)) or ref
    )
    monkeypatch.setattr(module.UppConfig, "load", lambda path: config)
    monkeypatch.setattr(module, "GenerationStore", lambda work: store)

    assert module.main(["resume", "--generation", "generation-1"]) == 0
    assert calls == [(config, "generation-1")]
    assert json.loads(capsys.readouterr().out) == {
        "ok": True,
        "generation_id": "generation-1",
        "root": str(ref.root),
    }


def test_cli_writes_schema_2_and_event_manifest(tmp_path, monkeypatch) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    source.mkdir()
    (source / "Configuration.xml").write_text(
        '<MetaDataObject xmlns="http://v8.1c.ru/8.3/MDClasses">'
        '<Configuration><Properties><Version>1.3.282.1</Version></Properties></Configuration>'
        '</MetaDataObject>',
        encoding="utf-8",
    )
    building = tmp_path / "generations" / ".building-generation-1"
    entries = [
        {"module_id": "ordinary://A/Ext/Form.bin#module", "status": "nonempty"},
        {"module_id": "ordinary://B/Ext/Form.bin#module", "status": "empty"},
        {"module_id": "ordinary://C/Ext/Form.bin#module", "status": "error"},
    ]
    event_entries = [
        {
            "module_id": entry["module_id"],
            "status": "success",
            "error": None,
            "bindings": [],
            "summary": {
                "event_records": 0,
                "command_actions": 0,
                "resolved": 0,
                "reference_only": 0,
                "unresolved": 0,
                "unsupported_owners": 0,
                "complete": True,
            },
        }
        for entry in entries
    ]
    monkeypatch.setattr(
        module,
        "extract_forms",
        lambda source, projection: (entries, event_entries),
        raising=False,
    )

    assert module.main([
        "--source", str(source), "--building", str(building),
        "--platform-version", "8.3.24.1000",
    ]) == 1
    manifest = json.loads((building / "form-modules.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == 2
    assert manifest["generation_id"] == "generation-1"
    assert manifest["events_manifest"] == "form-events.json"
    assert manifest["configuration"] == "УПП 1.3.282.1"
    assert manifest["platform_version"] == "8.3.24.1000"
    assert manifest["extractor_version"] == "v8unpack 1.2.15"
    assert manifest["gyrfalcon_version"] == "0.1.23"
    assert manifest["deep_hash_verified"] is False
    assert manifest["source_fingerprint"] is None
    assert manifest["inventory_count"] is None
    assert manifest["inventory_hash"] is None
    assert manifest["created_at"].endswith("+00:00")
    assert manifest["summary"] == {
        "forms": 3,
        "nonempty": 1,
        "empty": 1,
        "errors": 1,
        "unique_module_ids": 3,
    }
    assert manifest["entries"] == entries
    assert manifest["ok"] is False

    event_manifest = json.loads((building / "form-events.json").read_text(encoding="utf-8"))
    assert event_manifest["schema_version"] == 1
    assert event_manifest["generation_id"] == "generation-1"
    assert event_manifest["configuration"] == "УПП 1.3.282.1"
    assert event_manifest["mapping_version"] == "3"
    assert event_manifest["mapping_provenance"]["revision"] == "47611847a2c4e0487466f93e054960ee517ec1b3"
    assert event_manifest["summary"]["forms"] == 3
    assert event_manifest["summary"]["errors"] == 0
    assert event_manifest["summary"]["complete"] is True
    assert event_manifest["entries"] == event_entries
    assert event_manifest["ok"] is True


def test_extract_forms_reads_container_once_and_writes_matching_events(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    projection = tmp_path / "projection"
    source_form = make_form(source, "A", "Ordinary")
    source_hash = hashlib.sha256(source_form.read_bytes()).hexdigest()
    calls = []

    def container_extract(source_path, temp_dir, *args):
        calls.append(Path(source_path))
        nested = Path(temp_dir) / "0"
        nested.mkdir()
        (nested / "module").write_bytes(b"\xef\xbb\xbfProcedure")
        (nested / "form").write_bytes(b"form")

    def brace_read(path, name):
        if not (Path(path) / name).is_file():
            raise FileNotFoundError(str(Path(path) / name))
        return ordinary_form_data()

    module_entries, event_entries = module.extract_forms(
        source,
        projection,
        container_extract=container_extract,
        brace_read=brace_read,
    )

    assert calls == [source_form]
    assert module_entries[0]["source_sha256"] == event_entries[0]["source_sha256"] == source_hash
    assert event_entries[0]["module_id"] == module_entries[0]["module_id"]
    assert event_entries[0]["shadow_path"] == module_entries[0]["shadow_path"]
    assert event_entries[0]["container_member"] == "form"
    assert event_entries[0]["form_member_sha256"] == hashlib.sha256(b"form").hexdigest()
    by_handler = {row["handler"]: row for row in event_entries[0]["bindings"]}
    assert by_handler["ПриОткрытии"]["raw_path"] == [0, 4, 2]
    assert by_handler["ПриОткрытии"]["handler_path"] == [0, 4, 2, 2, 1]
    assert by_handler["ПриОткрытии"]["handler_module"] == module_entries[0]["shadow_path"]
    assert event_entries[0]["status"] == "success"
    assert event_entries[0]["summary"]["event_records"] == 2
    assert not (source_form.parent / "Form").exists()
    assert hashlib.sha256(source_form.read_bytes()).hexdigest() == source_hash


def test_extract_modules_legacy_wrapper_needs_only_module(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    make_form(source, "A", "Ordinary")

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")

    entries = module.extract_modules(
        source, tmp_path / "projection", container_extract=container_extract
    )

    assert entries[0]["status"] == "nonempty"


def test_extract_forms_rejects_missing_and_duplicate_form_members(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    make_form(source, "A", "Missing")
    make_form(source, "B", "Duplicate")
    calls = []

    def container_extract(source_path, temp_dir, *args):
        calls.append(Path(source_path))
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")
        if Path(source_path).parent.parent.name == "Duplicate":
            (Path(temp_dir) / "form").write_bytes(b"first")
            nested = Path(temp_dir) / "nested"
            nested.mkdir()
            (nested / "form").write_bytes(b"second")

    module_entries, event_entries = module.extract_forms(
        source,
        tmp_path / "projection",
        container_extract=container_extract,
        brace_read=lambda path, name: ordinary_form_data(),
    )

    assert len(calls) == 2
    assert [entry["status"] for entry in module_entries] == ["nonempty", "nonempty"]
    assert [entry["status"] for entry in event_entries] == ["error", "error"]
    assert "expected one form member, got 0" in event_entries[0]["error"]
    assert "expected one form member, got 2" in event_entries[1]["error"]


def test_extract_forms_rejects_bad_form_encoding(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "source"
    make_form(source, "A", "Ordinary")

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")
        (Path(temp_dir) / "form").write_bytes(b"form")

    def bad_read(path, name):
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid")

    module_entries, event_entries = module.extract_forms(
        source,
        tmp_path / "projection",
        container_extract=container_extract,
        brace_read=bad_read,
    )

    assert module_entries[0]["status"] == "nonempty"
    assert event_entries[0]["status"] == "error"
    assert "invalid" in event_entries[0]["error"]
    assert event_entries[0]["form_member_sha256"] == hashlib.sha256(b"form").hexdigest()


def test_run_extraction_requires_event_manifest_and_combines_ok(tmp_path, monkeypatch) -> None:
    module = form_modules()
    config = replace(UppConfig.load(PROFILE), source_dump=tmp_path / "source")
    building = tmp_path / "generations" / ".building-test"
    building.mkdir(parents=True)
    module_manifest = {
        "schema_version": 2,
        "generation_id": "test",
        "events_manifest": "form-events.json",
        "ok": True,
        "summary": {"forms": 0, "nonempty": 0, "empty": 0, "errors": 0},
        "entries": [],
    }

    def run_without_events(command, **kwargs):
        (building / "form-modules.json").write_text(json.dumps(module_manifest), encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", run_without_events)
    with pytest.raises(RuntimeError, match="form-events.json"):
        module.run_extraction(config, building)

    def run_with_event_error(command, **kwargs):
        run_without_events(command, **kwargs)
        (building / "form-events.json").write_text(
            json.dumps({"ok": False, "summary": {"errors": 1}, "entries": []}),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", run_with_event_error)
    result = module.run_extraction(config, building)

    assert result["return_code"] == 0
    assert result["ok"] is False
    assert result["event_summary"]["errors"] == 1
    assert result["events_manifest"] == "form-events.json"


def test_projection_is_independent_copy_and_preserves_overlay(tmp_path) -> None:
    module = form_modules()
    source = tmp_path / "source"
    source_module = source / "CommonModules" / "A" / "Ext" / "Module.bsl"
    source_module.parent.mkdir(parents=True)
    source_module.write_bytes(b"\xef\xbb\xbfModule")
    source_form = make_form(source, "A", "Ordinary")
    building = tmp_path / "building"
    overlay = building / "source" / source_form.parent.relative_to(source) / "Form" / "Module.bsl"
    write_extraction_manifest(source, building, [(source_form, b"\xef\xbb\xbfExtracted")])
    config = replace(UppConfig.load(PROFILE), source_dump=source)
    source_hash = hashlib.sha256(source_module.read_bytes()).hexdigest()

    result = module.create_projection(config, building)

    projection_module = building / "source" / source_module.relative_to(source)
    assert projection_module.exists()
    assert not projection_module.samefile(source_module)
    assert hashlib.sha256(source_module.read_bytes()).hexdigest() == source_hash
    assert overlay.read_bytes() == b"\xef\xbb\xbfExtracted"
    assert not (building / "source" / source_form.relative_to(source)).exists()
    assert result["deep_hash_verified"] is False
    assert result["inventory_count"] == 2
    assert result["projection_bytes"] == projection_module.stat().st_size + overlay.stat().st_size
    assert module.SOURCE_SUFFIXES == {".bsl", ".xml", ".html", ".htm", ".txt", ".hbk"}


def test_same_size_and_mtime_content_change_changes_fingerprint(tmp_path) -> None:
    module = form_modules()
    source = tmp_path / "source"
    source_module = source / "CommonModules" / "A" / "Ext" / "Module.bsl"
    source_module.parent.mkdir(parents=True)
    source_module.write_bytes(b"AAAA")
    old_stat = source_module.stat()
    before = module.collect_inventory(source)

    source_module.write_bytes(b"BBBB")
    os.utime(source_module, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    after = module.collect_inventory(source)

    assert before["inventory_hash"] == after["inventory_hash"]
    assert before["source_fingerprint"] != after["source_fingerprint"]
    with pytest.raises(module.SourceChanged):
        module.verify_inventory(before, after)


def test_projection_low_disk_is_structured_error(tmp_path, monkeypatch) -> None:
    module = form_modules()
    source = tmp_path / "source"
    source_module = source / "CommonModules" / "A" / "Ext" / "Module.bsl"
    source_module.parent.mkdir(parents=True)
    source_module.write_bytes(b"module")
    building = tmp_path / "building"
    write_extraction_manifest(source, building, [])
    config = replace(UppConfig.load(PROFILE), source_dump=source)
    copied = []
    monkeypatch.setattr(
        module.shutil, "disk_usage", lambda path: SimpleNamespace(free=0)
    )
    monkeypatch.setattr(module.shutil, "copy2", lambda *args: copied.append(args))

    with pytest.raises(module.SourceError) as error:
        module.create_projection(config, building)

    assert error.value.code == "insufficient_disk"
    assert copied == []


def test_projection_rejects_source_overlay_conflict(tmp_path) -> None:
    module = form_modules()
    source = tmp_path / "source"
    relative = Path("Catalogs") / "A" / "Ext" / "Form" / "Module.bsl"
    source_module = source / relative
    source_module.parent.mkdir(parents=True)
    source_module.write_bytes(b"original")
    building = tmp_path / "building"
    overlay = building / "source" / relative
    overlay.parent.mkdir(parents=True)
    overlay.write_bytes(b"derived")
    write_extraction_manifest(source, building, [])
    config = replace(UppConfig.load(PROFILE), source_dump=source)

    with pytest.raises(module.SourceError) as error:
        module.create_projection(config, building)

    assert error.value.code == "source_overlay_conflict"
    assert source_module.read_bytes() == b"original"
    assert overlay.read_bytes() == b"derived"


def test_inventory_rejects_junction(tmp_path, monkeypatch) -> None:
    module = form_modules()
    source = tmp_path / "source"
    source.mkdir()
    monkeypatch.setattr(module.os.path, "isjunction", lambda path: True)

    with pytest.raises(module.SourceError) as error:
        module.collect_inventory(source)

    assert error.value.code == "source_link"


def extended_windows_path(path: Path) -> Path:
    return Path("\\\\?\\" + str(path.resolve())) if os.name == "nt" else path


@pytest.mark.skipif(os.name != "nt", reason="Windows MAX_PATH regression")
def test_extraction_supports_windows_long_projection_paths(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "s"
    make_form(source, "О" * 50, "Ф" * 60)
    projection = tmp_path / "generations" / (".building-" + "x" * 32) / "source"

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")

    entries = module.extract_modules(source, projection, container_extract=container_extract)

    assert entries[0]["status"] == "nonempty"
    output = extended_windows_path(projection / entries[0]["shadow_path"])
    assert output.read_bytes() == b"\xef\xbb\xbfProcedure"


@pytest.mark.skipif(os.name != "nt", reason="Windows MAX_PATH regression")
def test_projection_supports_windows_long_target_paths(tmp_path) -> None:
    module = form_modules()
    source = tmp_path / "s"
    source_form = make_form(source, "О" * 50, "Ф" * 60)
    source_xml = source_form.with_suffix(".xml")
    source_xml.write_text("<xml/>", encoding="utf-8")
    building = tmp_path / "generations" / (".building-" + "x" * 32)
    write_extraction_manifest(source, building, [(source_form, b"\xef\xbb\xbfProcedure")])
    config = replace(UppConfig.load(PROFILE), source_dump=source)

    module.create_projection(config, building)

    target = extended_windows_path(building / "source" / source_xml.relative_to(source))
    assert target.read_text(encoding="utf-8") == "<xml/>"
    assert not target.samefile(source_xml)


@pytest.mark.skipif(os.name != "nt", reason="Windows MAX_PATH regression")
def test_extraction_supports_long_paths_with_form_member(tmp_path) -> None:
    module = extraction_module()
    source = tmp_path / "s"
    make_form(source, "О" * 50, "Ф" * 60)
    projection = tmp_path / "generations" / (".building-" + "x" * 32) / "source"

    def container_extract(source_path, temp_dir, *args):
        (Path(temp_dir) / "module").write_bytes(b"\xef\xbb\xbfProcedure")
        (Path(temp_dir) / "form").write_bytes(b"form")

    module_entries, event_entries = module.extract_forms(
        source,
        projection,
        container_extract=container_extract,
        brace_read=lambda path, name: ordinary_form_data(),
    )

    assert module_entries[0]["status"] == "nonempty"
    assert event_entries[0]["status"] == "success"
    output = extended_windows_path(projection / module_entries[0]["shadow_path"])
    assert output.read_bytes() == b"\xef\xbb\xbfProcedure"
