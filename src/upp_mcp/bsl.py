from __future__ import annotations

import asyncio
import hashlib
import json
import os
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .config import UppConfig
from .source import GenerationRef, GenerationStore, SourceError

BSL_VERSION = "0.24.1"


def bsl_config_path(config: UppConfig) -> Path:
    return config.source_work / "bsl-context" / "config.toml"


def bsl_symbol_db_path(config: UppConfig) -> Path:
    return config.source_work / "bsl-symbols.db"


def current_generation(config: UppConfig) -> GenerationRef:
    return GenerationStore(config.source_work).current()


def render_bsl_config(
    config: UppConfig,
    source: Path,
    maintenance: bool = False,
    kind: str = "lite",
) -> str:
    tools = [
        "search",
        "info",
        "get_member",
        "get_members",
        "get_constructors",
        "get_enum_values",
        "validate_enum",
        "validate_method_call",
        "validate_module",
        "symbol_sources_status",
        "reserved_names",
    ]
    if maintenance:
        tools.append("rebuild_symbol_index")
    lines = [
        'host = "127.0.0.1"',
        "port = 8008",
        f"platform_path = {json.dumps(str(config.bsl_platform_path))}",
        f"log_dir = {json.dumps(str(config.source_work / 'bsl-context' / 'logs'))}",
        'platform_cache_path = "platform-index.cache"',
        "default_validation_level = 1",
        'default_profile = "full"',
        "",
        "[tools]",
        "enabled = [",
        *(f"  {json.dumps(tool)}," for tool in tools),
        "]",
        "",
        "[symbol_source]",
        f"kind = {json.dumps(kind)}",
    ]
    if kind == "lite":
        lines.append(f"root = {json.dumps(str(source))}")
        lines.append(f"db_path = {json.dumps(str(bsl_symbol_db_path(config)))}")
    return "\n".join(lines) + "\n"


def write_bsl_config(
    config: UppConfig,
    maintenance: bool = False,
    kind: str = "lite",
    generation: GenerationRef | None = None,
) -> Path:
    generation = generation or current_generation(config)
    destination = bsl_config_path(config)
    if maintenance:
        destination = destination.with_name("setup.toml")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        render_bsl_config(config, generation.root / "source", maintenance=maintenance, kind=kind),
        encoding="utf-8",
    )
    return destination


def sanitized_env() -> dict[str, str]:
    safe_names = {
        "PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT",
        "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA",
        "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PYTHONUTF8",
        "PYTHONIOENCODING",
    }
    return {name: value for name, value in os.environ.items() if name.upper() in safe_names}


def bsl_stdio_parameters(
    config: UppConfig,
    setup: bool = False,
    generation: GenerationRef | None = None,
) -> StdioServerParameters:
    return StdioServerParameters(
        command=str(config.bsl_executable),
        args=[
            "--transport",
            "stdio",
            "--config",
            str(write_bsl_config(config, maintenance=setup, generation=generation)),
        ],
        env=sanitized_env(),
    )


def _payload(result) -> dict:
    if result.structuredContent is not None:
        return result.structuredContent
    text = "".join(item.text for item in result.content if getattr(item, "type", None) == "text")
    return json.loads(text) if text else {}


def _health_records(value):
    if isinstance(value, dict):
        if any(key in value for key in ("healthy", "thin", "symbols_available")):
            yield value
        for item in value.values():
            yield from _health_records(item)
    elif isinstance(value, list):
        for item in value:
            yield from _health_records(item)


def symbol_status_is_valid(payload: dict) -> bool:
    records = list(_health_records(payload))
    return (
        any(record.get("healthy") is True for record in records)
        and not any(record.get("thin") is True for record in records)
        and not any(record.get("symbols_available") is False for record in records)
    )


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


async def _rebuild(config: UppConfig, generation: GenerationRef | None = None) -> dict:
    generation = generation or current_generation(config)
    async with stdio_client(
        bsl_stdio_parameters(config, setup=True, generation=generation)
    ) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("rebuild_symbol_index", {"repo": "default"})
            payload = _payload(result)
            if getattr(result, "isError", False) or payload.get("ok") is False:
                raise ValueError(payload.get("error") or "rebuild_symbol_index failed")
            health_result = await session.call_tool("symbol_sources_status", {})
            health = _payload(health_result)
            if getattr(health_result, "isError", False) or not symbol_status_is_valid(health):
                raise ValueError("degraded_symbols")
            return {"rebuild": payload, "symbol_sources": health}


def build_bsl_symbol_index(config: UppConfig) -> dict:
    generation = current_generation(config)
    try:
        result = asyncio.run(_rebuild(config, generation=generation))
    finally:
        write_bsl_config(config)
    if current_generation(config).generation_id != generation.generation_id:
        raise SourceError("stale_symbols", "Поколение изменилось во время сборки lite-индекса")
    generation_id = generation.generation_id
    db_hash = _file_sha256(bsl_symbol_db_path(config))
    sidecar = config.source_work / "bsl-symbols.json"
    sidecar.write_text(json.dumps({
        "generation_id": generation_id,
        "db_sha256": db_hash,
        "platform_version": config.platform_version,
    }), encoding="utf-8")
    return {
        "ok": True,
        "status": "done",
        "generation_id": generation_id,
        "platform_version": config.platform_version,
        "bsl_context_version": BSL_VERSION,
        "result": result,
    }


def _symbol_source_is_none(config: UppConfig) -> bool:
    try:
        lines = bsl_config_path(config).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return False
    for line in lines:
        normalized = "".join(line.split("#", 1)[0].split()).replace("'", '"')
        if normalized == 'kind="none"':
            return True
    return False


def bsl_status(config: UppConfig) -> dict:
    if not bsl_config_path(config).is_file():
        return {"ok": False, "code": "symbols_not_ready", "reason": "config_missing"}
    sidecar = config.source_work / "bsl-symbols.json"
    if not bsl_symbol_db_path(config).is_file() or not sidecar.is_file():
        return {"ok": False, "code": "symbols_not_ready"}
    try:
        expected = json.loads(sidecar.read_text(encoding="utf-8"))
        generation_id = current_generation(config).generation_id
    except (OSError, ValueError, json.JSONDecodeError, SourceError) as exc:
        return {"ok": False, "code": "symbols_not_ready", "error": str(exc)}
    if expected.get("generation_id") != generation_id:
        return {"ok": False, "code": "stale_symbols"}
    if expected.get("platform_version") != config.platform_version:
        return {"ok": False, "code": "stale_symbols", "reason": "platform_changed"}
    db_hash = _file_sha256(bsl_symbol_db_path(config))
    if expected.get("db_sha256") != db_hash:
        return {"ok": False, "code": "stale_symbols"}
    if _symbol_source_is_none(config):
        return {"ok": False, "degraded": True, "code": "degraded_symbols"}
    return {
        "ok": True,
        "generation_id": generation_id,
        "db_sha256": db_hash,
        "platform_version": config.platform_version,
        "bsl_context_version": BSL_VERSION,
    }
