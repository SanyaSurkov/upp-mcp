from __future__ import annotations

import copy
import hashlib
import importlib
import json
import os
from dataclasses import replace
from pathlib import Path
from stat import S_ISREG
from types import SimpleNamespace

import pytest

from upp_mcp.config import UppConfig

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tests" / "ui" / "upp-mcp.yaml"


def source_module():
    return importlib.import_module("upp_mcp.source")


def make_config(tmp_path: Path) -> UppConfig:
    source = tmp_path / "dump"
    source_module = source / "CommonModules" / "A" / "Ext" / "Module.bsl"
    source_module.parent.mkdir(parents=True)
    source_module.write_bytes(b"module")
    form = source / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    form.parent.mkdir(parents=True)
    form.write_bytes(b"container")
    work = tmp_path / "work"
    return replace(
        UppConfig.load(PROFILE),
        source_dump=source,
        source_work=work,
        gyrfalcon=tmp_path / "tools" / "gyrfalcon.exe",
    )


def make_building(module, store, config):
    building = store.begin()
    source_form = config.source_dump / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    entry = {
        "module_id": "ordinary://Catalogs/A/Forms/F/Ext/Form.bin#module",
        "source_path": "Catalogs/A/Forms/F/Ext/Form.bin",
        "source_size": source_form.stat().st_size,
        "source_mtime_ns": source_form.stat().st_mtime_ns,
        "source_sha256": hashlib.sha256(source_form.read_bytes()).hexdigest(),
        "shadow_path": "Catalogs/A/Forms/F/Ext/Form/Module.bsl",
        "container_member": "module",
        "module_sha256": hashlib.sha256(b"module").hexdigest(),
        "module_bytes": 6,
        "encoding": "utf-8",
        "status": "nonempty",
        "error": None,
    }
    shadow = building / "source" / entry["shadow_path"]
    shadow.parent.mkdir(parents=True, exist_ok=True)
    shadow.write_bytes(b"module")
    manifest = {
        "schema_version": 1,
        "generation_id": building.name.removeprefix(".building-"),
        "created_at": "2026-11-10T00:00:00+00:00",
        "configuration": "УПП 1.3.280.2",
        "platform_version": "8.3.24.1758",
        "extractor_version": "v8unpack 1.2.15",
        "gyrfalcon_version": "0.1.23",
        "source_fingerprint": None,
        "inventory_count": None,
        "inventory_hash": None,
        "deep_hash_verified": False,
        "ok": True,
        "summary": {
            "forms": 1,
            "nonempty": 1,
            "empty": 0,
            "errors": 0,
            "unique_module_ids": 1,
        },
        "entries": [entry],
    }
    path = building / "form-modules.json"
    path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return building, path


def fake_gyrfalcon(module, monkeypatch, scan_errors=0):
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        if command[1] == "scan":
            return SimpleNamespace(
                returncode=0,
                stdout=f"с ошибками разбора: {scan_errors}",
                stderr="",
            )
        output = Path(command[command.index("--out") + 1])
        output.write_bytes(b"test-index")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)
    return calls


def activate(module, config, monkeypatch):
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch)
    building, _ = make_building(module, store, config)
    ref = store.build(config, building)
    return store, ref


def upgrade_building_to_schema_2(building, manifest_path):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    module_entry = manifest["entries"][0]
    summary = {
        "forms": 1,
        "errors": 0,
        "event_records": 2,
        "command_actions": 0,
        "resolved": 1,
        "reference_only": 1,
        "unresolved": 0,
        "unsupported_owners": 0,
        "complete": False,
    }
    bindings = [
        {
            "binding_id": module_entry["module_id"] + "#0/4/1",
            "binding_kind": "form_event",
            "owner_kind": "form",
            "owner_type": "Form",
            "owner_id": None,
            "owner_name": None,
            "owner_path": [0],
            "event_id": 70000,
            "action_guid": "e1692cc2-605b-4535-84dd-28440238746c",
            "raw_path": [0, 4, 1],
            "event_name": "BeforeOpen",
            "event_name_ru": "ПередОткрытием",
            "name_resolution": "verified_upp_8_3_24",
            "candidate_names": [],
            "handler": "ПередОткрытием",
            "handler_raw": '"ПередОткрытием"',
            "handler_path": [0, 4, 1, 2, 1],
            "handler_extraction": "extracted",
            "handler_resolution": "not_checked",
            "handler_module": module_entry["shadow_path"],
            "mapping_id": "form:common:70000",
            "mapping_evidence": {"evidence": "verified_upp_8_3_24"},
        },
        {
            "binding_id": module_entry["module_id"] + "#0/4/2",
            "binding_kind": "form_event",
            "owner_kind": "form",
            "owner_type": "Form",
            "owner_id": None,
            "owner_name": None,
            "owner_path": [0],
            "event_id": 70001,
            "action_guid": "e1692cc2-605b-4535-84dd-28440238746c",
            "raw_path": [0, 4, 2],
            "event_name": "OnOpen",
            "event_name_ru": "ПриОткрытии",
            "name_resolution": "reference_only",
            "candidate_names": [],
            "handler": "ПриОткрытии",
            "handler_raw": '"ПриОткрытии"',
            "handler_path": [0, 4, 2, 2, 1],
            "handler_extraction": "extracted",
            "handler_resolution": "not_checked",
            "handler_module": module_entry["shadow_path"],
            "mapping_id": "form:common:70001",
            "mapping_evidence": {"evidence": "reference_only"},
        },
    ]
    event_entry = {
        "module_id": module_entry["module_id"],
        "source_path": module_entry["source_path"],
        "source_sha256": module_entry["source_sha256"],
        "shadow_path": module_entry["shadow_path"],
        "container_member": "form",
        "form_member_sha256": hashlib.sha256(b"form").hexdigest(),
        "status": "success",
        "error": None,
        "form_version": 27,
        "form_extension": "none",
        "form_extension_guid": "00000000-0000-0000-0000-000000000000",
        "bindings": bindings,
        "summary": summary,
    }
    event_manifest = {
        "schema_version": 1,
        "generation_id": manifest["generation_id"],
        "mapping_version": "3",
        "mapping_provenance": {
            "revision": "47611847a2c4e0487466f93e054960ee517ec1b3"
        },
        "ok": True,
        "summary": summary,
        "entries": [event_entry],
    }
    event_path = building / "form-events.json"
    event_path.write_text(json.dumps(event_manifest, ensure_ascii=False), encoding="utf-8")
    manifest.update(
        schema_version=2,
        events_manifest="form-events.json",
        event_summary=summary,
        ok=True,
    )
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return event_path


def activate_schema_2(module, config, monkeypatch):
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    upgrade_building_to_schema_2(building, manifest_path)
    ref = store.build(config, building)
    return store, ref


def test_failed_second_inventory_keeps_previous_current(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    original = module.collect_inventory

    def changed_inventory(source_root):
        result = original(source_root)
        result["source_fingerprint"] = "changed-after-build"
        return result

    monkeypatch.setattr(module, "collect_inventory", changed_inventory)

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id
    assert old_ref.db_path.read_bytes() == b"test-index"
    pointer = json.loads((config.source_work / "current.json").read_text(encoding="utf-8"))
    assert pointer["generation_id"] == old_ref.generation_id


def persist_projection_fixture(module, config, building):
    projection = module.create_projection(config, building)
    projection_state = module.collect_inventory(building / "source")
    (building / ".projection.json").write_text(
        json.dumps({**projection, "projection_state": projection_state}),
        encoding="utf-8",
    )


def test_resume_finished_db_skips_rebuild_and_switches_current_only_after_validation(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    persist_projection_fixture(module, config, building)
    generation_id = building.name.removeprefix(".building-")
    final_root = config.source_work / "generations" / generation_id
    building.rename(final_root)
    (final_root / "gyrfalcon.db").write_bytes(b"resumed-index")
    calls = fake_gyrfalcon(module, monkeypatch)

    ref = store.resume(config, generation_id)

    assert store.current().generation_id == ref.generation_id == generation_id
    assert old_ref.db_path.read_bytes() == b"test-index"
    assert ref.db_path.read_bytes() == b"resumed-index"
    assert [command[1] for command in calls] == ["scan"]
    assert (final_root / "index.json").is_file()


def test_resume_rejects_same_metadata_source_drift_before_scan(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    persist_projection_fixture(module, config, building)
    generation_id = building.name.removeprefix(".building-")
    final_root = config.source_work / "generations" / generation_id
    building.rename(final_root)
    (final_root / "gyrfalcon.db").write_bytes(b"resumed-index")
    source_form = config.source_dump / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    old_stat = source_form.stat()
    source_form.write_bytes(b"contain3r")
    os.utime(source_form, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
    calls = fake_gyrfalcon(module, monkeypatch)

    with pytest.raises(module.SourceChanged):
        store.resume(config, generation_id)

    assert calls == []
    assert store.current().generation_id == old_ref.generation_id
    assert not (final_root / "index.json").exists()


def test_reader_pins_generation_across_atomic_switch(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)

    new_ref = store.build(config, building)

    assert store.current().generation_id == new_ref.generation_id
    assert old_ref.db_path.exists() and old_ref.manifest_path.exists()
    assert old_ref.generation_id != new_ref.generation_id
    pointer = json.loads((config.source_work / "current.json").read_text(encoding="utf-8"))
    assert set(pointer) == {"schema_version", "generation_id", "activated_at"}
    assert pointer["generation_id"] == new_ref.generation_id


@pytest.mark.parametrize("field", ["generation_id", "source_fingerprint"])
def test_mixed_generation_or_fingerprint_is_not_ready(tmp_path, monkeypatch, field) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, ref = activate(module, config, monkeypatch)
    index = json.loads(ref.index_path.read_text(encoding="utf-8"))
    index[field] = "mixed-value"
    ref.index_path.write_text(json.dumps(index), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.current()

    assert error.value.code == "source_not_ready"


def test_failed_build_does_not_delete_previous_generation(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)

    def fail(command, **kwargs):
        raise module.subprocess.CalledProcessError(1, command)

    monkeypatch.setattr(module.subprocess, "run", fail)

    with pytest.raises(module.subprocess.CalledProcessError):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id
    assert old_ref.db_path.read_bytes() == b"test-index"


@pytest.mark.parametrize("problem", ["errors", "duplicate"])
def test_partial_or_duplicate_manifest_cannot_activate(tmp_path, monkeypatch, problem) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if problem == "errors":
        manifest["ok"] = False
        manifest["summary"]["errors"] = 1
    else:
        manifest["entries"].append(dict(manifest["entries"][0]))
        manifest["summary"].update(forms=2, nonempty=2, unique_module_ids=1)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert calls == []
    assert not (config.source_work / "current.json").exists()


def test_schema_2_status_reports_partial_event_coverage(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)

    store, ref = activate_schema_2(module, config, monkeypatch)
    status = store.status(config)
    index = json.loads(ref.index_path.read_text(encoding="utf-8"))

    assert ref.events_path.name == "form-events.json"
    assert store.get(ref.generation_id).generation_id == ref.generation_id
    assert status["event_coverage"] == "partial"
    assert status["event_coverage_details"]["event_records"] == 2
    assert status["event_coverage_details"]["reference_only"] == 1
    assert status["event_coverage_details"]["complete"] is False
    assert index["schema_version"] == 2
    assert index["events_manifest_sha256"] == hashlib.sha256(ref.events_path.read_bytes()).hexdigest()


@pytest.mark.parametrize("version", [19, 20, 23, 25, 26])
def test_schema_2_accepts_supported_legacy_versions(tmp_path, monkeypatch, version) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["entries"][0]["form_version"] = version
    events["entries"][0]["summary"].update(resolved=0, reference_only=2, complete=False)
    events["summary"].update(resolved=0, reference_only=2, complete=False)
    for binding in events["entries"][0]["bindings"]:
        binding["name_resolution"] = "reference_only"
        binding["mapping_evidence"]["evidence"] = "reference_only"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["event_summary"] = events["summary"]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    ref = store.build(config, building)

    assert ref.events_path.is_file()
    assert store.status(config)["event_coverage"] == "partial"
    assert store.status(config)["event_coverage_details"]["reference_only"] == 2


def test_event_manifest_counters_must_match_bindings(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["summary"]["event_records"] = 999
    events["entries"][0]["summary"]["event_records"] = 999
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["event_summary"] = events["summary"]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert "event_records" in str(error.value)
    assert calls == []


def test_event_manifest_rejects_invalid_binding_identity(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["entries"][0]["bindings"][0]["binding_id"] = "wrong"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert calls == []


def test_schema_1_remains_not_covered(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, ref = activate(module, config, monkeypatch)

    assert store.current().events_path is None
    assert store.status(config)["event_coverage"] == "not_covered"
    assert "event_coverage_details" not in store.status(config)


@pytest.mark.parametrize(
    "problem", ["missing", "duplicate", "source_hash", "generation", "mapping", "event_error"]
)
def test_invalid_schema_2_never_activates_or_calls_gyrfalcon(tmp_path, monkeypatch, problem) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    calls = fake_gyrfalcon(module, monkeypatch)
    events = json.loads(event_path.read_text(encoding="utf-8")) if problem != "missing" else None

    if problem == "missing":
        event_path.unlink()
    elif problem == "duplicate":
        events["entries"][0]["bindings"].append(dict(events["entries"][0]["bindings"][0]))
    elif problem == "source_hash":
        events["entries"][0]["source_sha256"] = "drift"
    elif problem == "generation":
        events["generation_id"] = "other-generation"
    elif problem == "mapping":
        events["mapping_version"] = "different-mapping"
    elif problem == "event_error":
        events["ok"] = False
        events["summary"]["errors"] = 1
        events["summary"]["complete"] = False
        events["entries"][0]["status"] = "error"
        events["entries"][0]["error"] = "broken form"
    if events is not None:
        event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert "form-events" in str(error.value)
    assert calls == []
    assert store.current().generation_id == old_ref.generation_id
    assert old_ref.db_path.read_bytes() == b"test-index"


def test_schema_2_inventory_drift_keeps_previous_current(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    upgrade_building_to_schema_2(building, manifest_path)
    calls = fake_gyrfalcon(module, monkeypatch)
    source_form = config.source_dump / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    source_form.write_bytes(b"changed")

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert calls == []
    assert store.current().generation_id == old_ref.generation_id


def test_schema_2_event_manifest_hash_drift_is_not_ready(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, ref = activate_schema_2(module, config, monkeypatch)
    events = json.loads(ref.events_path.read_text(encoding="utf-8"))
    ref.events_path.write_text(json.dumps(events, ensure_ascii=False, indent=2), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.current()

    assert error.value.code == "source_not_ready"


def test_mapping_v2_cannot_build_under_v3(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["mapping_version"] = "2"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert "mapping" in str(error.value)
    assert calls == []
    assert not (config.source_work / "current.json").exists()


def test_mapping_v2_generation_remains_readable_under_v3(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["mapping_version"] = "2"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(module, "MAPPING_VERSION", "2")
    ref = store.build(config, building)
    monkeypatch.setattr(module, "MAPPING_VERSION", "3")

    loaded = store.current()
    manifest = json.loads(loaded.events_path.read_text(encoding="utf-8"))

    assert loaded.generation_id == ref.generation_id
    assert loaded.events_path == ref.events_path
    assert store.get(ref.generation_id).events_path == ref.events_path
    assert manifest["mapping_version"] == "2"
    assert manifest["entries"][0]["bindings"][1]["event_name"] == "OnOpen"


def test_generation_get_distinguishes_missing_and_invalid_id(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, _ = activate(module, config, monkeypatch)

    with pytest.raises(module.SourceError) as missing:
        store.get("missing-generation")
    with pytest.raises(module.SourceError) as invalid:
        store.get("../outside")

    assert missing.value.code == "generation_not_found"
    assert invalid.value.code == "source_not_ready"


def test_covered_event_coverage_ignores_reviewed_bsl_parse_errors(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch, scan_errors=24)
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    write_parse_review(building, module.collect_inventory(config.source_dump)["source_fingerprint"])
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["summary"].update(resolved=2, reference_only=0, complete=True)
    events["entries"][0]["summary"].update(resolved=2, reference_only=0, complete=True)
    events["entries"][0]["bindings"][1]["name_resolution"] = "verified_upp_8_3_24"
    events["entries"][0]["bindings"][1]["mapping_evidence"]["evidence"] = "verified_upp_8_3_24"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["event_summary"] = events["summary"]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    ref = store.build(config, building)
    status = store.status(config)

    assert ref.events_path.is_file()
    assert status["event_coverage"] == "covered"
    assert status["event_coverage_details"]["complete"] is True
    assert status["parse_coverage"]["total_errors"] == 24


def test_status_supports_deep_and_metadata_without_content_hash(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, ref = activate(module, config, monkeypatch)

    deep = store.status(config, deep=True)
    assert deep["ok"] is True
    assert deep["generation_id"] == ref.generation_id
    assert deep["bridge_freshness"] == "fresh"
    assert deep["current_check"] == "deep"
    assert deep["content_verified_at_build"] is True
    assert deep["extraction_coverage"] == {
        "total": 1,
        "extracted": 1,
        "empty": 0,
        "errors": 0,
        "missing": 0,
    }
    assert deep["event_coverage"] == "not_covered"
    assert deep["gyrfalcon_freshness"] == "not_queried"

    form_modules = importlib.import_module("upp_mcp.form_modules")

    def unexpected_hash(path):
        raise AssertionError("metadata status must not hash content")

    monkeypatch.setattr(form_modules, "file_sha256", unexpected_hash)
    metadata = store.status(config)
    assert metadata["ok"] is True
    assert metadata["bridge_freshness"] == "fresh"
    assert metadata["current_check"] == "metadata"


def test_cli_build_uses_literal_building_dir(tmp_path, monkeypatch, capsys) -> None:
    module = importlib.import_module("upp_mcp.source_cli")
    building = tmp_path / "generations" / ".building-literal"
    config = SimpleNamespace(source_work=tmp_path, source_configured=True)
    calls = []

    class FakeStore:
        def __init__(self, work):
            self.work = work

        def build(self, actual_config, actual_building):
            calls.append((actual_config, actual_building))
            return SimpleNamespace(generation_id="literal", root=actual_building)

    monkeypatch.setattr(module.UppConfig, "load", lambda path: config)
    monkeypatch.setattr(module, "GenerationStore", FakeStore)

    assert module.main(["build", "--building", str(building)]) == 0
    assert calls == [(config, building)]
    result = json.loads(capsys.readouterr().out)
    assert result["generation_id"] == "literal"
    assert result["root"] == str(building)


def test_cli_status_prints_deep_result(tmp_path, monkeypatch, capsys) -> None:
    module = importlib.import_module("upp_mcp.source_cli")
    config = SimpleNamespace(source_work=tmp_path, source_configured=True)

    class FakeStore:
        def __init__(self, work):
            pass

        def status(self, actual_config, deep=False):
            return {"ok": True, "current_check": "deep" if deep else "metadata"}

    monkeypatch.setattr(module.UppConfig, "load", lambda path: config)
    monkeypatch.setattr(module, "GenerationStore", FakeStore)

    assert module.main(["status", "--deep"]) == 0
    assert json.loads(capsys.readouterr().out) == {"ok": True, "current_check": "deep"}


ORDINARY_MODULE = "Catalogs/Контрагенты/Forms/ФормаЭлемента/Ext/Form/Module.bsl"
ORDINARY_MODULE_ID = "ordinary://Catalogs/Контрагенты/Forms/ФормаЭлемента/Ext/Form.bin#module"


class FakeSourceStore:
    def __init__(self, ref):
        self.ref = ref
        self.generations = {ref.generation_id: ref}
        self.current_calls = 0
        self.get_calls = []
        self.status_calls = []

    def current(self):
        self.current_calls += 1
        return self.ref

    def get(self, generation_id):
        from upp_mcp.form_modules import SourceError

        self.get_calls.append(generation_id)
        if generation_id not in self.generations:
            raise SourceError("generation_not_found", generation_id)
        return self.generations[generation_id]

    def status(self, config, deep=False, generation=None):
        self.status_calls.append((deep, generation))
        return {
            "ok": True,
            "generation_id": self.ref.generation_id,
            "gyrfalcon_freshness": "not_queried",
            "parse_coverage": {"baseline_errors": 8},
        }


class FakeGyrfalcon:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def call(self, tool, arguments):
        self.calls.append((tool, arguments))
        return copy.deepcopy(self.responses[tool])


def provider_event_bindings():
    return [
        {
            "binding_id": "binding-1",
            "binding_kind": "control_event",
            "owner_kind": "control",
            "owner_type": "Field",
            "owner_name": "ИНН1",
            "event_id": 2147483647,
            "event_name": "OnChange",
            "handler": "ИНН1ПриИзменении",
            "raw_path": [0, 1, 0],
            "handler_path": [0, 1, 0, 2, 1],
            "name_resolution": "verified_upp_8_3_24",
        },
        {
            "binding_id": "binding-2",
            "binding_kind": "control_event",
            "owner_kind": "control",
            "owner_type": "Table",
            "owner_name": "Товары",
            "event_id": 34,
            "event_name": "Selection",
            "handler": "ТоварыВыбор",
            "raw_path": [0, 1, 1],
            "handler_path": [0, 1, 1, 2, 1],
            "name_resolution": "reference_only",
        },
        {
            "binding_id": "binding-3",
            "binding_kind": "form_event",
            "owner_kind": "form",
            "owner_type": "Form",
            "owner_name": None,
            "event_id": 70001,
            "event_name": "OnOpen",
            "handler": "ПриОткрытии",
            "raw_path": [0, 4, 2],
            "handler_path": [0, 4, 2, 2, 1],
            "name_resolution": "verified_upp_8_3_24",
        },
        {
            "binding_id": "binding-4",
            "binding_kind": "command_action",
            "owner_kind": "command",
            "owner_type": "Command",
            "owner_name": None,
            "event_id": None,
            "event_name": None,
            "handler": "ДействияФормыЗаказыПокупателей",
            "raw_path": [0, 5, 0],
            "handler_path": [0, 5, 0, 4, 1],
            "name_resolution": "not_applicable",
        },
        {
            "binding_id": "binding-5",
            "binding_kind": "unresolved",
            "owner_kind": "unknown",
            "owner_type": "unknown-guid",
            "owner_name": "НеизвестныйЭлемент",
            "event_id": 0,
            "event_name": None,
            "handler": "НеизвестныйОбработчик",
            "raw_path": [0, 1, 2],
            "handler_path": [0, 1, 2, 2, 1],
            "name_resolution": "unknown",
        },
    ]


def make_provider(module, tmp_path, responses):
    config = make_config(tmp_path)
    root = tmp_path / "generation"
    source_root = root / "source"
    shadow = source_root / ORDINARY_MODULE
    shadow.parent.mkdir(parents=True)
    lines = [""] * 2411
    lines.append("\tОбщегоНазначения.ЗаполнитьКППпоИНН(ИНН, КПП, Ложь);")
    shadow.write_text("\n".join(lines), encoding="utf-8")
    entry = {
        "module_id": ORDINARY_MODULE_ID,
        "source_path": "Catalogs/Контрагенты/Forms/ФормаЭлемента/Ext/Form.bin",
        "shadow_path": ORDINARY_MODULE,
        "container_member": "module",
        "source_sha256": "form-hash",
        "module_sha256": "module-hash",
        "status": "nonempty",
    }
    manifest_path = root / "form-modules.json"
    manifest_path.write_text(json.dumps({"entries": [entry]}), encoding="utf-8")
    event_summary = {
        "forms": 1,
        "errors": 0,
        "event_records": 4,
        "command_actions": 1,
        "resolved": 2,
        "reference_only": 1,
        "unresolved": 1,
        "unsupported_owners": 1,
        "complete": False,
    }
    event_entry = {
        "module_id": entry["module_id"],
        "source_path": entry["source_path"],
        "source_sha256": entry["source_sha256"],
        "shadow_path": entry["shadow_path"],
        "bindings": provider_event_bindings(),
        "summary": event_summary,
    }
    events_path = root / "form-events.json"
    events_path.write_text(
        json.dumps({
            "schema_version": 1,
            "generation_id": "generation-1",
            "mapping_version": "3",
            "summary": event_summary,
            "entries": [event_entry],
        }),
        encoding="utf-8",
    )
    ref = module.GenerationRef(
        generation_id="generation-1",
        root=root,
        source_root=source_root,
        source_fingerprint="fingerprint",
        manifest_path=manifest_path,
        index_path=root / "index.json",
        db_path=root / "gyrfalcon.db",
        events_path=events_path,
    )
    store = FakeSourceStore(ref)
    client = FakeGyrfalcon(responses)
    provider = module.SourceProvider(store, config, lambda config, generation: client)
    return provider, client, store, ref


def test_events_filters_and_paginate_without_gyrfalcon(tmp_path) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})

    result = provider.events(ORDINARY_MODULE, kind="control_event", offset=1, limit=1)

    assert result["ok"] is True
    assert result["found"] is True
    assert result["matched"] == 2
    assert len(result["bindings"]) == 1
    assert result["next_offset"] == 2
    assert result["truncated"] is False
    assert result["generation_id"] == "generation-1"
    assert result["bindings"][0]["binding_id"] == "binding-2"
    assert result["bindings"][0]["source_sha256"] == "form-hash"
    assert result["source_path"].endswith("Ext/Form.bin")
    assert result["mapping_version"] == "3"
    assert client.calls == []
    assert store.current_calls == 1
    assert store.get_calls == []


def test_events_second_page_stays_in_requested_generation_after_current_switch(tmp_path) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})
    first = provider.events(ORDINARY_MODULE, limit=1)
    store.ref = SimpleNamespace(generation_id="generation-2")

    second = provider.events(
        ORDINARY_MODULE,
        generation_id=first["generation_id"],
        offset=1,
        limit=1,
    )

    assert second["generation_id"] == first["generation_id"]
    assert second["bindings"][0]["binding_id"] == "binding-2"
    assert store.current_calls == 1
    assert store.get_calls == ["generation-1"]
    assert client.calls == []


def test_events_owner_and_handler_filters_are_exact(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    exact = provider.events(ORDINARY_MODULE, owner="ИНН1", handler="ИНН1ПриИзменении")
    wrong_owner = provider.events(ORDINARY_MODULE, owner="ИНН")

    assert exact["matched"] == 1
    assert exact["bindings"][0]["binding_id"] == "binding-1"
    assert wrong_owner["found"] is True
    assert wrong_owner["matched"] == 0
    assert wrong_owner["bindings"] == []
    assert client.calls == []


def test_events_unknown_module_returns_found_false(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    result = provider.events("Catalogs/Missing/Ext/Form/Module.bsl")

    assert result["ok"] is True
    assert result["found"] is False
    assert result["matched"] == 0
    assert result["bindings"] == []
    assert client.calls == []


def test_events_missing_requested_generation_is_structured_error(tmp_path) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})

    result = provider.events(ORDINARY_MODULE, generation_id="missing")

    assert result["ok"] is False
    assert result["code"] == "generation_not_found"
    assert store.current_calls == 0
    assert store.get_calls == ["missing"]
    assert client.calls == []


def test_events_schema_1_is_not_covered(tmp_path) -> None:
    module = source_module()
    provider, client, store, ref = make_provider(module, tmp_path, {})
    store.ref = replace(ref, events_path=None)

    result = provider.events(ORDINARY_MODULE)

    assert result["ok"] is False
    assert result["code"] == "events_not_covered"
    assert client.calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"module": ""},
        {"owner": ""},
        {"handler": ""},
        {"kind": "auto"},
        {"generation_id": "../outside"},
        {"offset": -1},
        {"limit": 0},
    ],
)
def test_events_invalid_input_is_rejected_before_generation_or_client(tmp_path, overrides) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})
    arguments = {"module": ORDINARY_MODULE, **overrides}

    result = provider.events(**arguments)

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert store.current_calls == 0
    assert store.get_calls == []
    assert client.calls == []


def test_events_tiny_max_chars_returns_required_size(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    result = provider.events(ORDINARY_MODULE, max_chars=1)

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert result["required_max_chars"] > 1
    assert result["next_offset"] == 0
    assert client.calls == []


def test_events_tiny_page_retry_does_not_skip_binding(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})
    tiny = provider.events(ORDINARY_MODULE, max_chars=1)

    retry = provider.events(
        ORDINARY_MODULE,
        offset=tiny["next_offset"],
        limit=1,
        max_chars=tiny["required_max_chars"],
    )
    second = provider.events(
        ORDINARY_MODULE,
        offset=retry["next_offset"],
        limit=1,
        max_chars=retry.get("required_max_chars", 20000),
    )

    assert tiny["next_offset"] == 0
    assert retry["ok"] is True
    assert retry["bindings"][0]["binding_id"] == "binding-1"
    assert retry["next_offset"] == 1
    assert second["bindings"][0]["binding_id"] == "binding-2"
    assert client.calls == []


def test_events_preserves_reference_only_and_unresolved_without_bsl(tmp_path, monkeypatch) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    def forbidden_read(path):
        raise AssertionError(f"BSL read attempted: {path}")

    monkeypatch.setattr(module, "windows_long_path", forbidden_read)
    result = provider.events(ORDINARY_MODULE, limit=10)
    by_id = {binding["binding_id"]: binding for binding in result["bindings"]}

    assert by_id["binding-2"]["name_resolution"] == "reference_only"
    assert by_id["binding-5"]["binding_kind"] == "unresolved"
    assert result["summary"]["reference_only"] == 1
    assert result["summary"]["unresolved"] == 1
    assert result["next_offset"] == 5
    assert result["truncated"] is False
    assert client.calls == []


def write_object_synonyms(ref, rows) -> None:
    import sqlite3

    connection = sqlite3.connect(ref.db_path)
    connection.execute(
        "CREATE TABLE object_synonyms (object_name TEXT, category TEXT, synonym TEXT, file TEXT)"
    )
    connection.executemany("INSERT INTO object_synonyms VALUES (?, ?, ?, ?)", rows)
    connection.commit()
    connection.close()


def test_search_objects_finds_exact_name_in_real_readonly_index(tmp_path) -> None:
    module = source_module()
    provider, client, _, ref = make_provider(module, tmp_path, {})
    write_object_synonyms(ref, [
        ("Контрагенты", "Catalogs", "Контрагенты", "Catalogs/Контрагенты.xml"),
    ])

    result = provider.search_objects("контрагенты")

    assert result["ok"] is True
    assert result["found"] is True
    assert result["matched"] == 1
    assert result["generation_id"] == "generation-1"
    assert result["results"] == [
        {
            "name": "Контрагенты",
            "category": "Catalogs",
            "synonym": "Контрагенты",
            "source_file": "Catalogs/Контрагенты.xml",
            "score": 100,
            "match": "name_exact",
        }
    ]
    assert client.calls == []


def test_search_objects_ranks_synonyms_and_filters_category(tmp_path) -> None:
    module = source_module()
    provider, client, _, ref = make_provider(module, tmp_path, {})
    write_object_synonyms(ref, [
        ("КонтрагентыДоп", "Catalogs", "Дополнительные контрагенты", "Catalogs/КонтрагентыДоп.xml"),
        ("Контрагенты", "Catalogs", "Контрагенты", "Catalogs/Контрагенты.xml"),
        ("РеализацияТоваровУслуг", "Documents", "Реализация товаров и услуг", "Documents/РеализацияТоваровУслуг.xml"),
        ("РеализацияКонтрагентов", "Documents", "Контрагенты документов", "Documents/РеализацияКонтрагентов.xml"),
    ])

    catalogs = provider.search_objects("контрагенты", category="catalogs")
    documents = provider.search_objects("реализация товаров", category="Documents")

    assert [(row["name"], row["score"], row["match"]) for row in catalogs["results"]] == [
        ("Контрагенты", 100, "name_exact"),
        ("КонтрагентыДоп", 80, "name_prefix"),
    ]
    assert catalogs["matched"] == 2
    assert [(row["name"], row["score"], row["match"]) for row in documents["results"]] == [
        ("РеализацияТоваровУслуг", 70, "synonym_prefix"),
    ]
    assert client.calls == []


def test_search_objects_paginates_in_requested_generation(tmp_path) -> None:
    module = source_module()
    provider, client, store, ref = make_provider(module, tmp_path, {})
    write_object_synonyms(ref, [
        ("Ааа", "Catalogs", "Ааа", "Catalogs/Ааа.xml"),
        ("Ааб", "Catalogs", "Ааб", "Catalogs/Ааб.xml"),
        ("Абб", "Catalogs", "Абб", "Catalogs/Абб.xml"),
    ])

    first = provider.search_objects("а", limit=2)
    store.ref = SimpleNamespace(generation_id="generation-2")
    second = provider.search_objects(
        "а",
        generation_id=first["generation_id"],
        offset=first["next_offset"],
        limit=2,
    )

    assert [row["name"] for row in first["results"]] == ["Ааа", "Ааб"]
    assert first["matched"] == 3
    assert first["truncated"] is True
    assert second["generation_id"] == "generation-1"
    assert [row["name"] for row in second["results"]] == ["Абб"]
    assert second["truncated"] is False
    assert store.get_calls == ["generation-1"]
    assert client.calls == []


def test_search_objects_negative_and_invalid_input(tmp_path) -> None:
    module = source_module()
    provider, client, store, ref = make_provider(module, tmp_path, {})
    write_object_synonyms(ref, [
        ("Контрагенты", "Catalogs", "Контрагенты", "Catalogs/Контрагенты.xml"),
    ])

    negative = provider.search_objects("MCP_ЗАВЕДОМО_НЕТ")
    invalid = [
        provider.search_objects(""),
        provider.search_objects("Метод", category=""),
        provider.search_objects("Метод", generation_id="../outside"),
        provider.search_objects("Метод", offset=-1),
        provider.search_objects("Метод", limit=0),
        provider.search_objects("Метод", max_chars=0),
    ]

    assert negative["ok"] is True
    assert negative["found"] is False
    assert negative["matched"] == 0
    assert negative["results"] == []
    assert all(result["ok"] is False for result in invalid)
    assert all(result["code"] == "invalid_source_request" for result in invalid)
    assert client.calls == []


def test_search_objects_tiny_page_does_not_skip_match(tmp_path) -> None:
    module = source_module()
    provider, client, _, ref = make_provider(module, tmp_path, {})
    write_object_synonyms(ref, [
        ("Контрагенты", "Catalogs", "Контрагенты", "Catalogs/Контрагенты.xml"),
    ])

    tiny = provider.search_objects("Контрагенты", max_chars=1)
    retry = provider.search_objects(
        "Контрагенты",
        offset=tiny["next_offset"],
        max_chars=tiny["required_max_chars"],
    )

    assert tiny["ok"] is False
    assert tiny["code"] == "invalid_source_request"
    assert tiny["next_offset"] == 0
    assert retry["ok"] is True
    assert retry["results"][0]["name"] == "Контрагенты"
    assert client.calls == []


def test_search_finds_bsl_without_gyrfalcon_and_adds_provenance(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    result = provider.search("заполнитькпппоинн")

    assert result["ok"] is True
    assert result["found"] is True
    assert result["matched"] == 1
    assert result["read_status_complete"] is True
    assert result["generation_id"] == "generation-1"
    assert result["results"] == [
        {
            "module": ORDINARY_MODULE,
            "line": 2412,
            "text": "\tОбщегоНазначения.ЗаполнитьКППпоИНН(ИНН, КПП, Ложь);",
            "text_truncated": False,
            "provenance": {
                "origin": "ordinary_form",
                "module_id": ORDINARY_MODULE_ID,
                "source_path": "Catalogs/Контрагенты/Forms/ФормаЭлемента/Ext/Form.bin",
                "container_member": "module",
                "source_sha256": "form-hash",
                "module_sha256": "module-hash",
                "generation_id": "generation-1",
            },
        }
    ]
    assert client.calls == []


def test_search_paginates_in_requested_generation_after_current_switch(tmp_path) -> None:
    module = source_module()
    provider, client, store, ref = make_provider(module, tmp_path, {})
    common = ref.source_root / "CommonModules" / "ОбщегоНазначения" / "Ext" / "Module.bsl"
    common.parent.mkdir(parents=True)
    common.write_text("НужноПервое();\nНужноВторое();", encoding="utf-8")

    first = provider.search("нужно", limit=1)
    store.ref = SimpleNamespace(generation_id="generation-2")
    second = provider.search(
        "нужно",
        generation_id=first["generation_id"],
        offset=first["next_offset"],
        limit=1,
    )

    assert first["matched"] == 2
    assert first["results"][0]["line"] == 1
    assert first["truncated"] is True
    assert second["generation_id"] == "generation-1"
    assert second["results"][0]["line"] == 2
    assert second["truncated"] is False
    assert store.get_calls == ["generation-1"]
    assert client.calls == []


def test_search_negative_module_filter_and_case_sensitivity(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    negative = provider.search("MCP_ЗАВЕДОМО_НЕТ")
    wrong_module = provider.search("ЗаполнитьКППпоИНН", module="CommonModules")
    wrong_case = provider.search("общегоназначения", case_sensitive=True)

    assert negative["ok"] is True
    assert negative["found"] is False
    assert negative["matched"] == 0
    assert negative["results"] == []
    assert negative["read_status_complete"] is True
    assert wrong_module["matched"] == 0
    assert wrong_module["files_searched"] == 0
    assert wrong_case["matched"] == 0
    assert client.calls == []


@pytest.mark.parametrize(
    "overrides",
    [
        {"query": ""},
        {"module": ""},
        {"case_sensitive": 1},
        {"generation_id": "../outside"},
        {"offset": -1},
        {"limit": 0},
        {"max_chars": 0},
    ],
)
def test_search_invalid_input_is_rejected_before_generation_or_files(tmp_path, overrides) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})

    result = provider.search(**{"query": "Метод", **overrides})

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert store.current_calls == 0
    assert store.get_calls == []
    assert client.calls == []


def test_search_does_not_stat_non_bsl_files(tmp_path, monkeypatch) -> None:
    module = source_module()
    provider, _, _, ref = make_provider(module, tmp_path, {})
    (ref.source_root / "ConfigDumpInfo.xml").write_text("<dump/>", encoding="utf-8")
    original_stat = Path.stat
    source_root = ref.source_root.resolve()

    def guarded_stat(path, *args, **kwargs):
        result = original_stat(path, *args, **kwargs)
        inside_source = path == source_root or source_root in path.parents
        if inside_source and S_ISREG(result.st_mode) and path.suffix.lower() != ".bsl":
            raise AssertionError(f"Unexpected stat: {path}")
        return result

    monkeypatch.setattr(Path, "stat", guarded_stat)

    result = provider.search("ЗаполнитьКППпоИНН")

    assert result["ok"] is True
    assert result["matched"] == 1


def test_search_tiny_page_does_not_skip_match(tmp_path) -> None:
    module = source_module()
    provider, client, _, _ = make_provider(module, tmp_path, {})

    tiny = provider.search("ЗаполнитьКППпоИНН", max_chars=1)
    retry = provider.search(
        "ЗаполнитьКППпоИНН",
        offset=tiny["next_offset"],
        max_chars=tiny["required_max_chars"],
    )

    assert tiny["ok"] is False
    assert tiny["code"] == "invalid_source_request"
    assert tiny["next_offset"] == 0
    assert retry["ok"] is True
    assert retry["results"][0]["line"] == 2412
    assert client.calls == []


def test_outgoing_edge_has_real_call_line_and_source_text(tmp_path) -> None:
    module = source_module()
    response = {
        "found": True,
        "callees": {
            "columns": ["callee_name", "resolution", "confidence", "line", "via"],
            "count": 1,
            "rows": [["ОбщегоНазначения.ЗаполнитьКППпоИНН", "common_module", 1.0, 2412, ORDINARY_MODULE]],
        },
        "resolution_classes": {"columns": ["resolution"], "rows": [["unknown"]]},
    }
    provider, client, store, _ = make_provider(module, tmp_path, {"callers": response})

    result = provider.callers("ИНН1ПриИзменении", module=ORDINARY_MODULE, direction="out", depth=1)

    table = result["callees"]
    row = table["rows"][0]
    provenance = row[table["columns"].index("via_provenance")]
    assert provenance["origin"] == "ordinary_form"
    assert provenance["module_id"].endswith("Ext/Form.bin#module")
    assert provenance["source_path"].endswith("Ext/Form.bin")
    assert provenance["container_member"] == "module"
    assert provenance["generation_id"] == "generation-1"
    assert row[table["columns"].index("source_text")] == "\tОбщегоНазначения.ЗаполнитьКППпоИНН(ИНН, КПП, Ложь);"
    assert row[table["columns"].index("line_role")] == "call_site"
    assert row[table["columns"].index("resolution")] == "common_module"
    assert row[table["columns"].index("confidence")] == 1.0
    assert "source_expression" not in table["columns"]
    assert result["resolution_classes"]["rows"] == [["unknown"]]
    assert store.current_calls == 1


def test_incoming_rows_keep_declaration_role_and_unknown_is_not_dynamic(tmp_path) -> None:
    module = source_module()
    response = {
        "found": True,
        "callers": {
            "columns": ["name", "hop", "rel_path", "line", "via"],
            "count": 1,
            "rows": [["ИНН1ПриИзменении", 2, ORDINARY_MODULE, 2409, "CommonModules/ОбщегоНазначения/Ext/Module.bsl"]],
        },
        "unresolved_same_name": {
            "columns": ["name", "resolution"],
            "rows": [["НеизвестныйВызов", "unknown"]],
        },
    }
    provider, _, _, _ = make_provider(module, tmp_path, {"callers": response})

    result = provider.callers("ЗаполнитьКППпоИНН", direction="in", depth=2)

    table = result["callers"]
    row = table["rows"][0]
    assert row[table["columns"].index("hop")] == 2
    assert row[table["columns"].index("line_role")] == "caller_declaration"
    assert row[table["columns"].index("rel_path_provenance")]["origin"] == "ordinary_form"
    assert "source_text" not in table["columns"]
    assert result["unresolved_same_name"]["rows"][0][1] == "unknown"
    assert "unresolved_dynamic_calls" not in result


def test_read_body_and_outline_paginate(tmp_path) -> None:
    module = source_module()
    full_body = "Процедура ИНН1ПриИзменении(Элемент)\n\tПроверитьИНН();\nКонецПроцедуры"
    first = ["Первый", "Процедура", 0, 1, 3, None, "()"]
    second = ["Второй", "Процедура", 0, 5, 8, None, "()"]
    third = ["Третий", "Процедура", 0, 10, 12, None, "()"]
    responses = {
        "read": {
            "module": ORDINARY_MODULE,
            "body": full_body,
            "line": 1,
            "end_line": 3,
            "methods": {
                "columns": ["name", "type", "is_export", "line", "end_line", "region", "params"],
                "count": 3,
                "rows": [first, second, third],
            },
        }
    }
    provider, client, store, _ = make_provider(module, tmp_path, responses)

    body = provider.read(ORDINARY_MODULE, method="ИНН1ПриИзменении", offset=0, max_chars=20)
    assert body["body"] == full_body[:20]
    assert body["returned_chars"] == 20
    assert body["next_offset"] == 20
    assert body["truncated"] is True
    assert body["line"] == 1 and body["end_line"] == 3
    assert body["module_provenance"]["origin"] == "ordinary_form"

    outline = provider.read(ORDINARY_MODULE, offset=1, limit=1)
    assert outline["methods"]["rows"] == [second]
    assert outline["methods"]["count"] == 3
    assert outline["next_offset"] == 2
    assert outline["truncated"] is True
    assert client.calls == [
        ("read", {"module": ORDINARY_MODULE, "method": "ИНН1ПриИзменении"}),
        ("read", {"module": ORDINARY_MODULE}),
    ]
    assert store.current_calls == 2


def test_invalid_arguments_do_not_call_client(tmp_path) -> None:
    module = source_module()
    provider, client, store, _ = make_provider(module, tmp_path, {})

    results = [
        provider.callers("Метод", depth=0),
        provider.callers("Метод", limit=201),
        provider.read(""),
        provider.object("Контрагенты", parts=["sql"]),
        provider.callers("Метод", direction=[]),
        provider.impact("Метод", kind=[]),
        provider.object("Контрагенты", parts=[[]]),
    ]

    assert all(result["ok"] is False for result in results)
    assert all(result["code"] == "invalid_source_request" for result in results)
    assert client.calls == []
    assert store.current_calls == 0


def test_status_uses_one_generation_and_real_coverage(tmp_path) -> None:
    module = source_module()
    projects = {
        "columns": ["project", "freshness"],
        "rows": [["upp", {"checked": "исходники сверены, расхождений нет"}]],
    }
    coverage = {"modules": 2, "resolution_classes": {"columns": ["resolution"], "rows": []}}
    provider, client, store, ref = make_provider(
        module, tmp_path, {"list_projects": projects, "coverage": coverage}
    )

    result = provider.status(deep=True)

    assert store.current_calls == 1
    assert store.status_calls == [(True, ref)]
    assert client.calls == [("list_projects", {}), ("coverage", {})]
    assert result["gyrfalcon_freshness"] == projects
    assert result["gyrfalcon_coverage"] == coverage
    assert result["parse_coverage"] == {"baseline_errors": 8}


def test_gyrfalcon_client_rejects_unexposed_tool(tmp_path, monkeypatch) -> None:
    module = source_module()
    client = module.GyrfalconClient(
        make_config(tmp_path), SimpleNamespace(db_path=tmp_path / "index.db")
    )
    monkeypatch.setattr(
        module.asyncio,
        "run",
        lambda coroutine: (_ for _ in ()).throw(AssertionError("stdio must not start")),
    )

    with pytest.raises(module.SourceError) as error:
        client.call("sql", {})

    assert error.value.code == "invalid_source_request"


def test_object_preserves_candidates_and_forwards_arguments(tmp_path) -> None:
    module = source_module()
    response = {
        "found": False,
        "similar": {"columns": ["name"], "count": 1, "rows": [["Контрагент"]]},
    }
    provider, client, store, _ = make_provider(module, tmp_path, {"object": response})

    result = provider.object("Контрагенты", parts=["forms"], category="Catalogs")

    assert result["found"] is False
    assert result["similar"]["rows"] == [["Контрагент"]]
    assert client.calls == [
        ("object", {"name": "Контрагенты", "parts": ["forms"], "category": "Catalogs"})
    ]
    assert store.current_calls == 1


def test_impact_preserves_truncated_and_adds_provenance(tmp_path) -> None:
    module = source_module()
    response = {
        "truncated": True,
        "impacted": {"columns": ["module"], "count": 1, "rows": [[ORDINARY_MODULE]]},
    }
    provider, client, store, _ = make_provider(module, tmp_path, {"impact": response})

    result = provider.impact("Метод", kind="method", depth=2, limit=50)

    assert result["truncated"] is True
    provenance = result["impacted"]["rows"][0][1]
    assert provenance["origin"] == "ordinary_form"
    assert client.calls == [
        ("impact", {"symbol": "Метод", "kind": "method", "depth": 2, "limit": 50})
    ]
    assert store.current_calls == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows MAX_PATH regression")
def test_outgoing_edge_source_text_supports_windows_long_paths(tmp_path) -> None:
    module = source_module()
    long_module = (
        "Catalogs/" + "О" * 50 + "/Forms/" + "Ф" * 60 + "/Ext/Form/Module.bsl"
    )
    response = {
        "callees": {
            "columns": ["callee_name", "resolution", "confidence", "line", "via"],
            "rows": [["Вызов", "local", 1.0, 1, long_module]],
        }
    }
    provider, _, store, ref = make_provider(module, tmp_path, {"callers": response})
    long_root = tmp_path / "generations" / (".building-" + "x" * 32) / "source"
    long_path = long_root / long_module
    extended = Path("\\\\?\\" + str(long_path.resolve()))
    extended.parent.mkdir(parents=True, exist_ok=True)
    extended.write_text("Процедура", encoding="utf-8")
    store.ref = replace(ref, source_root=long_root)

    result = provider.callers("Метод", direction="out", depth=1)

    table = result["callees"]
    assert table["rows"][0][table["columns"].index("source_text")] == "Процедура"


def test_status_marks_gyrfalcon_stale_as_partial(tmp_path) -> None:
    module = source_module()
    projects = {
        "columns": ["project", "freshness"],
        "rows": [["upp", {"checked": "индекс отстал", "changed_files": 3}]],
    }
    provider, _, _, _ = make_provider(
        module,
        tmp_path,
        {"list_projects": projects, "coverage": {"stale": "индекс отстал"}},
    )

    result = provider.status()

    assert result["ok"] is False
    assert result["partial"] is True
    assert "индекс отстал" in result["warning"]


def test_gyrfalcon_client_call_works_inside_running_event_loop(tmp_path, monkeypatch) -> None:
    module = source_module()
    client = module.GyrfalconClient(
        make_config(tmp_path), SimpleNamespace(db_path=tmp_path / "index.db")
    )

    async def fake_call(tool, arguments):
        return {"found": True, "tool": tool}

    monkeypatch.setattr(client, "_call", fake_call)

    async def invoke():
        return client.call("object", {"name": "Контрагенты"})

    assert module.asyncio.run(invoke()) == {"found": True, "tool": "object"}


def test_gyrfalcon_build_uses_final_source_path(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, _ = make_building(module, store, config)

    ref = store.build(config, building)

    command = calls[0]
    assert command[2] == str(ref.source_root)
    assert ".building-" not in command[2]
    assert ref.source_root.is_dir()
    assert ref.db_path.is_file()


def test_gyrfalcon_error_envelope_preserves_not_found() -> None:
    module = source_module()
    text = "метод 'НесуществующийМетодKimi' не найден в индексе (модуль ~ 'Module.bsl')"

    result = module._gyrfalcon_error(text)

    assert result == {"found": False, "error": text}
    with pytest.raises(module.SourceError) as error:
        module._gyrfalcon_error("module C:/missing/Module.bsl недоступен")
    assert error.value.code == "source_provider_error"
    assert "недоступен" in str(error.value)


def test_build_rejects_source_drift_between_extraction_and_build(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    source_form = config.source_dump / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    old_stat = source_form.stat()
    source_form.write_bytes(b"contain3r")
    os.utime(source_form, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id
    assert old_ref.db_path.read_bytes() == b"test-index"


@pytest.mark.parametrize("problem", ["added", "removed"])
def test_build_rejects_added_or_removed_form_before_activation(tmp_path, monkeypatch, problem) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    source_form = config.source_dump / "Catalogs" / "A" / "Forms" / "F" / "Ext" / "Form.bin"
    if problem == "removed":
        source_form.unlink()
    else:
        added = config.source_dump / "Catalogs" / "B" / "Forms" / "F" / "Ext" / "Form.bin"
        added.parent.mkdir(parents=True)
        added.write_bytes(b"container")

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id


def test_build_rejects_shadow_drift_before_activation(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, manifest_path = make_building(module, store, config)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    shadow = building / "source" / manifest["entries"][0]["shadow_path"]
    shadow.write_bytes(b"tamper")

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id


def test_build_rejects_unexpected_overlay_before_activation(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    unexpected = building / "source" / "Unexpected" / "Ext" / "Form" / "Module.bsl"
    unexpected.parent.mkdir(parents=True)
    unexpected.write_bytes(b"unexpected")

    with pytest.raises(module.SourceChanged):
        store.build(config, building)

    assert store.current().generation_id == old_ref.generation_id


def write_parse_review(building: Path, source_fingerprint: str) -> None:
    evidence_data = {
        "parse-errors.json": b"reviewed parse errors",
        "parse-construct-proof.json": b"reviewed parse construct proof",
    }
    for name, data in evidence_data.items():
        (building / name).write_bytes(data)
    review = {
        "baseline_errors": 0,
        "total_errors": 24,
        "new_errors": 24,
        "reviewed": True,
        "full_ast": False,
        "source_fingerprint": source_fingerprint,
        "evidence": list(evidence_data),
        "evidence_sha256": {
            name: hashlib.sha256(data).hexdigest()
            for name, data in evidence_data.items()
        },
    }
    (building / "parse-review.json").write_text(
        json.dumps(review, ensure_ascii=False), encoding="utf-8"
    )


def test_unreviewed_parse_errors_keep_previous_current(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    fake_gyrfalcon(module, monkeypatch, scan_errors=24)

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "parse_review_required"
    assert store.current().generation_id == old_ref.generation_id


def test_reviewed_parse_errors_activate_with_status_coverage(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch, scan_errors=24)
    building, _ = make_building(module, store, config)
    write_parse_review(building, module.collect_inventory(config.source_dump)["source_fingerprint"])

    ref = store.build(config, building)
    status = store.status(config)

    assert ref.generation_id == building.name.removeprefix(".building-")
    coverage = status["parse_coverage"]
    assert coverage["baseline_errors"] == 0
    assert coverage["total_errors"] == 24
    assert coverage["new_errors"] == 24
    assert coverage["reviewed"] is True
    assert coverage["full_ast"] is False
    assert coverage["source_fingerprint"] == status["source_fingerprint"]
    assert coverage["evidence"] == ["parse-errors.json", "parse-construct-proof.json"]
    assert coverage["evidence_sha256"] == {
        name: hashlib.sha256((ref.root / name).read_bytes()).hexdigest()
        for name in coverage["evidence"]
    }


@pytest.mark.parametrize("problem", ["evidence", "fingerprint"])
def test_same_count_different_parse_review_is_rejected(tmp_path, monkeypatch, problem) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    building, _ = make_building(module, store, config)
    fake_gyrfalcon(module, monkeypatch, scan_errors=24)
    write_parse_review(building, module.collect_inventory(config.source_dump)["source_fingerprint"])
    if problem == "evidence":
        (building / "parse-errors.json").write_bytes(b"different error set")
    else:
        review_path = building / "parse-review.json"
        review = json.loads(review_path.read_text(encoding="utf-8"))
        review["source_fingerprint"] = "different-source"
        review_path.write_text(json.dumps(review), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "parse_review_required"
    assert store.current().generation_id == old_ref.generation_id


def test_outline_tiny_max_chars_returns_structured_error(tmp_path) -> None:
    module = source_module()
    response = {
        "module": ORDINARY_MODULE,
        "methods": {
            "columns": ["name", "params"],
            "count": 1,
            "rows": [["ДлинныйМетод", "(Параметр)"]],
        },
    }
    provider, _, _, _ = make_provider(module, tmp_path, {"read": response})

    result = provider.read(ORDINARY_MODULE, max_chars=1)

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert "max_chars" in result["error"]
    assert result["required_max_chars"] > 1


def test_outgoing_evidence_line_is_capped_and_module_read_once(tmp_path, monkeypatch) -> None:
    module = source_module()
    response = {
        "callees": {
            "columns": ["callee_name", "resolution", "confidence", "line", "via"],
            "rows": [
                ["Первый", "local", 1.0, 1, ORDINARY_MODULE],
                ["Второй", "local", 1.0, 2, ORDINARY_MODULE],
            ],
        }
    }
    provider, _, _, ref = make_provider(module, tmp_path, {"callers": response})
    shadow = ref.source_root / ORDINARY_MODULE
    shadow.write_text("x" * 600 + "\nВызов();", encoding="utf-8")
    original = module.windows_long_path
    calls = []

    def tracked(path):
        calls.append(path)
        return original(path)

    monkeypatch.setattr(module, "windows_long_path", tracked)

    result = provider.callers("Метод", direction="out", depth=1)

    table = result["callees"]
    first, second = table["rows"]
    text_index = table["columns"].index("source_text")
    truncated_index = table["columns"].index("source_text_truncated")
    assert len(first[text_index]) == 512
    assert first[truncated_index] is True
    assert second[text_index] == "Вызов();"
    assert second[truncated_index] is False
    assert calls == [shadow]


def make_v3_table_building(module, store, config):
    building, manifest_path = make_building(module, store, config)
    event_path = upgrade_building_to_schema_2(building, manifest_path)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    events["summary"].update(resolved=0, reference_only=2, complete=False)
    events["entries"][0]["summary"].update(resolved=0, reference_only=2, complete=False)
    first_binding = events["entries"][0]["bindings"][0]
    first_binding["name_resolution"] = "reference_only"
    first_binding["mapping_evidence"] = {"evidence": "reference_only"}
    binding = events["entries"][0]["bindings"][1]
    binding.update({
        "binding_id": events["entries"][0]["module_id"] + "#0/1",
        "binding_kind": "control_event",
        "owner_kind": "control",
        "owner_type": "Table",
        "owner_id": 4,
        "owner_name": "Таблица",
        "owner_path": [0, 1],
        "owner_data_guid": "9ab3fa70-d2e0-4e44-baac-730682272ed2",
        "owner_data_kind": "value_tree",
        "event_id": 10000,
        "raw_path": [0, 1],
        "event_name": "BeforeExpand",
        "event_name_ru": "ПередРазворачиванием",
        "name_resolution": "reference_only",
        "handler_path": [0, 1, 2, 1],
        "mapping_id": "control:Table:9ab3fa70-d2e0-4e44-baac-730682272ed2:10000",
        "mapping_evidence": {"evidence": "reference_only"},
    })
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["event_summary"] = events["summary"]
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return building, manifest_path, event_path


def test_schema_2_accepts_table_context_with_reference_mapping(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store = module.GenerationStore(config.source_work)
    fake_gyrfalcon(module, monkeypatch)
    building, _, _ = make_v3_table_building(module, store, config)

    ref = store.build(config, building)
    persisted = json.loads(ref.events_path.read_text(encoding="utf-8"))
    row = persisted["entries"][0]["bindings"][1]

    assert row["owner_data_guid"] == "9ab3fa70-d2e0-4e44-baac-730682272ed2"
    assert row["owner_data_kind"] == "value_tree"
    assert row["event_name"] == "BeforeExpand"
    assert row["mapping_evidence"]["evidence"] == "reference_only"
    assert persisted["summary"]["resolved"] == 0
    assert persisted["summary"]["reference_only"] == 2


@pytest.mark.parametrize(
    "problem",
    ["unexpected_golden", "wrong_owner_guid", "wrong_owner_kind", "wrong_mapping_id"],
)
def test_schema_2_rejects_invalid_v3_reference_and_owner_context(
    tmp_path, monkeypatch, problem
) -> None:
    module = source_module()
    config = make_config(tmp_path)
    store, old_ref = activate(module, config, monkeypatch)
    calls = fake_gyrfalcon(module, monkeypatch)
    building, _, event_path = make_v3_table_building(module, store, config)
    events = json.loads(event_path.read_text(encoding="utf-8"))
    binding = events["entries"][0]["bindings"][1]
    if problem == "unexpected_golden":
        binding["mapping_evidence"]["golden"] = {"form_version": 27}
    elif problem == "wrong_owner_guid":
        binding["owner_data_guid"] = "00000000-0000-0000-0000-000000000000"
    elif problem == "wrong_owner_kind":
        binding["owner_data_kind"] = "catalog_list"
    else:
        binding["mapping_id"] = "control:Table:9ab3fa70-d2e0-4e44-baac-730682272ed2:10001"
    event_path.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(module.SourceError) as error:
        store.build(config, building)

    assert error.value.code == "source_not_ready"
    assert "Mapping v3" in str(error.value)
    assert calls == []
    assert store.current().generation_id == old_ref.generation_id


def test_gyrfalcon_stdio_parameters_exclude_secret_environment(tmp_path, monkeypatch) -> None:
    module = source_module()
    config = make_config(tmp_path)
    monkeypatch.setenv(config.password_env, "marker-password-value")
    monkeypatch.setenv("UNRELATED_PRIVATE_SECRET", "marker-secret-value")

    parameters = module.gyrfalcon_stdio_parameters(
        config, SimpleNamespace(db_path=tmp_path / "index.db")
    )

    assert config.password_env not in parameters.env
    assert "UNRELATED_PRIVATE_SECRET" not in parameters.env
    assert parameters.env["PYTHONUTF8"] == "1"
    assert parameters.env["PYTHONIOENCODING"] == "utf-8"
    assert parameters.command == str(config.gyrfalcon)
