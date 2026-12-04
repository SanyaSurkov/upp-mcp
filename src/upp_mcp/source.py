from __future__ import annotations

import asyncio
import json
import os
import re
import sqlite3
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .form_events import (
    ACTION_GUID,
    MAPPING_PROVENANCE,
    MAPPING_VERSION,
    SUPPORTED_FORM_VERSIONS,
    TABLE_DATA_GUIDS,
    _control_candidates,
)
from .form_extract import file_sha256, windows_long_path
from .config import UppConfig
from .form_modules import (
    SourceChanged,
    SourceError,
    _canonical_hash,
    _reject_link,
    _walk_source,
    collect_inventory,
    create_projection,
    new_building_dir,
    verify_inventory,
)


@dataclass(frozen=True)
class GenerationRef:
    generation_id: str
    root: Path
    source_root: Path
    source_fingerprint: str
    manifest_path: Path
    index_path: Path
    db_path: Path
    events_path: Path | None = None


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceError("source_not_ready", f"Недоступен JSON: {path}") from exc
    if not isinstance(value, dict):
        raise SourceError("source_not_ready", f"Ожидался JSON-объект: {path}")
    return value


def _generation_id(building_dir: Path) -> str:
    name = building_dir.name
    if not name.startswith(".building-") or len(name) == len(".building-"):
        raise SourceError("source_not_ready", "Недопустимый building dir")
    return name.removeprefix(".building-")


def _extraction_coverage(summary: dict) -> dict:
    covered = summary["nonempty"] + summary["empty"] + summary["errors"]
    return {
        "total": summary["forms"],
        "extracted": summary["nonempty"],
        "empty": summary["empty"],
        "errors": summary["errors"],
        "missing": summary["forms"] - covered,
    }


def _validate_manifest(manifest: dict, generation_id: str) -> None:
    entries = manifest.get("entries")
    summary = manifest.get("summary")
    if not isinstance(entries, list) or not isinstance(summary, dict):
        raise SourceError("source_not_ready", "Manifest не содержит entries/summary")
    schema_version = manifest.get("schema_version")
    ids = [entry.get("module_id") for entry in entries if isinstance(entry, dict)]
    statuses = [entry.get("status") for entry in entries if isinstance(entry, dict)]
    valid = (
        schema_version in (1, 2)
        and manifest.get("generation_id") == generation_id
        and manifest.get("ok") is True
        and len(ids) == len(entries)
        and len(set(ids)) == len(entries)
        and all(ids)
        and summary.get("forms") == len(entries)
        and summary.get("unique_module_ids") == len(entries)
        and summary.get("errors") == 0
        and summary.get("nonempty") == statuses.count("nonempty")
        and summary.get("empty") == statuses.count("empty")
        and summary.get("errors") == statuses.count("error")
        and (schema_version == 1 or manifest.get("events_manifest") == "form-events.json")
    )
    if not valid:
        raise SourceError("source_not_ready", "Manifest неполный или содержит ошибки/дубли")


def _event_error(message: str) -> None:
    raise SourceError("source_not_ready", f"form-events.json: {message}")


EVENT_COUNT_KEYS = (
    "event_records",
    "command_actions",
    "resolved",
    "reference_only",
    "unresolved",
    "unsupported_owners",
)


def _validate_binding_identity(binding: dict, entry: dict) -> None:
    if not isinstance(binding, dict):
        _event_error(f"Binding не является объектом у {entry['module_id']}")
    raw_path = binding.get("raw_path")
    owner_path = binding.get("owner_path")
    expected_id = entry["module_id"] + "#" + "/".join(map(str, raw_path))
    valid = (
        isinstance(raw_path, list)
        and all(type(index) is int and index >= 0 for index in raw_path)
        and isinstance(owner_path, list)
        and all(type(index) is int and index >= 0 for index in owner_path)
        and binding.get("binding_id") == expected_id
        and binding.get("binding_kind") in {"form_event", "control_event", "command_action", "unresolved"}
        and binding.get("owner_kind") in {"form", "control", "command", "unknown"}
        and isinstance(binding.get("owner_type"), str)
        and bool(binding["owner_type"])
        and binding.get("action_guid") == ACTION_GUID
        and binding.get("handler_module") == entry["shadow_path"]
        and binding.get("handler_resolution") == "not_checked"
        and binding.get("handler_extraction") in {"extracted", "malformed", "unsupported"}
        and binding.get("name_resolution") in {
            "verified_upp_8_3_24",
            "reference_only",
            "unknown",
            "ambiguous",
            "not_applicable",
        }
        and isinstance(binding.get("candidate_names"), list)
    )
    if not valid:
        _event_error(f"Некорректная binding identity у {entry['module_id']}")
    event_id = binding["event_id"] if "event_id" in binding else None
    if event_id is not None and (type(event_id) is not int or not 0 <= event_id <= 4294967295):
        _event_error(f"Некорректный event_id у {entry['module_id']}")
    if binding["binding_kind"] == "command_action":
        if event_id is not None or binding["name_resolution"] != "not_applicable":
            _event_error(f"Некорректный command action у {entry['module_id']}")
    elif event_id is None or binding["name_resolution"] == "not_applicable":
        _event_error(f"Некорректный event record у {entry['module_id']}")
    if binding["handler_extraction"] == "extracted":
        handler_path = binding.get("handler_path")
        if (
            not isinstance(binding.get("handler"), str)
            or not binding["handler"]
            or not isinstance(binding.get("handler_raw"), str)
            or not isinstance(handler_path, list)
            or not all(type(index) is int and index >= 0 for index in handler_path)
        ):
            _event_error(f"Некорректный handler evidence у {entry['module_id']}")
    if binding["name_resolution"] in {"verified_upp_8_3_24", "reference_only"}:
        evidence = binding.get("mapping_evidence")
        if not isinstance(binding.get("mapping_id"), str) or not isinstance(evidence, dict):
            _event_error(f"Нет mapping evidence у {entry['module_id']}")
        if evidence.get("evidence") != binding["name_resolution"]:
            _event_error(f"Mapping evidence не совпадает у {entry['module_id']}")


def _event_binding_counts(entry: dict) -> dict:
    counts = {key: 0 for key in EVENT_COUNT_KEYS}
    for binding in entry["bindings"]:
        _validate_binding_identity(binding, entry)
        if binding["event_id"] is not None and binding["binding_kind"] != "command_action":
            counts["event_records"] += 1
        if binding["binding_kind"] == "command_action":
            counts["command_actions"] += 1
        if binding["name_resolution"] == "verified_upp_8_3_24":
            counts["resolved"] += 1
        if binding["name_resolution"] == "reference_only":
            counts["reference_only"] += 1
        if binding["binding_kind"] == "unresolved":
            counts["unresolved"] += 1
        if binding["owner_kind"] == "unknown":
            counts["unsupported_owners"] += 1
    counts["complete"] = (
        entry["form_extension"] != "unknown"
        and counts["unresolved"] == 0
        and counts["reference_only"] == 0
    )
    return counts


def _validate_event_entry(entry: dict, module_entry: dict) -> None:
    if not isinstance(entry, dict):
        _event_error("entry должен быть объектом")
    bindings = entry.get("bindings")
    summary = entry.get("summary")
    form_hash = entry.get("form_member_sha256")
    valid = (
        entry.get("module_id") == module_entry.get("module_id")
        and entry.get("source_path") == module_entry.get("source_path")
        and entry.get("source_sha256") == module_entry.get("source_sha256")
        and entry.get("shadow_path") == module_entry.get("shadow_path")
        and entry.get("container_member") == "form"
        and isinstance(form_hash, str)
        and re.fullmatch(r"[0-9a-f]{64}", form_hash) is not None
        and entry.get("status") == "success"
        and entry.get("error") is None
        and entry.get("form_version") in SUPPORTED_FORM_VERSIONS
        and isinstance(bindings, list)
        and isinstance(summary, dict)
    )
    if not valid:
        _event_error(f"Несогласованная запись {entry.get('module_id')}")
    raw_paths = []
    for binding in bindings:
        raw_path = binding.get("raw_path") if isinstance(binding, dict) else None
        if not isinstance(raw_path, list) or not all(type(index) is int and index >= 0 for index in raw_path):
            _event_error(f"Некорректный raw_path у {entry['module_id']}")
        raw_paths.append(tuple(raw_path))
    if len(set(raw_paths)) != len(raw_paths):
        _event_error(f"Дубли raw_path у {entry['module_id']}")
    counts = _event_binding_counts(entry)
    for key in EVENT_COUNT_KEYS:
        if summary.get(key) != counts[key]:
            _event_error(f"{key} не совпадает с bindings")
    if summary.get("complete") is not counts["complete"]:
        _event_error("complete не совпадает с bindings")


def _validate_v3_binding(binding: dict, form_version: int) -> None:
    if binding["binding_kind"] == "command_action":
        return
    owner_type = binding["owner_type"]
    event_id = binding["event_id"]
    mapping_id = binding.get("mapping_id")
    versioned_control = (
        owner_type == "FieldHtml" and event_id in {2, 10, 11}
        or owner_type == "SelectField" and event_id in {10, 11}
    )
    versioned_mapping = mapping_id in {
        "control:FieldHtml:2",
        "control:FieldHtml:10",
        "control:FieldHtml:11",
        "control:SelectField:10",
        "control:SelectField:11",
    }
    contextual_table = isinstance(mapping_id, str) and mapping_id.startswith("control:Table:")
    if not (owner_type == "Table" or versioned_control or versioned_mapping or contextual_table):
        return
    candidates = _control_candidates(
        owner_type,
        event_id,
        form_version,
        binding.get("owner_data_guid"),
    )
    owner_context_valid = owner_type != "Table" or (
        binding.get("owner_data_kind") == TABLE_DATA_GUIDS.get(binding.get("owner_data_guid"))
    )
    if not candidates:
        valid = (
            mapping_id is None
            and binding.get("event_name") is None
            and binding.get("event_name_ru") is None
            and binding["name_resolution"] == "unknown"
            and binding.get("mapping_evidence") is None
            and owner_context_valid
        )
    else:
        expected = candidates[0]
        expected_evidence = expected["mapping_evidence"]
        evidence = binding.get("mapping_evidence")
        valid = (
            mapping_id == expected["mapping_id"]
            and binding.get("event_name") == expected["event_name"]
            and binding.get("event_name_ru") == expected["event_name_ru"]
            and binding["name_resolution"] == expected_evidence["evidence"]
            and isinstance(evidence, dict)
            and evidence.get("evidence") == expected_evidence["evidence"]
            and evidence.get("golden") == expected_evidence.get("golden")
            and owner_context_valid
        )
    if not valid:
        _event_error("Mapping v3 binding не совпадает с активным reference/owner context")


def validate_event_manifest(
    modules: dict,
    events: dict,
    generation_id: str,
    check_mapping: bool = True,
) -> None:
    entries = events.get("entries")
    summary = events.get("summary")
    if not isinstance(entries, list) or not isinstance(summary, dict):
        _event_error("Нет entries/summary")
    provenance = events.get("mapping_provenance")
    valid_header = (
        modules.get("schema_version") == 2
        and events.get("schema_version") == 1
        and events.get("generation_id") == generation_id
        and events.get("ok") is True
        and isinstance(events.get("mapping_version"), str)
        and isinstance(provenance, dict)
        and isinstance(provenance.get("revision"), str)
    )
    if not valid_header:
        _event_error("Некорректные schema/generation/ok/mapping")
    if check_mapping and (
        events["mapping_version"] != MAPPING_VERSION
        or provenance["revision"] != MAPPING_PROVENANCE["revision"]
    ):
        _event_error("Активный mapping не совпадает с manifest")
    module_entries = {entry["module_id"]: entry for entry in modules["entries"]}
    if len(entries) != len(module_entries) or summary.get("forms") != len(entries):
        _event_error("Количество форм не совпадает с form-modules.json")
    if summary.get("errors") != 0 or modules.get("event_summary") != summary:
        _event_error("Ошибки extraction или смешанные summary")
    count_keys = EVENT_COUNT_KEYS
    totals = {key: 0 for key in count_keys}
    for entry in entries:
        module_id = entry.get("module_id") if isinstance(entry, dict) else None
        if module_id not in module_entries:
            _event_error("Лишняя или повторная форма")
        _validate_event_entry(entry, module_entries[module_id])
        if check_mapping:
            for binding in entry["bindings"]:
                _validate_v3_binding(binding, entry["form_version"])
        for key in count_keys:
            value = entry["summary"].get(key)
            if type(value) is not int or value < 0:
                _event_error(f"Некорректный счётчик {key}")
            totals[key] += value
    if {entry["source_path"] for entry in entries} != {entry["source_path"] for entry in modules["entries"]}:
        _event_error("Набор source_path не совпадает")
    if any(summary.get(key) != totals[key] for key in count_keys):
        _event_error("Счётчики не совпадают с entries")
    expected_complete = all(entry["summary"].get("complete") is True for entry in entries)
    if summary.get("complete") is not expected_complete:
        _event_error("Некорректный complete")


def _metadata_inventory(source_root: Path) -> dict:
    rows = [
        (relative.as_posix(), stat.st_size, stat.st_mtime_ns)
        for _, relative, stat in _walk_source(source_root)
    ]
    return {"inventory_count": len(rows), "inventory_hash": _canonical_hash(rows)}


def _parse_error_count(output: str) -> int:
    match = re.search(r"с ошибками разбора:\s*(\d+)", output)
    if not match:
        raise SourceError("source_provider_error", "Gyrfalcon scan не вернул parse count")
    return int(match.group(1))


def _parse_evidence_hashes(root: Path, review: dict) -> dict:
    evidence = review.get("evidence")
    hashes = review.get("evidence_sha256")
    if not isinstance(evidence, list) or not evidence or not isinstance(hashes, dict):
        raise SourceError("parse_review_required", "parse-review.json не содержит evidence hashes")
    if set(hashes) != set(evidence):
        raise SourceError("parse_review_required", "Evidence names и hashes не совпадают")
    for relative in evidence:
        path = PurePosixPath(relative) if isinstance(relative, str) else PurePosixPath()
        if path.is_absolute() or ".." in path.parts:
            raise SourceError("parse_review_required", "Недопустимый evidence path")
        expected = hashes.get(relative)
        if not isinstance(expected, str) or re.fullmatch(r"[0-9a-f]{64}", expected) is None:
            raise SourceError("parse_review_required", "Некорректный evidence hash")
        evidence_path = root.joinpath(*path.parts)
        if not evidence_path.is_file() or file_sha256(evidence_path) != expected:
            raise SourceError("parse_review_required", f"Evidence не совпадает: {relative}")
    return hashes


def _parse_coverage(root: Path, total_errors: int, source_fingerprint: str) -> dict:
    new_errors = total_errors
    if total_errors == 0:
        return {
            "baseline_errors": 0,
            "total_errors": 0,
            "new_errors": 0,
            "reviewed": True,
            "full_ast": True,
            "source_fingerprint": source_fingerprint,
            "evidence": [],
            "evidence_sha256": {},
        }
    try:
        review = json.loads((root / "parse-review.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceError(
            "parse_review_required",
            f"Parse errors требуют review: {total_errors}",
        ) from exc
    valid = (
        review.get("baseline_errors") == 0
        and review.get("total_errors") == total_errors
        and review.get("new_errors") == new_errors
        and review.get("reviewed") is True
        and review.get("full_ast") is False
        and review.get("source_fingerprint") == source_fingerprint
    )
    if not valid:
        raise SourceError("parse_review_required", "parse-review.json не подтверждает scan/source")
    evidence_hashes = _parse_evidence_hashes(root, review)
    return {
        "baseline_errors": 0,
        "total_errors": total_errors,
        "new_errors": new_errors,
        "reviewed": True,
        "full_ast": False,
        "source_fingerprint": source_fingerprint,
        "evidence": review["evidence"],
        "evidence_sha256": evidence_hashes,
    }


PROJECTION_STATE_NAME = ".projection.json"


def _save_projection_state(building_dir: Path, projection: dict) -> dict:
    record = {
        **projection,
        "projection_state": collect_inventory(building_dir / "source"),
    }
    (building_dir / PROJECTION_STATE_NAME).write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return record


def _load_projection_state(final_root: Path) -> dict:
    record = _read_json(final_root / PROJECTION_STATE_NAME)
    if not isinstance(record.get("projection_state"), dict):
        raise SourceError("source_not_ready", "Поколение не содержит projection inventory")
    return record


def _verify_projection_state(config: UppConfig, final_root: Path, projection: dict) -> dict:
    record = _load_projection_state(final_root)
    verify_inventory(projection, record)
    verify_inventory(record, collect_inventory(config.source_dump))
    verify_inventory(
        record["projection_state"], collect_inventory(final_root / "source")
    )
    return record


class GenerationStore:
    def __init__(self, work_root: Path):
        self.work_root = work_root
        self.generations = work_root / "generations"
        self.pointer = work_root / "current.json"

    def begin(self) -> Path:
        return new_building_dir(self.work_root)

    def _load_generation(self, generation_id: str, root: Path) -> GenerationRef:
        manifest_path = root / "form-modules.json"
        index_path = root / "index.json"
        db_path = root / "gyrfalcon.db"
        source_root = root / "source"
        if not source_root.is_dir() or not db_path.is_file():
            raise SourceError("source_not_ready", "Поколение не содержит source/DB")
        manifest = _read_json(manifest_path)
        index = _read_json(index_path)
        _validate_manifest(manifest, generation_id)
        events_path = None
        event_summary = None
        if manifest["schema_version"] == 2:
            events_path = root / manifest["events_manifest"]
            if not events_path.is_file():
                raise SourceError("source_not_ready", f"Нет form-events.json: {events_path}")
            if index.get("events_manifest_sha256") != file_sha256(events_path):
                raise SourceError("source_not_ready", "form-events.json изменился после активации")
            event_summary = _read_json(events_path)
            validate_event_manifest(manifest, event_summary, generation_id, check_mapping=False)
            event_summary = event_summary["summary"]
        fingerprint = manifest.get("source_fingerprint")
        valid = (
            fingerprint
            and manifest.get("deep_hash_verified") is True
            and index.get("schema_version") == manifest["schema_version"]
            and index.get("generation_id") == generation_id
            and index.get("source_fingerprint") == fingerprint
            and index.get("inventory_count") == manifest.get("inventory_count")
            and index.get("inventory_hash") == manifest.get("inventory_hash")
            and index.get("deep_hash_verified") is True
            and (
                manifest["schema_version"] == 1
                or (
                    index.get("event_coverage") in ("partial", "covered")
                    and index.get("event_coverage_details") == event_summary
                )
            )
        )
        if not valid:
            raise SourceError("source_not_ready", "Смешанные артефакты поколения")
        return GenerationRef(
            generation_id=generation_id,
            root=root,
            source_root=source_root,
            source_fingerprint=fingerprint,
            manifest_path=manifest_path,
            index_path=index_path,
            db_path=db_path,
            events_path=events_path,
        )

    def build(self, config: UppConfig, building_dir: Path) -> GenerationRef:
        generation_id = _generation_id(building_dir)
        if building_dir.resolve().parent != self.generations.resolve():
            raise SourceError("source_not_ready", "Building dir вне generations")
        manifest_path = building_dir / "form-modules.json"
        manifest = _read_json(manifest_path)
        _validate_manifest(manifest, generation_id)
        event_summary = None
        if manifest["schema_version"] == 2:
            event_manifest = _read_json(building_dir / manifest["events_manifest"])
            validate_event_manifest(manifest, event_manifest, generation_id)
            event_summary = event_manifest["summary"]
        final_root = self.generations / generation_id
        if final_root.exists():
            raise SourceError("source_not_ready", "Поколение уже существует")
        projection = create_projection(config, building_dir)
        _save_projection_state(building_dir, projection)
        building_dir.rename(final_root)
        manifest_path = final_root / "form-modules.json"
        subprocess.run(
            [
                str(config.gyrfalcon),
                "build",
                str(final_root / "source"),
                "--out",
                str(final_root / "gyrfalcon.db"),
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        scan = subprocess.run(
            [str(config.gyrfalcon), "scan", str(final_root / "source")],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return self._finalize_build(
            config,
            final_root,
            generation_id,
            manifest,
            event_summary,
            projection,
            _parse_error_count(scan.stdout),
        )

    def _finalize_build(
        self,
        config: UppConfig,
        final_root: Path,
        generation_id: str,
        manifest: dict,
        event_summary: dict | None,
        projection: dict,
        total_errors: int,
    ) -> GenerationRef:
        manifest_path = final_root / "form-modules.json"
        _verify_projection_state(config, final_root, projection)
        parse_coverage = _parse_coverage(
            final_root,
            total_errors,
            projection["source_fingerprint"],
        )
        before = {
            key: projection[key]
            for key in ("inventory_count", "inventory_hash", "source_fingerprint")
        }
        manifest.update(before, deep_hash_verified=True, ok=True)
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        index = {
            "schema_version": manifest["schema_version"],
            "generation_id": generation_id,
            "built_at": datetime.now(timezone.utc).isoformat(),
            **before,
            "deep_hash_verified": True,
            "extraction_coverage": _extraction_coverage(manifest["summary"]),
            "parse_coverage": parse_coverage,
        }
        if event_summary is not None:
            complete = event_summary["complete"] is True and all(
                event_summary[key] == 0
                for key in ("errors", "unresolved", "unsupported_owners", "reference_only")
            )
            index.update(
                event_coverage="covered" if complete else "partial",
                event_coverage_details=event_summary,
                events_manifest_sha256=file_sha256(final_root / manifest["events_manifest"]),
            )
        (final_root / "index.json").write_text(
            json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        ref = self._load_generation(generation_id, final_root)
        self.work_root.mkdir(parents=True, exist_ok=True)
        temporary = self.pointer.with_name(f".{self.pointer.name}.{uuid4().hex}.tmp")
        temporary.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "generation_id": generation_id,
                    "activated_at": datetime.now(timezone.utc).isoformat(),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        os.replace(temporary, self.pointer)
        return ref

    def resume(self, config: UppConfig, generation_id: str) -> GenerationRef:
        valid = (
            isinstance(generation_id, str)
            and bool(generation_id.strip())
            and len(generation_id) <= 128
            and Path(generation_id).name == generation_id
        )
        if not valid:
            raise SourceError("source_not_ready", "Некорректный generation_id")
        final_root = self.generations / generation_id
        if not final_root.is_dir() or not (final_root / "gyrfalcon.db").is_file():
            raise SourceError("source_not_ready", "Поколение не содержит source/DB")
        if (final_root / "index.json").exists():
            raise SourceError("source_not_ready", "Поколение уже финализировано")
        manifest = _read_json(final_root / "form-modules.json")
        _validate_manifest(manifest, generation_id)
        event_summary = None
        if manifest["schema_version"] == 2:
            event_manifest = _read_json(final_root / manifest["events_manifest"])
            validate_event_manifest(manifest, event_manifest, generation_id)
            event_summary = event_manifest["summary"]
        projection = _load_projection_state(final_root)
        _verify_projection_state(config, final_root, projection)
        scan = subprocess.run(
            [str(config.gyrfalcon), "scan", str(final_root / "source")],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return self._finalize_build(
            config,
            final_root,
            generation_id,
            manifest,
            event_summary,
            projection,
            _parse_error_count(scan.stdout),
        )

    def get(self, generation_id: str) -> GenerationRef:
        valid = (
            isinstance(generation_id, str)
            and bool(generation_id.strip())
            and len(generation_id) <= 128
            and Path(generation_id).name == generation_id
        )
        if not valid:
            raise SourceError("source_not_ready", "Некорректный generation_id")
        root = self.generations / generation_id
        if not root.is_dir():
            raise SourceError("generation_not_found", f"Поколение не найдено: {generation_id}")
        return self._load_generation(generation_id, root)

    def current(self) -> GenerationRef:
        pointer = _read_json(self.pointer)
        if pointer.get("schema_version") != 1 or not pointer.get("generation_id"):
            raise SourceError("source_not_ready", "Некорректный current.json")
        return self.get(pointer["generation_id"])

    def status(
        self,
        config: UppConfig,
        deep: bool = False,
        generation: GenerationRef | None = None,
    ) -> dict:
        ref = generation if generation is not None else self.current()
        manifest = _read_json(ref.manifest_path)
        index = _read_json(ref.index_path)
        if deep:
            current = collect_inventory(config.source_dump)
            keys = ("inventory_count", "inventory_hash", "source_fingerprint")
        else:
            current = _metadata_inventory(config.source_dump)
            keys = ("inventory_count", "inventory_hash")
        fresh = all(manifest.get(key) == current[key] for key in keys)
        result = {
            "ok": fresh,
            "generation_id": ref.generation_id,
            "source_fingerprint": manifest["source_fingerprint"],
            "bridge_freshness": "fresh" if fresh else "stale",
            "content_verified_at_build": manifest["deep_hash_verified"],
            "current_check": "deep" if deep else "metadata",
            "extraction_coverage": _extraction_coverage(manifest["summary"]),
            "parse_coverage": index["parse_coverage"],
            "event_coverage": index.get("event_coverage", "not_covered"),
            "gyrfalcon_freshness": "not_queried",
            "partial": not fresh,
        }
        if "event_coverage_details" in index:
            result["event_coverage_details"] = index["event_coverage_details"]
        if not fresh:
            result["warning"] = "Исходная выгрузка изменилась после активации поколения"
        return result


ALLOWED_GYRFALCON_TOOLS = {"list_projects", "coverage", "object", "callers", "impact", "read"}
OBJECT_PARTS = {
    "attributes",
    "synonyms",
    "predefined",
    "enum_values",
    "movements",
    "based_on",
    "basis_for",
    "forms",
    "modules",
    "rights",
    "options",
    "subscriptions",
    "scheduled_jobs",
}
PATH_COLUMNS = {"via", "rel_path", "module", "file", "handler_module"}


def _required_string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise SourceError("invalid_source_request", f"Недопустимое значение {field}")
    return value


def _bounded_int(value: object, field: str, minimum: int, maximum: int | None = None) -> int:
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise SourceError("invalid_source_request", f"Недопустимое значение {field}")
    return value


def _json_chars(value: dict) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def _walk_bsl_source(source_root: Path):
    source_root = source_root.resolve()
    _reject_link(source_root)
    for dirpath, dirnames, filenames in os.walk(source_root, followlinks=False):
        current = Path(dirpath)
        dirnames.sort()
        for dirname in dirnames:
            _reject_link(current / dirname)
        for filename in sorted(filenames):
            path = current / filename
            if path.suffix.lower() != ".bsl":
                continue
            _reject_link(path)
            yield path, path.relative_to(source_root)


def _gyrfalcon_error(text: str) -> dict:
    normalized = text.casefold()
    if "метод" in normalized and "не найден в индексе" in normalized:
        return {"found": False, "error": text}
    raise SourceError("source_provider_error", f"Gyrfalcon: {text[:2000]}")


def gyrfalcon_stdio_parameters(config: UppConfig, generation: GenerationRef) -> StdioServerParameters:
    from .bsl import sanitized_env

    env = {
        name: value
        for name, value in sanitized_env().items()
        if name.upper() != config.password_env.upper()
    }
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    return StdioServerParameters(
        command=str(config.gyrfalcon),
        args=["serve", "--db", str(generation.db_path), "--profile", "all"],
        cwd=str(config.source_work),
        env=env,
    )


class GyrfalconClient:
    def __init__(self, config: UppConfig, generation: GenerationRef):
        self.config = config
        self.generation = generation

    def call(self, tool: str, arguments: dict) -> dict:
        if tool not in ALLOWED_GYRFALCON_TOOLS or not isinstance(arguments, dict):
            raise SourceError("invalid_source_request", "Недопустимый Gyrfalcon tool/arguments")
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                return executor.submit(asyncio.run, self._call(tool, arguments)).result()
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError("source_provider_error", f"Gyrfalcon: {exc}") from exc

    async def _call(self, tool: str, arguments: dict) -> dict:
        parameters = gyrfalcon_stdio_parameters(self.config, self.generation)
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.call_tool(tool, arguments)
        text = "".join(
            item.text for item in response.content if getattr(item, "type", None) == "text"
        )
        if response.isError:
            return _gyrfalcon_error(text)
        if response.structuredContent is not None:
            result = response.structuredContent
        else:
            try:
                result = json.loads(text)
            except json.JSONDecodeError as exc:
                raise SourceError("source_provider_error", "Gyrfalcon вернул не-JSON envelope") from exc
        if not isinstance(result, dict):
            raise SourceError("source_provider_error", "Gyrfalcon вернул ошибку envelope")
        return result


class SourceProvider:
    def __init__(self, store, config: UppConfig, client_factory=GyrfalconClient):
        self.store = store
        self.config = config
        self.client_factory = client_factory

    def _guard(self, operation) -> dict:
        try:
            return operation()
        except SourceError as exc:
            return {"ok": False, "code": exc.code, "error": str(exc)}
        except (TypeError, ValueError) as exc:
            return {"ok": False, "code": "invalid_source_request", "error": str(exc)}
        except (OSError, RuntimeError) as exc:
            return {"ok": False, "code": "source_provider_error", "error": str(exc)}

    def _client(self, generation: GenerationRef):
        return self.client_factory(self.config, generation)

    def _provenance(self, path: str, generation: GenerationRef, entries: dict) -> dict:
        normalized = path.replace("\\", "/")
        entry = entries.get(normalized)
        if entry is None:
            return {"origin": "dump", "generation_id": generation.generation_id}
        return {
            "origin": "ordinary_form",
            "module_id": entry["module_id"],
            "source_path": entry["source_path"],
            "container_member": "module",
            "source_sha256": entry.get("source_sha256"),
            "module_sha256": entry.get("module_sha256"),
            "generation_id": generation.generation_id,
        }

    def _adapt_table(self, table: dict, generation: GenerationRef, entries: dict) -> dict:
        result = dict(table)
        columns = list(table["columns"])
        rows = [list(row) for row in table["rows"]]
        for path_column in PATH_COLUMNS.intersection(columns):
            index = table["columns"].index(path_column)
            columns.append(f"{path_column}_provenance")
            for row in rows:
                value = row[index] if index < len(row) else None
                row.append(
                    self._provenance(value, generation, entries)
                    if isinstance(value, str) and value
                    else None
                )
        result["columns"] = columns
        result["rows"] = rows
        return result

    def _adapt_value(self, value, generation: GenerationRef, entries: dict):
        if isinstance(value, dict):
            if isinstance(value.get("columns"), list) and isinstance(value.get("rows"), list):
                return self._adapt_table(value, generation, entries)
            result = {
                key: self._adapt_value(item, generation, entries)
                for key, item in value.items()
            }
            if isinstance(result.get("module"), str):
                result["module_provenance"] = self._provenance(
                    result["module"], generation, entries
                )
            return result
        if isinstance(value, list):
            return [self._adapt_value(item, generation, entries) for item in value]
        return value

    def _adapt(self, response: dict, generation: GenerationRef) -> dict:
        manifest = _read_json(generation.manifest_path)
        entries = {
            entry["shadow_path"]: entry
            for entry in manifest.get("entries", [])
            if entry.get("status") != "error" and entry.get("shadow_path")
        }
        return self._adapt_value(response, generation, entries)

    def _source_line(
        self,
        generation: GenerationRef,
        path: object,
        line: object,
        cache: dict | None = None,
    ) -> tuple[str | None, bool]:
        if not isinstance(path, str) or type(line) is not int or line < 1:
            return None, False
        relative = PurePosixPath(path.replace("\\", "/"))
        if relative.is_absolute() or ".." in relative.parts:
            return None, False
        if cache is None:
            cache = {}
        key = relative.as_posix()
        if key not in cache:
            source_path = generation.source_root.joinpath(*relative.parts)
            try:
                cache[key] = windows_long_path(source_path).read_text(
                    encoding="utf-8-sig"
                ).splitlines()
            except OSError:
                cache[key] = []
        lines = cache[key]
        if line > len(lines):
            return None, False
        text = lines[line - 1]
        return text[:512], len(text) > 512

    def _edge_evidence(self, result: dict, generation: GenerationRef, direction: str, depth: int) -> None:
        callees = result.get("callees")
        if isinstance(callees, dict) and "columns" in callees and "rows" in callees:
            direct = direction == "out" and depth == 1
            cache = {}
            via_index = callees["columns"].index("via") if "via" in callees["columns"] else None
            line_index = callees["columns"].index("line") if "line" in callees["columns"] else None
            callees["columns"].extend(["source_text", "source_text_truncated", "line_role"])
            for row in callees["rows"]:
                via = row[via_index] if via_index is not None and via_index < len(row) else None
                line = row[line_index] if line_index is not None and line_index < len(row) else None
                text, truncated = (
                    self._source_line(generation, via, line, cache)
                    if direct
                    else (None, False)
                )
                row.extend([text, truncated, "call_site" if direct else None])
        callers = result.get("callers")
        if isinstance(callers, dict) and "columns" in callers and "rows" in callers:
            callers["columns"].append("line_role")
            for row in callers["rows"]:
                row.append("caller_declaration")

    def status(self, deep: bool = False) -> dict:
        def operation():
            if type(deep) is not bool:
                raise SourceError("invalid_source_request", "Недопустимое значение deep")
            generation = self.store.current()
            result = self.store.status(self.config, deep=deep, generation=generation)
            client = self._client(generation)
            projects = client.call("list_projects", {})
            coverage = client.call("coverage", {})
            result["gyrfalcon_freshness"] = projects
            result["gyrfalcon_coverage"] = coverage
            freshness = json.dumps([projects, coverage], ensure_ascii=False).casefold()
            if "индекс отстал" in freshness:
                result.update(
                    ok=False,
                    partial=True,
                    warning="Gyrfalcon: индекс отстал; требуется полная пересборка",
                )
            return result

        return self._guard(operation)

    def object(self, name: str, parts=None, category=None) -> dict:
        def operation():
            arguments = {"name": _required_string(name, "name")}
            if parts is not None:
                if not isinstance(parts, list) or any(
                    not isinstance(part, str) or part not in OBJECT_PARTS
                    for part in parts
                ):
                    raise SourceError("invalid_source_request", "Недопустимое значение parts")
                arguments["parts"] = parts
            if category is not None:
                arguments["category"] = _required_string(category, "category")
            generation = self.store.current()
            response = self._client(generation).call("object", arguments)
            return self._adapt(response, generation)

        return self._guard(operation)

    def callers(
        self,
        method: str,
        module: str | None = None,
        direction: str = "in",
        depth: int = 1,
        limit: int = 100,
    ) -> dict:
        def operation():
            selected_direction = _required_string(direction, "direction")
            arguments = {
                "method": _required_string(method, "method"),
                "direction": selected_direction,
                "depth": _bounded_int(depth, "depth", 1, 5),
                "limit": _bounded_int(limit, "limit", 1, 200),
            }
            if selected_direction not in {"in", "out", "both"}:
                raise SourceError("invalid_source_request", "Недопустимое значение direction")
            if module is not None:
                arguments["module"] = _required_string(module, "module")
            generation = self.store.current()
            response = self._client(generation).call("callers", arguments)
            result = self._adapt(response, generation)
            self._edge_evidence(result, generation, selected_direction, depth)
            return result

        return self._guard(operation)

    def impact(self, symbol: str, kind: str = "auto", depth: int = 1, limit: int = 100) -> dict:
        def operation():
            selected_kind = _required_string(kind, "kind")
            arguments = {
                "symbol": _required_string(symbol, "symbol"),
                "kind": selected_kind,
                "depth": _bounded_int(depth, "depth", 1, 5),
                "limit": _bounded_int(limit, "limit", 1, 200),
            }
            if selected_kind not in {"auto", "method", "object"}:
                raise SourceError("invalid_source_request", "Недопустимое значение kind")
            generation = self.store.current()
            response = self._client(generation).call("impact", arguments)
            return self._adapt(response, generation)

        return self._guard(operation)

    def search_objects(
        self,
        name: str,
        category: str | None = None,
        generation_id: str | None = None,
        offset: int = 0,
        limit: int = 100,
        max_chars: int = 20000,
    ) -> dict:
        def operation():
            selected_name = _required_string(name, "name")
            if category is not None:
                _required_string(category, "category")
            if generation_id is not None:
                _required_string(generation_id, "generation_id")
                if len(generation_id) > 128 or Path(generation_id).name != generation_id:
                    raise SourceError("invalid_source_request", "Недопустимое значение generation_id")
            _bounded_int(offset, "offset", 0)
            _bounded_int(limit, "limit", 1, 200)
            _bounded_int(max_chars, "max_chars", 1, 100000)
            generation = self.store.get(generation_id) if generation_id is not None else self.store.current()
            try:
                connection = sqlite3.connect(generation.db_path.as_uri() + "?mode=ro", uri=True)
                try:
                    rows = connection.execute(
                        "SELECT object_name, category, synonym, file FROM object_synonyms ORDER BY object_name, category"
                    ).fetchall()
                finally:
                    connection.close()
            except sqlite3.Error as exc:
                raise SourceError("source_provider_error", f"SQLite object_synonyms: {exc}") from exc
            needle = selected_name.casefold()
            category_needle = category.casefold() if category else None
            matches = []
            for object_name, object_category, synonym, source_file in rows:
                if category_needle is not None and object_category.casefold() != category_needle:
                    continue
                normalized_name = object_name.casefold()
                normalized_synonym = synonym.casefold()
                if normalized_name == needle:
                    score, match = 100, "name_exact"
                elif normalized_synonym == needle:
                    score, match = 90, "synonym_exact"
                elif normalized_name.startswith(needle):
                    score, match = 80, "name_prefix"
                elif normalized_synonym.startswith(needle):
                    score, match = 70, "synonym_prefix"
                elif needle in normalized_name:
                    score, match = 60, "name_contains"
                elif needle in normalized_synonym:
                    score, match = 50, "synonym_contains"
                else:
                    continue
                matches.append({
                    "name": object_name,
                    "category": object_category,
                    "synonym": synonym,
                    "source_file": source_file,
                    "score": score,
                    "match": match,
                })
            matches.sort(key=lambda row: (-row["score"], row["name"].casefold(), row["category"].casefold()))
            base = {
                "ok": True,
                "found": bool(matches),
                "generation_id": generation.generation_id,
                "matched": len(matches),
                "offset": offset,
            }
            result = {**base, "results": [], "next_offset": offset, "truncated": False}
            selected = matches[offset : offset + limit]
            for match in selected:
                result["results"].append(match)
                result["next_offset"] = offset + len(result["results"])
                result["truncated"] = result["next_offset"] < len(matches)
                if _json_chars(result) > max_chars:
                    result["results"].pop()
                    break
            if selected and not result["results"]:
                result["results"] = [selected[0]]
                required = _json_chars(result)
                result["next_offset"] = offset
                result["truncated"] = offset < len(matches)
                return {
                    **result,
                    "ok": False,
                    "code": "invalid_source_request",
                    "error": "max_chars слишком мал для целой записи search_objects",
                    "required_max_chars": required,
                }
            result["next_offset"] = offset + len(result["results"])
            result["truncated"] = result["next_offset"] < len(matches)
            return result

        return self._guard(operation)

    def search(
        self,
        query: str,
        module: str | None = None,
        case_sensitive: bool = False,
        generation_id: str | None = None,
        offset: int = 0,
        limit: int = 100,
        max_chars: int = 20000,
    ) -> dict:
        def operation():
            selected_query = _required_string(query, "query")
            if module is not None:
                _required_string(module, "module")
            if type(case_sensitive) is not bool:
                raise SourceError("invalid_source_request", "Недопустимое значение case_sensitive")
            if generation_id is not None:
                _required_string(generation_id, "generation_id")
                if len(generation_id) > 128 or Path(generation_id).name != generation_id:
                    raise SourceError("invalid_source_request", "Недопустимое значение generation_id")
            _bounded_int(offset, "offset", 0)
            _bounded_int(limit, "limit", 1, 200)
            _bounded_int(max_chars, "max_chars", 1, 100000)
            generation = self.store.get(generation_id) if generation_id is not None else self.store.current()
            manifest = _read_json(generation.manifest_path)
            entries = {
                entry["shadow_path"]: entry
                for entry in manifest.get("entries", [])
                if entry.get("status") != "error" and entry.get("shadow_path")
            }
            needle = selected_query if case_sensitive else selected_query.casefold()
            module_needle = module if case_sensitive else module.casefold() if module else None
            matches = []
            files_searched = 0
            for path, relative in _walk_bsl_source(generation.source_root):
                module_path = relative.as_posix()
                module_haystack = module_path if case_sensitive else module_path.casefold()
                if module_needle is not None and module_needle not in module_haystack:
                    continue
                text = windows_long_path(path).read_text(encoding="utf-8-sig")
                files_searched += 1
                for line_number, line in enumerate(text.splitlines(), start=1):
                    haystack = line if case_sensitive else line.casefold()
                    if needle not in haystack:
                        continue
                    matches.append({
                        "module": module_path,
                        "line": line_number,
                        "text": line[:512],
                        "text_truncated": len(line) > 512,
                        "provenance": self._provenance(module_path, generation, entries),
                    })
            base = {
                "ok": True,
                "found": bool(matches),
                "generation_id": generation.generation_id,
                "matched": len(matches),
                "files_searched": files_searched,
                "read_status_complete": True,
                "offset": offset,
            }
            result = {**base, "results": [], "next_offset": offset, "truncated": False}
            selected = matches[offset : offset + limit]
            for match in selected:
                result["results"].append(match)
                result["next_offset"] = offset + len(result["results"])
                result["truncated"] = result["next_offset"] < len(matches)
                if _json_chars(result) > max_chars:
                    result["results"].pop()
                    break
            if selected and not result["results"]:
                result["results"] = [selected[0]]
                required = _json_chars(result)
                result["next_offset"] = offset
                result["truncated"] = offset < len(matches)
                return {
                    **result,
                    "ok": False,
                    "code": "invalid_source_request",
                    "error": "max_chars слишком мал для целой записи search",
                    "required_max_chars": required,
                }
            result["next_offset"] = offset + len(result["results"])
            result["truncated"] = result["next_offset"] < len(matches)
            return result

        return self._guard(operation)

    def _event_bindings(
        self,
        generation: GenerationRef,
        module: str,
        owner: str | None,
        handler: str | None,
        kind: str | None,
    ) -> tuple[dict, dict | None, list[dict]]:
        manifest = _read_json(generation.events_path)
        normalized = module.replace("\\", "/")
        entry = next(
            (
                candidate
                for candidate in manifest.get("entries", [])
                if candidate.get("shadow_path") == normalized
            ),
            None,
        )
        if entry is None:
            return manifest, None, []
        bindings = []
        for binding in entry.get("bindings", []):
            if owner is not None and binding.get("owner_name") != owner:
                continue
            if handler is not None and binding.get("handler") != handler:
                continue
            if kind is not None and binding.get("binding_kind") != kind:
                continue
            row = dict(binding)
            row["source_sha256"] = entry.get("source_sha256")
            bindings.append(row)
        return manifest, entry, bindings

    def _event_page(
        self,
        base: dict,
        selected: list[dict],
        offset: int,
        matched: int,
        max_chars: int,
    ) -> dict:
        result = {**base, "bindings": [], "next_offset": offset, "truncated": False}
        for binding in selected:
            result["bindings"].append(binding)
            result["next_offset"] = offset + len(result["bindings"])
            result["truncated"] = result["next_offset"] < matched
            if _json_chars(result) > max_chars:
                result["bindings"].pop()
                break
        if selected and not result["bindings"]:
            result["bindings"] = [selected[0]]
            result["next_offset"] = offset
            result["truncated"] = result["next_offset"] < matched
            required = _json_chars(result)
            return {
                **result,
                "ok": False,
                "code": "invalid_source_request",
                "error": "max_chars слишком мал для целой binding",
                "required_max_chars": required,
            }
        result["next_offset"] = offset + len(result["bindings"])
        result["truncated"] = result["next_offset"] < matched
        return result

    def events(
        self,
        module: str,
        owner: str | None = None,
        handler: str | None = None,
        kind: str | None = None,
        generation_id: str | None = None,
        offset: int = 0,
        limit: int = 100,
        max_chars: int = 20000,
    ) -> dict:
        def operation():
            selected_module = _required_string(module, "module")
            if owner is not None:
                _required_string(owner, "owner")
            if handler is not None:
                _required_string(handler, "handler")
            if kind is not None and kind not in {
                "form_event",
                "control_event",
                "command_action",
                "unresolved",
            }:
                raise SourceError("invalid_source_request", "Недопустимое значение kind")
            if generation_id is not None:
                _required_string(generation_id, "generation_id")
                if len(generation_id) > 128 or Path(generation_id).name != generation_id:
                    raise SourceError("invalid_source_request", "Недопустимое значение generation_id")
            _bounded_int(offset, "offset", 0)
            _bounded_int(limit, "limit", 1, 200)
            _bounded_int(max_chars, "max_chars", 1, 100000)
            generation = self.store.get(generation_id) if generation_id is not None else self.store.current()
            if generation.events_path is None:
                raise SourceError("events_not_covered", "Поколение не содержит form-events.json")
            manifest, entry, bindings = self._event_bindings(
                generation, selected_module, owner, handler, kind
            )
            base = {
                "ok": True,
                "found": entry is not None,
                "generation_id": generation.generation_id,
                "module_id": entry.get("module_id") if entry else None,
                "source_path": entry.get("source_path") if entry else None,
                "source_sha256": entry.get("source_sha256") if entry else None,
                "mapping_version": manifest.get("mapping_version"),
                "summary": entry.get("summary", {}) if entry else manifest.get("summary", {}),
                "matched": len(bindings),
                "offset": offset,
            }
            selected = bindings[offset : offset + limit]
            return self._event_page(base, selected, offset, len(bindings), max_chars)

        return self._guard(operation)

    def read(
        self,
        module: str,
        method: str | None = None,
        offset: int = 0,
        limit: int = 100,
        max_chars: int = 20000,
    ) -> dict:
        def operation():
            arguments = {"module": _required_string(module, "module")}
            if method is not None:
                arguments["method"] = _required_string(method, "method")
            _bounded_int(offset, "offset", 0)
            _bounded_int(limit, "limit", 1, 200)
            _bounded_int(max_chars, "max_chars", 1, 100000)
            generation = self.store.current()
            response = self._client(generation).call("read", arguments)
            result = self._adapt(response, generation)
            if method is not None and isinstance(result.get("body"), str):
                body = result["body"]
                result["body"] = body[offset : offset + max_chars]
                result["returned_chars"] = len(result["body"])
                result["next_offset"] = offset + result["returned_chars"]
                result["truncated"] = result["next_offset"] < len(body)
            elif isinstance(result.get("methods"), dict) and "rows" in result["methods"]:
                rows = result["methods"]["rows"]
                total = len(rows)
                selected = rows[offset : offset + limit]
                result["methods"]["rows"] = []
                for row in selected:
                    result["methods"]["rows"].append(row)
                    result["next_offset"] = offset + len(result["methods"]["rows"])
                    result["truncated"] = result["next_offset"] < total
                    if _json_chars(result) > max_chars:
                        result["methods"]["rows"].pop()
                        break
                if selected and not result["methods"]["rows"]:
                    result["methods"]["rows"] = [selected[0]]
                    result["next_offset"] = offset + 1
                    result["truncated"] = result["next_offset"] < total
                    return {
                        "ok": False,
                        "code": "invalid_source_request",
                        "error": "max_chars слишком мал для целой записи методов",
                        "required_max_chars": _json_chars(result),
                    }
                result["next_offset"] = offset + len(result["methods"]["rows"])
                result["truncated"] = result["next_offset"] < total
            return result

        return self._guard(operation)
