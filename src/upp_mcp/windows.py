from __future__ import annotations

import ctypes
import subprocess
from typing import TYPE_CHECKING

from .uia import AgentDesktop

if TYPE_CHECKING:
    from .session import SessionProcess

WM_CLOSE = 0x0010


def _window_hwnd(window_id: str) -> int:
    if not isinstance(window_id, str) or not window_id.startswith("w-"):
        raise RuntimeError("Недопустимый window_id собственного окна")
    decimal_hwnd = window_id[2:]
    if (
        not decimal_hwnd.isascii()
        or not decimal_hwnd.isdigit()
        or int(decimal_hwnd) <= 0
    ):
        raise RuntimeError("Недопустимый window_id собственного окна")
    return int(decimal_hwnd)


def _nodes(value: object):
    if not isinstance(value, dict):
        return
    yield value
    for child in value.get("children", []):
        yield from _nodes(child)


def _exit_confirmation_ref(snapshot: dict, window_id: str) -> str | None:
    data = snapshot.get("data", {})
    if data.get("complete") is not True:
        return None
    if data.get("window", {}).get("id") != window_id:
        return None
    tree = data.get("tree", {})
    if (
        tree.get("role") != "window"
        or tree.get("name") != "1С:Предприятие"
        or "modal" not in tree.get("states", [])
    ):
        return None
    nodes = list(_nodes(tree))
    prompts = [
        node
        for node in nodes
        if node.get("role") == "group"
        and node.get("name") == "Завершить работу с программой?"
    ]
    yes = [
        node
        for node in nodes
        if node.get("role") == "button" and node.get("name") == "Да"
    ]
    no = [
        node
        for node in nodes
        if node.get("role") == "button" and node.get("name") == "Нет"
    ]
    if len(prompts) != 1 or len(yes) != 1 or len(no) != 1:
        return None
    ref = yes[0].get("ref_id")
    return ref if isinstance(ref, str) and ref.startswith("@") else None


def _confirm_exit(desktop: AgentDesktop, pid: int) -> bool:
    refs = []
    for window in desktop.windows_for_pid(pid):
        if window.pid != pid or window.title != "1С:Предприятие":
            continue
        snapshot = desktop.run(
            [
                "snapshot",
                "--app",
                "1cv8.exe",
                "--window-id",
                window.window_id,
                "--timeout-ms",
                "5000",
            ]
        )
        ref = _exit_confirmation_ref(snapshot, window.window_id)
        if ref is not None:
            refs.append(ref)
    if len(refs) != 1:
        return False
    desktop.run(["click", refs[0]])
    return True


def close_windows(owner: SessionProcess, timeout: int) -> str:
    process = owner.process
    if type(owner.pid) is not int or owner.pid <= 0 or owner.pid != process.pid:
        raise RuntimeError("PID не принадлежит запущенному SessionProcess")
    if process.poll() is not None:
        return "closed"

    desktop = AgentDesktop(owner.config.agent_desktop)
    windows = desktop.windows_for_pid(owner.pid)
    owned_hwnds = [
        _window_hwnd(window.window_id)
        for window in windows
        if window.pid == owner.pid
    ]
    user32 = ctypes.windll.user32
    for hwnd in owned_hwnds:
        if process.poll() is not None:
            return "closed"
        result = user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        if result == 0:
            raise RuntimeError("WM_CLOSE не принят окном; повтор не выполняется")

    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        if not _confirm_exit(desktop, owner.pid):
            return "not_closed"
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            return "not_closed"
    return "closed"
