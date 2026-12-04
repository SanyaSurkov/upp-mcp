from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

from .form_extract import file_sha256, windows_long_path
from .config import UppConfig
SOURCE_SUFFIXES = {".bsl", ".xml", ".html", ".htm", ".txt", ".hbk"}
DATABASE_ESTIMATE_BYTES = 1024**3
DISK_MARGIN_BYTES = 1024**3


class SourceError(RuntimeError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SourceChanged(SourceError):
    def __init__(self, message: str):
        super().__init__("source_changed", message)


def new_building_dir(work_root: Path) -> Path:
    generations = work_root / "generations"
    generations.mkdir(parents=True, exist_ok=True)
    building = generations / f".building-{uuid4().hex}"
    building.mkdir()
    return building


def run_extraction(config: UppConfig, building_dir: Path) -> dict:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "upp_mcp.form_extract",
            "--source",
            str(config.source_dump),
            "--building",
            str(building_dir),
            "--platform-version",
            config.platform_version,
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    try:
        manifest = json.loads((building_dir / "form-modules.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Sidecar не создал корректный form-modules.json") from exc
    try:
        event_manifest = json.loads((building_dir / "form-events.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Sidecar не создал корректный form-events.json") from exc
    manifest["return_code"] = completed.returncode
    manifest["event_summary"] = event_manifest["summary"]
    manifest["events_manifest"] = "form-events.json"
    manifest["ok"] = (
        completed.returncode == 0
        and manifest.get("ok", False)
        and event_manifest.get("ok", False)
        and manifest["summary"]["errors"] == 0
        and event_manifest["summary"]["errors"] == 0
    )
    if completed.returncode != 0 and completed.stderr.strip():
        manifest["process_error"] = completed.stderr.strip()
    return manifest


def _reject_link(path: Path) -> None:
    if path.is_symlink() or os.path.isjunction(path):
        raise SourceError("source_link", f"Symlink/junction запрещён: {path}")


def _walk_source(source_root: Path) -> list[tuple[Path, Path, os.stat_result]]:
    source_root = source_root.resolve()
    _reject_link(source_root)
    files = []
    for dirpath, dirnames, filenames in os.walk(source_root, followlinks=False):
        current = Path(dirpath)
        for dirname in dirnames:
            _reject_link(current / dirname)
        for filename in filenames:
            path = current / filename
            _reject_link(path)
            files.append((path, path.relative_to(source_root), path.stat()))
    return sorted(files, key=lambda item: item[1].as_posix())


def _is_source_file(path: Path) -> bool:
    return path.suffix.lower() in SOURCE_SUFFIXES or path.name.casefold() == "form.bin"


def _canonical_hash(rows: list[tuple]) -> str:
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def collect_inventory(source_root: Path) -> dict:
    metadata = []
    content = []
    content_hashes = {}
    for path, relative, stat in _walk_source(source_root):
        relative_text = relative.as_posix()
        metadata.append((relative_text, stat.st_size, stat.st_mtime_ns))
        if _is_source_file(path):
            content_hash = file_sha256(path)
            content.append((relative_text, content_hash))
            content_hashes[relative_text] = content_hash
    return {
        "inventory_count": len(metadata),
        "inventory_hash": _canonical_hash(metadata),
        "source_fingerprint": _canonical_hash(content),
        "content_hashes": content_hashes,
    }


def verify_inventory(before: dict, after: dict) -> None:
    keys = ("inventory_count", "inventory_hash", "source_fingerprint")
    if any(before[key] != after[key] for key in keys):
        raise SourceChanged("Исходная выгрузка изменилась во время build")


def _validate_extraction_projection(
    building_dir: Path, projection_root: Path, inventory: dict
) -> None:
    try:
        manifest = json.loads((building_dir / "form-modules.json").read_text(encoding="utf-8"))
        entries = manifest["entries"]
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        raise SourceChanged("Extraction manifest недоступен или повреждён") from exc
    content_hashes = inventory["content_hashes"]
    current_forms = {
        path
        for path in content_hashes
        if path.rsplit("/", 1)[-1].casefold() == "form.bin"
    }
    manifest_forms = {entry["source_path"] for entry in entries}
    if current_forms != manifest_forms:
        raise SourceChanged("Набор Form.bin отличается от extraction manifest")
    for entry in entries:
        if content_hashes.get(entry["source_path"]) != entry["source_sha256"]:
            raise SourceChanged(f"Form.bin изменился после extraction: {entry['source_path']}")
        shadow_path = windows_long_path(projection_root / entry["shadow_path"])
        if not shadow_path.is_file() or file_sha256(shadow_path) != entry["module_sha256"]:
            raise SourceChanged(f"Shadow module изменился после extraction: {entry['shadow_path']}")
    expected_shadows = {entry["shadow_path"] for entry in entries}
    actual_shadows = {
        path.relative_to(projection_root).as_posix()
        for path in projection_root.rglob("*.bsl")
    }
    if actual_shadows != expected_shadows:
        raise SourceChanged("Projection содержит отсутствующие или посторонние overlay")


def create_projection(config: UppConfig, building_dir: Path) -> dict:
    source_root = config.source_dump.resolve()
    inventory = collect_inventory(source_root)
    building_dir.mkdir(parents=True, exist_ok=True)
    projection_root = windows_long_path(building_dir / "source")
    projection_root.mkdir(parents=True, exist_ok=True)
    source_files = [
        item
        for item in _walk_source(source_root)
        if item[0].suffix.lower() in SOURCE_SUFFIXES
    ]
    for _, relative, _ in source_files:
        if (projection_root / relative).exists():
            raise SourceError(
                "source_overlay_conflict",
                f"Projection уже содержит исходный путь: {relative.as_posix()}",
            )
    _validate_extraction_projection(building_dir, projection_root, inventory)
    source_bytes = sum(stat.st_size for _, _, stat in source_files)
    overlay_bytes = sum(
        path.stat().st_size for path in projection_root.rglob("*") if path.is_file()
    )
    required = source_bytes + overlay_bytes + DATABASE_ESTIMATE_BYTES + DISK_MARGIN_BYTES
    if shutil.disk_usage(building_dir).free < required:
        raise SourceError(
            "insufficient_disk",
            f"Недостаточно места для projection и индекса: требуется {required} байт",
        )
    for source_path, relative, _ in source_files:
        target = projection_root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_path, target)
    return {
        "inventory_count": inventory["inventory_count"],
        "inventory_hash": inventory["inventory_hash"],
        "source_fingerprint": inventory["source_fingerprint"],
        "deep_hash_verified": False,
        "projection_bytes": source_bytes + overlay_bytes,
    }
