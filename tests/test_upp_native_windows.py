import asyncio

from test_upp_mcp import PROFILE, make_server
from test_upp_native_tables import TableNative, _refs
from upp_mcp.config import UppConfig
from upp_mcp.server import UppMcp, create_mcp

WINDOW_ACTIONS = {
    "get_active_window",
    "get_current_error",
    "current_modified",
    "get_current_element",
    "wait_for_closing",
    "get_user_message_texts",
    "answer_dialog",
}


class WindowNative(TableNative):
    def call(self, action, check=True, **kwargs):
        if action not in WINDOW_ACTIONS:
            return super().call(action, check=check, **kwargs)
        self.calls.append((action, kwargs))
        if action == "get_active_window":
            return {
                "key": "frame-1",
                "handle": 101,
                "class": "SecondaryFrame",
                "title": "Склады",
                "platform_version": "8.3.24.1758",
            }
        if action == "get_current_error":
            return {"ok": True, "error": None, "details": []}
        if action == "current_modified":
            return {"ok": True, "modified": True}
        if action == "get_current_element":
            return {
                "ok": True,
                "item": [
                    {
                        "key": "field-1",
                        "handle": 303,
                        "class": "InputField",
                        "name": "Наименование",
                        "title": "Наименование",
                    }
                ],
            }
        if action == "wait_for_closing":
            return {"ok": True, "closed_title": kwargs["window_title"]}
        if action == "get_user_message_texts":
            return {"ok": True, "messages": ["Тестовое сообщение"]}
        if action == "answer_dialog":
            return {
                "ok": True,
                "answered": "Нет" if kwargs["confirm"] is False else "Да",
                "question": "Сохранить изменения?",
            }
        raise AssertionError(action)


def test_native_window_form_message_and_dialog_actions(tmp_path):
    native = WindowNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    _, form_ref = _refs(server)

    active = server.tc_app("get_active_window")
    error = server.tc_app("get_current_error")
    modified = server.tc_form("current_modified", form_ref)
    current = server.tc_form("get_current_element", form_ref)
    closed = server.tc_form("wait_for_closing", window_title="Склады", timeout=0)
    messages = server.tc_window("get_user_message_texts")
    answered = server.tc_window("answer_dialog", confirm=False, timeout=0)

    assert active["ref"]
    assert active["title"] == "Склады"
    assert active["platform_version"] == "8.3.24.1758"
    assert "key" not in active
    assert "handle" not in active
    assert error["error"] is None
    assert modified["modified"] is True
    assert current["item"][0]["ref"]
    assert "key" not in current["item"][0]
    assert "handle" not in current["item"][0]
    assert closed["closed_title"] == "Склады"
    assert messages["messages"] == ["Тестовое сообщение"]
    assert answered["answered"] == "Нет"
    assert answered["question"] == "Сохранить изменения?"

    calls = [row for row in native.calls if row[0] in WINDOW_ACTIONS]
    for action, kwargs in calls:
        if action in {"current_modified", "get_current_element"}:
            assert kwargs == {"key": "form-1", "handle": 201}
    assert calls[-2][0] == "get_user_message_texts"
    assert calls[-1] == ("answer_dialog", {"confirm": False, "timeout": 0})


def test_native_form_rejects_table_ref_before_client_call(tmp_path):
    native = WindowNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)
    native.calls.clear()

    result = server.tc_form("current_modified", table_ref)

    assert result["code"] == "invalid_args"
    assert native.calls == []


def test_form_tool_is_registered(tmp_path):
    runtime = UppMcp(UppConfig.load(PROFILE), tmp_path / "artifacts", desktop=object())

    tools = asyncio.run(create_mcp(runtime).list_tools())

    assert "tc_form" in {tool.name for tool in tools}


class OrdinaryDialogNative(WindowNative):
    def __init__(self):
        super().__init__()
        self.windows.append(
            {
                "key": "dialog-1",
                "handle": 601,
                "class": "SecondaryFrame",
                "title": "1С:Предприятие",
            }
        )

    def call(self, action, check=True, **kwargs):
        if action == "answer_dialog":
            self.calls.append((action, kwargs))
            return {"ok": True, "answered": None, "question": None}
        if action == "find_objects" and kwargs.get("root_key") == "dialog-1":
            self.calls.append((action, kwargs))
            return {
                "ok": True,
                "objects": [
                    {
                        "key": "button-yes",
                        "handle": 601,
                        "class": "Button",
                        "name": "Кнопка1",
                        "title": "Да",
                    },
                    {
                        "key": "button-no",
                        "handle": 602,
                        "class": "Button",
                        "name": "Кнопка2",
                        "title": "Нет",
                    },
                    {
                        "key": "button-cancel",
                        "handle": 603,
                        "class": "Button",
                        "name": "Кнопка3",
                        "title": "Отмена",
                    },
                    {
                        "key": "message-1",
                        "handle": 604,
                        "class": "EditField",
                        "type": "LabelField",
                        "title": "Данные были изменены. Сохранить изменения?",
                    },
                ],
            }
        if action == "click" and kwargs.get("key") == "button-no":
            self.calls.append((action, kwargs))
            self.windows = [row for row in self.windows if row.get("key") != "dialog-1"]
            return {"ok": True, "target": "button-no"}
        return super().call(action, check=check, **kwargs)


def test_ordinary_dialog_uses_explicit_window_and_native_no_button(tmp_path):
    native = OrdinaryDialogNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    native.calls.clear()

    result = server.tc_window("answer_dialog", confirm=False, timeout=0)

    assert result["ok"] is True
    assert result["answered"] == "Нет"
    assert result["question"] == "Данные были изменены. Сохранить изменения?"
    assert result["verification"] == "application_windows"
    assert all(row.get("key") != "dialog-1" for row in native.windows)
    clicks = [row for row in native.calls if row[0] == "click"]
    assert clicks == [("click", {"key": "button-no", "handle": 602})]
    serialized = __import__("json").dumps(result)
    assert "button-no" not in serialized
    assert "handle" not in serialized


def test_ordinary_dialog_without_dialog_does_not_click(tmp_path):
    native = OrdinaryDialogNative()
    native.windows = [row for row in native.windows if row.get("key") != "dialog-1"]
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    native.calls.clear()

    result = server.tc_window("answer_dialog", confirm=False, timeout=0)

    assert result["answered"] is None
    assert not any(row[0] == "click" for row in native.calls)


class FailedDialogNative(OrdinaryDialogNative):
    def call(self, action, check=True, **kwargs):
        if action == "answer_dialog":
            self.calls.append((action, kwargs))
            return {"ok": False, "code": "operation_failed", "answered": None}
        return super().call(action, check=check, **kwargs)


def test_ordinary_dialog_failure_does_not_fallback_to_click(tmp_path):
    native = FailedDialogNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    native.calls.clear()

    result = server.tc_window("answer_dialog", confirm=False, timeout=0)

    assert result["code"] == "operation_failed"
    assert not any(row[0] == "click" for row in native.calls)
