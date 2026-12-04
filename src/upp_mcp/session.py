from __future__ import annotations

import os
import socket
import subprocess
from dataclasses import dataclass

import psutil

from .config import UppConfig
from .windows import close_windows


class _PsutilProcess:
    def __init__(self, process: psutil.Process) -> None:
        self._process = process
        self.pid = process.pid

    def poll(self) -> int | None:
        return None if self._process.is_running() else 0

    def wait(self, timeout: float) -> int:
        try:
            return self._process.wait(timeout=timeout)
        except psutil.TimeoutExpired:
            raise subprocess.TimeoutExpired("1cv8.exe", timeout) from None

    def kill(self) -> None:
        self._process.kill()


@dataclass
class SessionProcess:
    config: UppConfig
    process: subprocess.Popen
    pid: int
    port: int | None = None
    process_start_time: float = 0.0

    @classmethod
    def start(
        cls,
        config: UppConfig,
        include_helper: bool = False,
        managed_application: bool = False,
    ) -> SessionProcess:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if include_helper and config.helper_epf is None:
            raise ValueError("helper_epf is required for launch_helper")
        base_switch = "/S" if config.server else "/F"
        command = [
            str(config.exe),
            "ENTERPRISE",
            f"{base_switch}{config.base}",
            "/DisableStartupMessages",
            "/wa-",
            "/TESTCLIENT",
            f"-TPort{port}",
        ]
        if managed_application:
            command.append("/RunModeManagedApplication")
        if include_helper:
            command.extend(["/Execute", str(config.helper_epf)])
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return cls(
            config=config,
            process=process,
            pid=process.pid,
            port=port,
            process_start_time=psutil.Process(process.pid).create_time(),
        )

    @classmethod
    def attach(cls, config: UppConfig, data: dict) -> SessionProcess:
        if data.get("base") != config.base:
            raise ValueError("Session base differs")
        if data.get("server") is not config.server:
            raise ValueError("Session base type differs")
        if data.get("platform_version") != config.platform_version:
            raise ValueError("Session platform version differs")
        pid = data.get("pid")
        port = data.get("port")
        started = data.get("process_start_time")
        if type(pid) is not int or pid <= 0:
            raise ValueError("Session PID is invalid")
        if type(port) is not int or not 0 < port <= 65535:
            raise ValueError("Session port is invalid")
        if type(started) not in (int, float) or started <= 0:
            raise ValueError("Session process start is invalid")
        process = psutil.Process(pid)
        if process.name().casefold() != "1cv8.exe":
            raise ValueError("Session process name differs")
        actual_exe = os.path.normcase(os.path.normpath(process.exe()))
        expected_exe = os.path.normcase(os.path.normpath(str(config.exe)))
        if actual_exe != expected_exe:
            raise ValueError("Session executable differs")
        if abs(process.create_time() - started) > 0.001:
            raise ValueError("Session process start differs")
        command = process.cmdline()
        base_switch = "/S" if config.server else "/F"
        required = {f"{base_switch}{config.base}", "/TESTCLIENT", f"-TPort{port}"}
        if not required <= set(command):
            raise ValueError("Session command line differs")
        return cls(
            config=config,
            process=_PsutilProcess(process),
            pid=pid,
            port=port,
            process_start_time=float(started),
        )

    def validate_running(self) -> SessionProcess:
        try:
            if self.process.poll() is not None:
                raise ValueError("Session process is not running")
            type(self).attach(
                self.config, self.manifest("validation", "validation", None)
            )
        except (psutil.Error, OSError) as exc:
            raise ValueError("Session process is unavailable") from exc
        return self

    def manifest(self, session_uuid: str, mode: str, window_id: str | None) -> dict:
        return {
            "base": self.config.base,
            "server": self.config.server,
            "platform_version": self.config.platform_version,
            "pid": self.pid,
            "port": self.port,
            "process_start_time": self.process_start_time,
            "session_uuid": session_uuid,
            "mode": mode,
            "window_id": window_id,
        }

    def stop(self, graceful_timeout: int = 15, force: bool = False) -> str:
        status = close_windows(self, graceful_timeout)
        if status == "closed" or not force:
            return status
        if self.process.poll() is not None:
            return "closed"
        if self.pid != self.process.pid:
            raise RuntimeError("PID не принадлежит запущенному SessionProcess")
        self.process.kill()
        self.process.wait(timeout=graceful_timeout)
        return "closed"
