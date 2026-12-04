from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_PLATFORM_VERSION = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


@dataclass(frozen=True)
class UppConfig:
    base: str
    server: bool
    exe: Path
    user: str
    password_env: str
    platform_version: str
    helper_epf: Path | None
    agent_desktop: Path
    artifacts: Path
    wait: int
    source_dump: Path | None
    source_work: Path | None
    gyrfalcon: Path | None
    bsl_executable: Path | None
    bsl_platform_path: Path | None

    @property
    def source_configured(self) -> bool:
        return all(
            value is not None
            for value in (self.source_dump, self.source_work, self.gyrfalcon)
        )

    @property
    def bsl_configured(self) -> bool:
        return self.source_configured and all(
            value is not None
            for value in (self.bsl_executable, self.bsl_platform_path)
        )

    @classmethod
    def load(cls, path: Path) -> UppConfig:
        profile_path = path.resolve()
        try:
            data = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise ValueError("Could not read UPP MCP YAML config") from exc
        if not isinstance(data, dict):
            raise ValueError("UPP MCP config must be a YAML object")
        if any(str(key).casefold() == "password" for key in data):
            raise ValueError("Inline password is forbidden; use password_env")

        base = _required_string(data, "base", 1024)
        user = _required_string(data, "user", 512)
        password_env = _required_string(data, "password_env", 128)
        if not _ENV_NAME.fullmatch(password_env):
            raise ValueError("password_env must be an environment variable name")
        platform_version = _required_string(data, "platform_version", 64)
        if not _PLATFORM_VERSION.fullmatch(platform_version):
            raise ValueError("platform_version must contain four numeric components")
        server = data.get("server", True)
        if type(server) is not bool:
            raise ValueError("server must be a boolean")
        wait = data.get("wait", 300)
        if type(wait) is not int or not 0 < wait <= 3600:
            raise ValueError("wait must be an integer from 1 to 3600")

        source_values = {
            field: _optional_path(profile_path, data.get(field), field)
            for field in ("source_dump", "source_work", "gyrfalcon")
        }
        if any(value is not None for value in source_values.values()) and not all(
            value is not None for value in source_values.values()
        ):
            raise ValueError(
                "source_dump, source_work and gyrfalcon must be configured together"
            )
        return cls(
            base=base,
            server=server,
            exe=_required_path(profile_path, data.get("exe"), "exe"),
            user=user,
            password_env=password_env,
            platform_version=platform_version,
            helper_epf=_optional_path(
                profile_path, data.get("helper_epf"), "helper_epf"
            ),
            agent_desktop=_required_path(
                profile_path, data.get("agent_desktop"), "agent_desktop"
            ),
            artifacts=_required_path(
                profile_path, data.get("artifacts"), "artifacts"
            ),
            wait=wait,
            **source_values,
            bsl_executable=_optional_path(
                profile_path, data.get("bsl_executable"), "bsl_executable"
            ),
            bsl_platform_path=_optional_path(
                profile_path, data.get("bsl_platform_path"), "bsl_platform_path"
            ),
        )


def _required_string(data: dict, field: str, maximum: int) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise ValueError(f"{field} must be a non-empty string of at most {maximum} chars")
    return value


def _resolve_path(profile_path: Path, raw: str, field: str) -> Path:
    if not raw.strip():
        raise ValueError(f"{field} must not be empty")
    path = Path(raw)
    if not path.is_absolute():
        path = profile_path.parent / path
    return path.resolve()


def _required_path(profile_path: Path, raw: object, field: str) -> Path:
    if not isinstance(raw, str):
        raise ValueError(f"{field} must be a path string")
    return _resolve_path(profile_path, raw, field)


def _optional_path(profile_path: Path, raw: object, field: str) -> Path | None:
    if raw is None:
        return None
    return _required_path(profile_path, raw, field)
