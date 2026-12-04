from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence


class UiaError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class Window:
    window_id: str
    pid: int
    title: str


def _redact(value: object, secrets: Sequence[str]) -> str:
    text = str(value)
    for secret in secrets:
        if secret:
            text = text.replace(secret, "<redacted>")
    return text


@dataclass(frozen=True)
class AgentDesktop:
    binary: Path

    def run(
        self,
        args: Sequence[str],
        timeout: float = 30,
        secrets: Sequence[str] = (),
    ) -> dict:
        command = [str(self.binary), *args]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            raise UiaError("TIMEOUT", f"CLI timed out after {timeout} seconds") from None
        except OSError as exc:
            raise UiaError("CLI_FAILED", _redact(exc, secrets)) from None

        try:
            if not isinstance(completed.stdout, bytes):
                raise ValueError("CLI stdout is not bytes")
            envelope = json.loads(completed.stdout.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            detail = f"Invalid CLI JSON response: {exc}"
            if completed.stderr:
                stderr = completed.stderr.decode("utf-8", errors="replace")
                detail = f"{detail}; stderr: {stderr}"
            raise UiaError(
                "INVALID_RESPONSE", _redact(detail, secrets)
            ) from None

        if not isinstance(envelope, dict) or type(envelope.get("ok")) is not bool:
            raise UiaError("INVALID_RESPONSE", "CLI envelope has no boolean ok")

        if not envelope["ok"]:
            error = envelope.get("error")
            if (
                not isinstance(error, dict)
                or not isinstance(error.get("code"), str)
                or not isinstance(error.get("message"), str)
            ):
                raise UiaError(
                    "INVALID_RESPONSE", "CLI error envelope has no code/message"
                )
            raise UiaError(
                _redact(error["code"], secrets),
                _redact(error["message"], secrets),
            )

        if completed.returncode != 0:
            raise UiaError(
                "INVALID_RESPONSE", "CLI returned success envelope with failure exit code"
            )
        return envelope

    def windows_for_pid(self, pid: int) -> list[Window]:
        envelope = self.run(["list-windows"])
        raw_windows = envelope.get("data")
        if not isinstance(raw_windows, list):
            raise UiaError("INVALID_RESPONSE", "list-windows data is not a list")

        windows = []
        for item in raw_windows:
            if not isinstance(item, dict):
                raise UiaError("INVALID_RESPONSE", "Window entry is not an object")
            if type(item.get("pid")) is not int or item["pid"] != pid:
                continue
            window_id = item.get("id")
            title = item.get("title")
            if not isinstance(window_id, str) or not window_id.startswith("w-"):
                raise UiaError("INVALID_RESPONSE", "Window entry has invalid id")
            decimal_hwnd = window_id[2:]
            if (
                not decimal_hwnd.isascii()
                or not decimal_hwnd.isdigit()
                or int(decimal_hwnd) <= 0
            ):
                raise UiaError("INVALID_RESPONSE", "Window entry has invalid id")
            if not isinstance(title, str):
                raise UiaError("INVALID_RESPONSE", "Window entry has no title")
            windows.append(Window(window_id=window_id, pid=pid, title=title))
        return windows
