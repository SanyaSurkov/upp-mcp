from __future__ import annotations

import math
import ntpath
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from .evidence import CallLog, write_json
from .session import SessionProcess
from .uia import AgentDesktop, UiaError, Window

APP_NAME = "1cv8.exe"
NEGATIVE_CONTROL = "MCP_ЗАВЕДОМО_НЕТ"
SNAPSHOT_TIMEOUT_MS = "5000"


@dataclass(frozen=True)
class StartupAction:
    kind: str
    ref: str | None = None


@dataclass(frozen=True)
class StartupResult:
    status: str
    window_id: str | None
    evidence: dict = field(default_factory=dict)


def _data(snapshot: dict) -> dict:
    data = snapshot.get("data") if isinstance(snapshot, dict) else None
    return data if isinstance(data, dict) else {}


def _nodes(snapshot: dict) -> list[dict]:
    tree = _data(snapshot).get("tree")
    if not isinstance(tree, dict):
        return []
    result = []

    def walk(value: dict) -> None:
        result.append(value)
        children = value.get("children", [])
        if isinstance(children, list):
            for child in children:
                if isinstance(child, dict):
                    walk(child)

    walk(tree)
    return result


def _text_parts(snapshot: dict) -> list[str]:
    parts = []
    window = _data(snapshot).get("window")
    if isinstance(window, dict):
        parts.extend(str(window.get(key, "")) for key in ("title", "name"))
    for item in _nodes(snapshot):
        for key in ("name", "value", "description", "text", "title"):
            value = item.get(key)
            if isinstance(value, (str, int, float)):
                parts.append(str(value))
    return parts


def _snapshot_text(snapshot: dict) -> str:
    return "\n".join(_text_parts(snapshot)).casefold()


def _state_tokens(value: dict) -> set[str]:
    states = value.get("states", [])
    if not isinstance(states, list):
        return set()
    return {str(state).casefold() for state in states}


def _is_minimized(snapshot: dict) -> bool:
    data = _data(snapshot)
    window = data.get("window")
    if isinstance(window, dict):
        if window.get("minimized") is True:
            return True
        if _state_tokens(window) & {"minimized", "offscreen"}:
            return True
    tree = data.get("tree")
    return isinstance(tree, dict) and bool(
        _state_tokens(tree) & {"minimized", "offscreen"}
    )


def _valid_ref(item: dict) -> str | None:
    ref = item.get("ref_id")
    if isinstance(ref, str) and ref.startswith("@") and ":" in ref:
        return ref
    return None


def _matching(nodes: Iterable[dict], roles: set[str], name: str | None = None) -> list[dict]:
    result = []
    for item in nodes:
        role = str(item.get("role", "")).casefold()
        item_name = " ".join(str(item.get("name", "")).split()).casefold()
        expected_name = None if name is None else " ".join(name.split()).casefold()
        if role in roles and (expected_name is None or item_name == expected_name):
            result.append(item)
    return result


def _single_ref(candidates: list[dict]) -> tuple[str | None, bool]:
    if len(candidates) != 1:
        return None, len(candidates) > 1
    return _valid_ref(candidates[0]), False


def _button_action(nodes: list[dict], name: str, kind: str) -> StartupAction:
    ref, ambiguous = _single_ref(_matching(nodes, {"button"}, name))
    if ambiguous:
        return StartupAction("stop_ambiguous_ref")
    if ref is None:
        return StartupAction("stop_unknown_dialog")
    return StartupAction(kind, ref)


def _contains_exact_path(text: str, helper_path: Path | None) -> bool:
    if helper_path is None:
        return False
    normalized_text = text.replace("/", "\\").casefold()
    variants = {str(helper_path), str(helper_path.resolve())}
    allowed_suffixes = {"", " ", "\t", "\r", "\n", "\"", "'", "?", ")", "]"}
    for variant in variants:
        normalized = ntpath.normcase(ntpath.normpath(variant)).casefold()
        start = normalized_text.find(normalized)
        while start >= 0:
            end = start + len(normalized)
            suffix = normalized_text[end : end + 1]
            if suffix in allowed_suffixes and suffix not in {".", "\\"}:
                return True
            start = normalized_text.find(normalized, start + 1)
    return False


def _login_candidates(nodes: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    users = [
        item
        for item in _matching(nodes, {"combobox", "listbox"})
        if "пользовател" in str(item.get("name", "")).casefold()
    ]
    passwords = []
    for item in _matching(nodes, {"textfield", "edit", "password", "passwordfield"}):
        name = str(item.get("name", "")).casefold()
        if "пароль" in name or _state_tokens(item) & {"password", "secure"}:
            passwords.append(item)
    buttons = _matching(nodes, {"button"}, "Войти")
    labels = {
        str(item.get("name", "")).casefold()
        for item in nodes
        if str(item.get("role", "")).casefold() in {"statictext", "text"}
    }
    if (
        {"пользователь:", "пароль:"} <= labels
        and len(passwords) == 1
        and len(buttons) == 1
    ):
        users.extend(
            item
            for item in _matching(nodes, {"combobox", "listbox"})
            if not str(item.get("name", ""))
        )
    return users, passwords, buttons


def _non_actionable_group_only(snapshot: dict) -> bool:
    data = _data(snapshot)
    if data.get("complete") is not True:
        return False
    if type(data.get("ref_count")) is not int or data["ref_count"] != 0:
        return False
    window = data.get("window")
    if not isinstance(window, dict) or any(
        str(window.get(key, "")) for key in ("title", "name")
    ):
        return False
    nodes = _nodes(snapshot)
    if not nodes:
        return False
    for item in nodes:
        if str(item.get("role", "")).casefold() != "group":
            return False
        if item.get("ref_id") is not None:
            return False
        if any(
            str(item.get(key, ""))
            for key in ("name", "text", "value", "description", "title")
        ):
            return False
        actions = item.get("available_actions", [])
        if not isinstance(actions, list) or any(
            action != "SetFocus" for action in actions
        ):
            return False
    return True


def _duplicate_refs(nodes: list[dict]) -> bool:
    refs = [ref for item in nodes if (ref := _valid_ref(item)) is not None]
    return len(refs) != len(set(refs))


def _login_center(response: dict) -> tuple[str, dict]:
    data = response.get("data", {})
    bounds = data.get("value")
    if data.get("live") is False or not isinstance(bounds, dict):
        raise UiaError("INVALID_RESPONSE", "Login bounds are missing or stale")
    for key in ("x", "y", "width", "height"):
        value = bounds.get(key)
        if type(value) not in (int, float) or not math.isfinite(value):
            raise UiaError("INVALID_RESPONSE", "Login bounds are not finite numbers")
        if key in {"width", "height"} and value <= 0:
            raise UiaError("INVALID_RESPONSE", "Login bounds are not positive")
    center = f"{bounds['x'] + bounds['width'] / 2:.3f},{bounds['y'] + bounds['height'] / 2:.3f}"
    return center, bounds


def classify_snapshot(snapshot: dict, helper_path: Path) -> StartupAction:
    data = _data(snapshot)
    nodes = _nodes(snapshot)
    if not data or not nodes:
        return StartupAction("stop_unknown_dialog")
    if _is_minimized(snapshot):
        return StartupAction("stop_desktop_unavailable")
    root = nodes[0]
    title = str(root.get("name", "")).casefold()
    role = str(root.get("role", "")).casefold()
    if (
        role == "window"
        and "управление производственным предприятием" in title
        and not any(
            str(item.get("role", "")).casefold() == "window"
            and "modal" in item.get("states", [])
            for item in nodes
        )
    ):
        return StartupAction("ready")
    if data.get("complete") is not True or data.get("identity_unproven") is True:
        return StartupAction("stop_incomplete_snapshot")
    if _duplicate_refs(nodes):
        return StartupAction("stop_ambiguous_ref")
    if _non_actionable_group_only(snapshot):
        return StartupAction("wait")

    text = _snapshot_text(snapshot)
    if any(
        marker in text
        for marker in (
            "ошибка аутентификации",
            "неверный пароль",
            "неверное имя или пароль",
            "пользователь не найден",
        )
    ):
        return StartupAction("stop_auth_failed")

    if "документооборот" in text and "обнов" in text:
        return _button_action(nodes, "Напомнить позже", "remind_later")

    external_processing = "внешн" in text and "обработ" in text
    security_warning = (
        "предупреждение безопасности" in text
        and "разрешить открывать данный файл" in text
    )
    if external_processing or security_warning:
        if not _contains_exact_path(text, helper_path):
            return StartupAction("stop_unknown_dialog")
        return _button_action(nodes, "Да", "confirm_helper")

    if "информационная стартовая страница" in text or "начальная страница" in text:
        return _button_action(nodes, "Закрыть", "close_info")

    users, passwords, buttons = _login_candidates(nodes)
    if users or passwords or buttons:
        if any(len(candidates) > 1 for candidates in (users, passwords, buttons)):
            return StartupAction("stop_ambiguous_ref")
        if len(users) == len(passwords) == len(buttons) == 1:
            refs = [_valid_ref(candidates[0]) for candidates in (users, passwords, buttons)]
            if all(refs):
                return StartupAction("login")
        return StartupAction("stop_unknown_dialog")

    root = nodes[0]
    title = str(root.get("name", "")).casefold()
    role = str(root.get("role", "")).casefold()
    if "messagebox" in text or role in {"dialog", "alert", "messagebox"}:
        return StartupAction("stop_unknown_dialog")
    if any(
        str(item.get("role", "")).casefold() == "window"
        and "modal" in item.get("states", [])
        for item in nodes
    ):
        return StartupAction("stop_unknown_dialog")
    if "управление производственным предприятием" in text:
        return StartupAction("ready")
    if role in {"window", "pane"} and "1с:предприятие" in title:
        if not any(_valid_ref(item) for item in nodes):
            return StartupAction("wait")
    return StartupAction("stop_unknown_dialog")


class StartupRunner:
    def __init__(
        self,
        session: SessionProcess,
        artifacts: Path,
        desktop: AgentDesktop | None = None,
        poll_interval: float = 1.0,
        login_delivery: str = "physical",
    ) -> None:
        if login_delivery not in {"physical", "semantic", "space"}:
            raise ValueError("login_delivery must be physical, semantic or space")
        self.session = session
        self.artifacts = artifacts.resolve()
        self.desktop = desktop or AgentDesktop(session.config.agent_desktop)
        self.log = CallLog(self.artifacts / "calls.jsonl")
        self.poll_interval = poll_interval
        self.login_delivery = login_delivery
        self.login_attempts = 0
        self._password = ""
        self._acted: set[tuple[str, str]] = set()
        self._stage = "startup"
        self._current_window: Window | None = None
        self._last_window: Window | None = None
        self._last_snapshot: dict | None = None
        self._error_evidence: dict = {}
        self._deadline: float | None = None
        self._persistent_observation = False
        self._snapshot_attempt = 0
        self._login_artifacts: dict = {}

    def run(self) -> StartupResult:
        self._password = os.environ.get(self.session.config.password_env, "")
        self._error_evidence = {}
        if not self._password:
            return self._finish("auth_failed", None, None, capture=False)
        if (
            type(self.session.pid) is not int
            or self.session.pid <= 0
            or self.session.pid != self.session.process.pid
        ):
            return self._finish("desktop_unavailable", None, None, capture=False)

        deadline = time.monotonic() + self.session.config.wait
        self._deadline = deadline
        try:
            self._stage = "status"
            status = self.desktop.run(["status"])
            if self._desktop_blocked(status):
                return self._finish("desktop_unavailable", None, None, capture=False)
            while True:
                if time.monotonic() >= deadline:
                    status_name = "auth_failed" if self.login_attempts else "desktop_unavailable"
                    return self._finish(
                        status_name, self._current_window, self._last_snapshot
                    )
                if self.session.process.poll() is not None:
                    return self._finish(
                        "desktop_unavailable",
                        self._current_window,
                        self._last_snapshot,
                        capture=False,
                    )
                self._stage = "list_windows"
                windows = self.desktop.windows_for_pid(self.session.pid)
                if any(window.pid != self.session.pid for window in windows):
                    return self._finish(
                        "desktop_unavailable", None, None, capture=False
                    )
                if windows:
                    outcome = self._observe_windows(windows)
                    if outcome is not None:
                        return outcome
                time.sleep(self.poll_interval)
        except UiaError as exc:
            current_id = (
                self._current_window.window_id if self._current_window else None
            )
            snapshot_window_id = self._last_window.window_id if self._last_window else None
            self._error_evidence.update(
                {
                    "stage": self._stage,
                    "snapshot_window_id": snapshot_window_id,
                }
            )
            if self._snapshot_attempt:
                self._error_evidence["snapshot_attempts"] = self._snapshot_attempt
                self._error_evidence["observation_error"] = exc.code
            self.log.write(
                {
                    "event": "uia_error",
                    "code": exc.code,
                    "error": exc.message,
                    "stage": self._stage,
                    "pid": self.session.pid,
                    "window_id": current_id,
                    "snapshot_window_id": snapshot_window_id,
                    "snapshot_available": self._last_snapshot is not None,
                },
                secrets=[self._password],
            )
            if self._persistent_observation:
                status_name = "desktop_unavailable"
            else:
                status_name = "auth_failed" if self.login_attempts else "unknown_dialog"
            return self._finish(
                status_name,
                self._current_window,
                self._last_snapshot,
                capture=False,
            )

    def _observe_windows(self, windows: list[Window]) -> StartupResult | None:
        ready = None
        for window in windows:
            try:
                snapshot = self._snapshot(window)
            except UiaError as exc:
                if exc.code != "WINDOW_NOT_FOUND":
                    raise
                continue
            action = classify_snapshot(snapshot, self.session.config.helper_epf)
            data = _data(snapshot)
            window_data = data.get("window", {})
            self.log.write(
                {
                    "event": "window_classification",
                    "stage": "snapshot",
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                    "action": action.kind,
                    "title": window_data.get("title", ""),
                    "root_name": nodes[0].get("name", "") if (nodes := _nodes(snapshot)) else "",
                    "ref_count": data.get("ref_count"),
                },
                secrets=[self._password],
            )
            if action.kind == "wait":
                continue
            if action.kind == "ready":
                ready = (window, snapshot)
                continue
            if action.kind.startswith("stop_"):
                status = {
                    "stop_auth_failed": "auth_failed",
                    "stop_desktop_unavailable": "desktop_unavailable",
                }.get(action.kind, "unknown_dialog")
                return self._finish(status, window, snapshot)
            if action.kind == "login":
                if self.login_attempts:
                    continue
                outcome = self._login(window, snapshot)
                if outcome is not None:
                    return outcome
                return None
            return self._act_on_dialog(window, snapshot, action)
        if ready is not None:
            return self._ready(*ready)
        return None

    def _login(self, window: Window, snapshot: dict) -> StartupResult | None:
        users, _, _ = _login_candidates(_nodes(snapshot))
        user_ref = _valid_ref(users[0])
        if user_ref is None:
            return self._finish("unknown_dialog", window, snapshot)
        if users[0].get("value") == self.session.config.user:
            self._stage = "preselected_user"
            self.log.write(
                {
                    "event": "user_preselected",
                    "stage": self._stage,
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                },
                secrets=[self._password],
            )
            readback_stage = "readback_preselected_user"
        else:
            self._stage = "select_user"
            self.desktop.run(["select", user_ref, self.session.config.user])
            self.log.write(
                {"event": "select_user", "pid": self.session.pid, "window_id": window.window_id},
                secrets=[self._password],
            )
            readback_stage = "readback_select_user"

        snapshot = self._snapshot(window, stage=readback_stage)
        users, passwords, buttons = _login_candidates(_nodes(snapshot))
        if len(users) != 1 or users[0].get("value") != self.session.config.user:
            return self._finish("auth_failed", window, snapshot, capture=False)
        password_ref = _valid_ref(passwords[0]) if len(passwords) == 1 else None
        if password_ref is None:
            return self._finish("unknown_dialog", window, snapshot)

        self._stage = "password_set"
        response = self.desktop.run(
            ["set-value", password_ref, self._password], secrets=[self._password]
        )
        if not self._password_delivery_confirmed(response):
            return self._finish("unknown_dialog", window, snapshot)
        self.log.write(
            {"event": "password_set", "pid": self.session.pid, "window_id": window.window_id},
            secrets=[self._password],
        )

        snapshot = self._snapshot(window, stage="readback_password_set")
        users, passwords, buttons = _login_candidates(_nodes(snapshot))
        if len(passwords) != 1 or len(buttons) != 1:
            return self._finish("unknown_dialog", window, snapshot)
        login_ref = _valid_ref(buttons[0])
        if login_ref is None:
            return self._finish("unknown_dialog", window, snapshot)
        trace_path = self.artifacts / "login-mouse-trace.jsonl"
        self._login_artifacts["trace"] = str(trace_path)
        self._stage = "focus_window"
        focus_args = [
            "--headed",
            "focus-window",
            "--app",
            "1cv8.exe",
            "--window-id",
            window.window_id,
            "--trace",
            str(trace_path),
        ]
        try:
            focus_response = self.desktop.run(focus_args)
        except UiaError as exc:
            if exc.code != "ACTION_FAILED":
                raise
            self.log.write(
                {
                    "event": "focus_retry",
                    "stage": self._stage,
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                    "code": exc.code,
                },
                secrets=[self._password],
            )
            snapshot = self._snapshot(window, stage="readback_focus_retry")
            if classify_snapshot(snapshot, self.session.config.helper_epf).kind != "login":
                return self._finish("unknown_dialog", window, snapshot, capture=False)
            self._stage = "focus_window"
            try:
                focus_response = self.desktop.run(focus_args)
            except UiaError as retry_exc:
                if retry_exc.code != "ACTION_FAILED":
                    raise
                self.log.write(
                    {
                        "event": "focus_bypass_physical",
                        "stage": self._stage,
                        "pid": self.session.pid,
                        "window_id": window.window_id,
                        "code": retry_exc.code,
                    },
                    secrets=[self._password],
                )
                focus_response = {"data": {}}
        self.log.write(
            {
                "event": "window_focus",
                "stage": self._stage,
                "pid": self.session.pid,
                "window_id": window.window_id,
                "delivery": focus_response.get("data", {})
                .get("disposition", {})
                .get("delivery"),
            },
            secrets=[self._password],
        )

        snapshot = self._snapshot(window, stage="readback_focus_window")
        if classify_snapshot(snapshot, self.session.config.helper_epf).kind != "login":
            return self._finish("unknown_dialog", window, snapshot, capture=False)
        users, passwords, buttons = _login_candidates(_nodes(snapshot))
        if len(passwords) != 1 or len(buttons) != 1:
            return self._finish("unknown_dialog", window, snapshot)
        login_ref = _valid_ref(buttons[0])
        if login_ref is None:
            return self._finish("unknown_dialog", window, snapshot)

        self._stage = "login_bounds"
        bounds_response = self.desktop.run(["get", login_ref, "--property", "bounds"])
        center, bounds = _login_center(bounds_response)
        self.log.write(
            {
                "event": "login_bounds",
                "stage": self._stage,
                "pid": self.session.pid,
                "window_id": window.window_id,
                "center": center,
                "bounds": bounds,
            },
            secrets=[self._password],
        )

        before_path = self.artifacts / "login-click-before.png"
        after_path = self.artifacts / "login-click-after.png"
        self._capture_login_screenshot(
            window, before_path, trace_path, "click_before"
        )
        self.login_attempts += 1
        if self.login_delivery == "space":
            self._stage = "login_space"
            response = self.desktop.run(
                ["--headed", "press", "space", "--window-id", window.window_id]
            )
            self.log.write(
                {
                    "event": "login_space",
                    "stage": self._stage,
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                    "delivery": response.get("data", {})
                    .get("disposition", {})
                    .get("delivery"),
                },
                secrets=[self._password],
            )
            return None
        if self.login_delivery == "semantic":
            self._stage = "login_semantic_click"
            response = self.desktop.run(["click", login_ref])
            self.log.write(
                {
                    "event": "login_semantic_click",
                    "stage": self._stage,
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                    "delivery": response.get("data", {})
                    .get("disposition", {})
                    .get("delivery"),
                },
                secrets=[self._password],
            )
            return None
        self._stage = "login_mouse_click"
        try:
            response = self.desktop.run(
                [
                    "--headed",
                    "mouse-click",
                    "--xy",
                    center,
                    "--count",
                    "1",
                    "--trace",
                    str(trace_path),
                ]
            )
        except UiaError:
            self._capture_login_screenshot(window, after_path, trace_path, "click_after")
            self._stage = "login_mouse_click"
            raise
        try:
            self._capture_login_screenshot(window, after_path, trace_path, "click_after")
        except UiaError as exc:
            if exc.code != "WINDOW_NOT_FOUND":
                raise
            self.log.write(
                {
                    "event": "login_window_closed",
                    "stage": "login_click_after",
                    "pid": self.session.pid,
                    "window_id": window.window_id,
                },
                secrets=[self._password],
            )
            return None
        self._stage = "login_mouse_click"
        self.log.write(
            {
                "event": "login_mouse_click",
                "stage": self._stage,
                "pid": self.session.pid,
                "window_id": window.window_id,
                "delivery": response.get("data", {})
                .get("disposition", {})
                .get("delivery"),
                "trace": str(trace_path),
                "click_before": str(before_path),
                "click_after": str(after_path),
            },
            secrets=[self._password],
        )
        return None

    def _capture_login_screenshot(
        self,
        window: Window,
        path: Path,
        trace_path: Path,
        evidence_key: str,
    ) -> None:
        self._stage = f"login_{evidence_key}"
        self.desktop.run(
            [
                "screenshot",
                "--window-id",
                window.window_id,
                "--trace",
                str(trace_path),
                str(path),
            ]
        )
        if not path.is_file():
            raise UiaError("INVALID_RESPONSE", "Login screenshot was not created")
        self._login_artifacts[evidence_key] = str(path)

    def _physical_dialog_click(self, window: Window, ref: str) -> None:
        trace_path = self.artifacts / "dialog-mouse-trace.jsonl"
        self.desktop.run(
            [
                "--headed",
                "focus-window",
                "--app",
                APP_NAME,
                "--window-id",
                window.window_id,
                "--trace",
                str(trace_path),
            ]
        )
        response = self.desktop.run(["get", ref, "--property", "bounds"])
        center, _ = _login_center(response)
        self.desktop.run(
            [
                "--headed",
                "mouse-click",
                "--xy",
                center,
                "--count",
                "1",
                "--trace",
                str(trace_path),
            ]
        )

    def _act_on_dialog(
        self, window: Window, snapshot: dict, action: StartupAction
    ) -> StartupResult | None:
        identity = (window.window_id, action.kind)
        if identity in self._acted or action.ref is None:
            return self._finish("unknown_dialog", window, snapshot)
        self._acted.add(identity)
        self._stage = action.kind
        if action.kind == "confirm_helper":
            self._physical_dialog_click(window, action.ref)
        else:
            self.desktop.run(["click", action.ref])
        self.log.write(
            {
                "event": action.kind,
                "pid": self.session.pid,
                "window_id": window.window_id,
                "ref": action.ref,
            },
            secrets=[self._password],
        )
        try:
            readback = self._snapshot(window, stage=f"readback_{action.kind}")
        except UiaError as exc:
            if exc.code != "WINDOW_NOT_FOUND":
                raise
            return None
        if classify_snapshot(readback, self.session.config.helper_epf).kind == action.kind:
            return self._finish("unknown_dialog", window, readback)
        return None

    def _ready(self, window: Window, snapshot: dict) -> StartupResult:
        self._stage = "negative_control"
        response = self.desktop.run(
            [
                "find",
                "--app",
                APP_NAME,
                "--window-id",
                window.window_id,
                "--text",
                NEGATIVE_CONTROL,
                "--exact",
                "--limit",
                "2",
            ]
        )
        matches = response.get("data", {}).get("matches")
        if not isinstance(matches, list):
            raise UiaError("INVALID_RESPONSE", "find envelope has no data.matches")
        if matches:
            return self._finish(
                "unknown_dialog", window, snapshot, negative_control=matches
            )
        return self._finish("ready", window, snapshot, negative_control=matches)

    def _observation_event(
        self,
        stage: str,
        window: Window,
        attempt: int,
        code: str,
        outcome: str,
    ) -> None:
        self.log.write(
            {
                "event": "snapshot_observation",
                "stage": stage,
                "pid": self.session.pid,
                "window_id": window.window_id,
                "attempt": attempt,
                "code": code,
                "outcome": outcome,
            },
            secrets=[self._password],
        )

    def _snapshot(self, window: Window, stage: str = "snapshot") -> dict:
        self._current_window = window
        attempt = 0
        while True:
            attempt += 1
            self._snapshot_attempt = attempt
            self._stage = stage
            try:
                snapshot = self.desktop.run(
                    [
                        "snapshot",
                        "--app",
                        APP_NAME,
                        "--window-id",
                        window.window_id,
                        "--timeout-ms",
                        SNAPSHOT_TIMEOUT_MS,
                    ]
                )
                actual_id = _data(snapshot).get("window", {}).get("id")
                if actual_id != window.window_id:
                    raise UiaError("INVALID_RESPONSE", "Snapshot window identity differs")
            except UiaError as exc:
                if exc.code != "APP_UNRESPONSIVE" or self._deadline is None:
                    self._observation_event(
                        stage, window, attempt, exc.code, "error"
                    )
                    raise
                remaining = self._deadline - time.monotonic()
                if remaining > 0:
                    time.sleep(min(self.poll_interval, remaining))
                if time.monotonic() < self._deadline:
                    self._observation_event(
                        stage, window, attempt, exc.code, "retry"
                    )
                    continue
                self._persistent_observation = True
                self._observation_event(
                    stage, window, attempt, exc.code, "deadline"
                )
                raise
            self._observation_event(
                stage, window, attempt, "OK", "success"
            )
            self._last_window = window
            self._last_snapshot = snapshot
            return snapshot

    @staticmethod
    def _desktop_blocked(status: dict) -> bool:
        def walk(value: object) -> bool:
            if isinstance(value, dict):
                for key, item in value.items():
                    normalized = str(key).casefold()
                    if normalized in {"locked", "desktop_locked"} and item is True:
                        return True
                    if normalized in {"interactive", "desktop_interactive"} and item is False:
                        return True
                    if walk(item):
                        return True
            elif isinstance(value, list):
                return any(walk(item) for item in value)
            return False

        return walk(status.get("data", {}))

    @staticmethod
    def _password_delivery_confirmed(response: dict) -> bool:
        data = response.get("data", {})
        delivery = data.get("disposition", {}).get("delivery")
        if delivery == "delivered_verified":
            return True
        if delivery != "delivered_unverified":
            return False

        def secure_reason(value: object) -> bool:
            if isinstance(value, dict):
                return any(
                    key == "verification_reason" and item == "secure_field"
                    or secure_reason(item)
                    for key, item in value.items()
                )
            if isinstance(value, list):
                return any(secure_reason(item) for item in value)
            return False

        return secure_reason(data)

    def _finish(
        self,
        status: str,
        window: Window | None,
        snapshot: dict | None,
        capture: bool = True,
        negative_control: list | None = None,
    ) -> StartupResult:
        evidence = {
            "log": str(self.log.path),
            "pid": self.session.pid,
            "login_attempts": self.login_attempts,
            "negative_control": negative_control or [],
        }
        evidence.update(self._error_evidence)
        evidence.update(self._login_artifacts)
        if snapshot is not None:
            snapshot_path = self.artifacts / f"{status}-snapshot.json"
            write_json(snapshot_path, snapshot, secrets=[self._password])
            evidence["snapshot"] = str(snapshot_path)
        can_capture = capture and window is not None and snapshot is not None
        if can_capture and any(
            "пароль" in str(item.get("name", "")).casefold()
            for item in _nodes(snapshot)
        ):
            can_capture = False
        if can_capture:
            screenshot_path = self.artifacts / f"{status}.png"
            self.desktop.run(
                [
                    "screenshot",
                    "--window-id",
                    window.window_id,
                    str(screenshot_path),
                ]
            )
            if screenshot_path.is_file():
                evidence["screenshot"] = str(screenshot_path)
        self.log.write(
            {
                "event": "startup_finished",
                "status": status,
                "pid": self.session.pid,
                "window_id": window.window_id if window else None,
                "login_attempts": self.login_attempts,
            },
            secrets=[self._password],
        )
        return StartupResult(status, window.window_id if window else None, evidence)
