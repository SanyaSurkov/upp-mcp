from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Sequence

REDACTED = "<redacted>"
_SENSITIVE_KEY_PARTS = ("password", "passwd", "secret", "payload", "credential")


def _secret_variants(secret: str) -> set[str]:
    if not secret:
        return set()
    return {
        secret,
        repr(secret)[1:-1],
        ascii(secret)[1:-1],
        json.dumps(secret, ensure_ascii=False)[1:-1],
        json.dumps(secret)[1:-1],
    }


def _redact_string(value: str, secrets: Sequence[str]) -> str:
    variants = {
        variant
        for secret in secrets
        if isinstance(secret, str)
        for variant in _secret_variants(secret)
    }
    result = value
    for variant in sorted(variants, key=len, reverse=True):
        if variant:
            result = result.replace(variant, REDACTED)
    return result


def redact_structure(value: object, secrets: Sequence[str]) -> object:
    if isinstance(value, str):
        return _redact_string(value, secrets)
    if isinstance(value, Mapping):
        result = {}
        for raw_key, item in value.items():
            key = str(raw_key)
            normalized_key = key.casefold().replace("-", "_")
            if any(part in normalized_key for part in _SENSITIVE_KEY_PARTS):
                result[key] = REDACTED
            else:
                result[key] = redact_structure(item, secrets)
        return result
    if isinstance(value, (list, tuple)):
        return [redact_structure(item, secrets) for item in value]
    if value is None or type(value) in (bool, int, float):
        return value
    if isinstance(value, Path):
        return _redact_string(str(value), secrets)
    return _redact_string(str(value), secrets)


@dataclass(frozen=True)
class CallLog:
    path: Path

    def write(self, event: dict, secrets: Sequence[str]) -> None:
        if not isinstance(event, dict):
            raise TypeError("Событие CallLog должно быть словарём")
        safe_event = redact_structure(event, secrets)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(
                json.dumps(safe_event, ensure_ascii=False, separators=(",", ":"))
            )
            stream.write("\n")


def write_json(path: Path, value: object, secrets: Sequence[str]) -> None:
    safe_value = redact_structure(value, secrets)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(safe_value, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
