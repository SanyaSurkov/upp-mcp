from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import tempfile
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


def windows_long_path(path: Path) -> Path:
    resolved = path.resolve()
    text = str(resolved)
    if os.name == "nt" and not text.startswith("\\\\?\\"):
        return Path("\\\\?\\" + text)
    return resolved


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _new_entries(source_root: Path, source_path: Path, include_events: bool) -> tuple[dict, dict | None]:
    relative = source_path.relative_to(source_root)
    shadow_relative = relative.parent / "Form" / "Module.bsl"
    module_id = "ordinary://" + relative.as_posix() + "#module"
    module_entry = {
        "module_id": module_id,
        "source_path": relative.as_posix(),
        "source_size": None,
        "source_mtime_ns": None,
        "source_sha256": None,
        "shadow_path": shadow_relative.as_posix(),
        "container_member": "module",
        "module_sha256": None,
        "module_bytes": None,
        "encoding": None,
        "status": "error",
        "error": None,
    }
    if not include_events:
        return module_entry, None
    event_entry = {
        "module_id": module_id,
        "source_path": relative.as_posix(),
        "source_size": None,
        "source_mtime_ns": None,
        "source_sha256": None,
        "shadow_path": shadow_relative.as_posix(),
        "container_member": "form",
        "form_member_sha256": None,
        "status": "error",
        "error": None,
        "form_version": None,
        "form_extension": None,
        "form_extension_guid": None,
        "bindings": [],
        "summary": _event_summary([]),
    }
    return module_entry, event_entry


def _extract_module(temp_dir: Path, projection_root: Path, entry: dict) -> None:
    members = list(temp_dir.rglob("module"))
    if len(members) != 1:
        raise ValueError(f"expected one module member, got {len(members)}")
    data = members[0].read_bytes()
    text = data.decode("utf-8-sig")
    output_path = projection_root / entry["shadow_path"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(data)
    entry.update(
        status="nonempty" if text.strip() else "empty",
        module_sha256=hashlib.sha256(data).hexdigest(),
        module_bytes=len(data),
        encoding="utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8",
        error=None,
    )


def _extract_event(temp_dir: Path, entry: dict, brace_read: Callable) -> None:
    from .form_events import extract_event_bindings

    members = list(temp_dir.rglob("form"))
    if len(members) != 1:
        raise ValueError(f"expected one form member, got {len(members)}")
    form_bytes = members[0].read_bytes()
    entry["form_member_sha256"] = hashlib.sha256(form_bytes).hexdigest()
    result = extract_event_bindings(brace_read(str(members[0].parent), "form"), entry["module_id"])
    for binding in result["bindings"]:
        binding["handler_module"] = entry["shadow_path"]
    entry.update(
        status="success",
        error=None,
        form_version=result["form_version"],
        form_extension=result["form_extension"],
        form_extension_guid=result["form_extension_guid"],
        mapping_version=result["mapping_version"],
        mapping_provenance=result["mapping_provenance"],
        bindings=result["bindings"],
        summary=result["summary"],
    )


def extract_forms(
    source_root: Path,
    projection_root: Path,
    container_extract: Callable | None = None,
    brace_read: Callable | None = None,
    include_events: bool = True,
) -> tuple[list[dict], list[dict]]:
    if container_extract is None:
        from v8unpack.container_reader import extract as container_extract
    if include_events and brace_read is None:
        from v8unpack.helper import brace_file_read as brace_read

    source_root = source_root.resolve()
    projection_root = windows_long_path(projection_root)
    projection_root.mkdir(parents=True, exist_ok=True)
    module_entries = []
    event_entries = []
    for source_path in sorted(source_root.rglob("Form.bin")):
        module_entry, event_entry = _new_entries(source_root, source_path, include_events)
        try:
            stat = source_path.stat()
            source_hash = file_sha256(source_path)
            module_entry.update(
                source_size=stat.st_size,
                source_mtime_ns=stat.st_mtime_ns,
                source_sha256=source_hash,
            )
            if event_entry is not None:
                event_entry.update(
                    source_size=stat.st_size,
                    source_mtime_ns=stat.st_mtime_ns,
                    source_sha256=source_hash,
                )
            with tempfile.TemporaryDirectory(dir=projection_root) as temp_dir:
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    container_extract(str(source_path), temp_dir, False, True)
                temp_path = Path(temp_dir)
                try:
                    _extract_module(temp_path, projection_root, module_entry)
                except Exception as exc:
                    module_entry["error"] = str(exc)
                if event_entry is not None:
                    try:
                        _extract_event(temp_path, event_entry, brace_read)
                    except Exception as exc:
                        event_entry["error"] = str(exc)
        except Exception as exc:
            module_entry["error"] = str(exc)
            if event_entry is not None:
                event_entry["error"] = str(exc)
        module_entries.append(module_entry)
        if event_entry is not None:
            event_entries.append(event_entry)
    return module_entries, event_entries


def extract_modules(
    source_root: Path, projection_root: Path, container_extract: Callable | None = None
) -> list[dict]:
    return extract_forms(
        source_root,
        projection_root,
        container_extract=container_extract,
        include_events=False,
    )[0]


def _event_summary(entries: list[dict]) -> dict:
    summary = {
        "forms": len(entries),
        "errors": sum(entry["status"] == "error" for entry in entries),
        "event_records": 0,
        "command_actions": 0,
        "resolved": 0,
        "reference_only": 0,
        "unresolved": 0,
        "unsupported_owners": 0,
    }
    for key in tuple(summary)[2:]:
        summary[key] = sum(entry.get("summary", {}).get(key, 0) for entry in entries)
    summary["complete"] = summary["errors"] == 0 and all(
        entry.get("summary", {}).get("complete", False) for entry in entries
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    from .form_events import MAPPING_PROVENANCE, MAPPING_VERSION

    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--building", type=Path, required=True)
    parser.add_argument("--platform-version", required=True)
    args = parser.parse_args(argv)
    namespace = {"md": "http://v8.1c.ru/8.3/MDClasses"}
    configuration_root = ET.parse(args.source / "Configuration.xml").getroot()
    configuration_version = configuration_root.findtext(
        "md:Configuration/md:Properties/md:Version", namespaces=namespace
    )
    if not configuration_version:
        raise ValueError("configuration_version_missing")
    args.building.mkdir(parents=True, exist_ok=True)
    entries, event_entries = extract_forms(args.source, args.building / "source")
    generation_id = args.building.name
    if generation_id.startswith(".building-"):
        generation_id = generation_id.removeprefix(".building-")
    summary = {
        "forms": len(entries),
        "nonempty": sum(entry["status"] == "nonempty" for entry in entries),
        "empty": sum(entry["status"] == "empty" for entry in entries),
        "errors": sum(entry["status"] == "error" for entry in entries),
        "unique_module_ids": len({entry["module_id"] for entry in entries}),
    }
    event_summary = _event_summary(event_entries)
    created_at = datetime.now(timezone.utc).isoformat()
    common: dict[str, Any] = {
        "generation_id": generation_id,
        "created_at": created_at,
        "configuration": f"УПП {configuration_version}",
        "platform_version": args.platform_version,
        "extractor_version": "v8unpack 1.2.15",
    }
    event_manifest = {
        "schema_version": 1,
        **common,
        "mapping_version": MAPPING_VERSION,
        "mapping_provenance": MAPPING_PROVENANCE,
        "ok": event_summary["errors"] == 0,
        "summary": event_summary,
        "entries": event_entries,
    }
    (args.building / "form-events.json").write_text(
        json.dumps(event_manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    manifest = {
        "schema_version": 2,
        **common,
        "events_manifest": "form-events.json",
        "gyrfalcon_version": "0.1.23",
        "source_fingerprint": None,
        "inventory_count": None,
        "inventory_hash": None,
        "deep_hash_verified": False,
        "ok": summary["errors"] == 0 and event_manifest["ok"],
        "summary": summary,
        "event_summary": event_summary,
        "entries": entries,
    }
    (args.building / "form-modules.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0 if manifest["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
