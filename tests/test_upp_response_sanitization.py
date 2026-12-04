from test_upp_mcp import make_server
from test_upp_native_fields import FieldNative, _field_ref
from test_upp_native_tables import TableNative, _refs


class ResponseNative(TableNative):
    def call(self, action, check=True, **kwargs):
        if action == "click":
            self.calls.append((action, kwargs))
            return {
                "ok": True,
                "target": "field-1",
                "changed": True,
                "window": {
                    "key": "frame-2",
                    "handle": 505,
                    "class": "SecondaryFrame",
                    "title": "Склады",
                },
                "failure_context": {
                    "complete": False,
                    "target": {
                        "key": "field-1",
                        "handle": 303,
                        "class": "InputField",
                    },
                },
            }
        if action == "get_cell_text":
            self.calls.append((action, kwargs))
            return {
                "ok": True,
                "target": "table-1",
                "text": None,
                "suggested_call": {
                    "tool": "tc_field",
                    "arguments": {
                        "action": "is_visible",
                        "key": "field-1",
                        "handle": 303,
                    },
                },
            }
        if action == "close_window":
            self.calls.append((action, kwargs))
            return {
                "ok": False,
                "target": "frame-1",
                "code": "close_unverified",
                "closed": None,
            }
        return super().call(action, check=check, **kwargs)


def test_click_sanitizes_target_window_and_failure_context(tmp_path):
    native = ResponseNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    ref = _field_ref(server, native)

    result = server.tc_field("click", ref)

    assert result["target"] == ref
    assert result["window"]["ref"]
    assert "key" not in result["window"]
    assert "handle" not in result["window"]
    assert result["failure_context"]["target"]["ref"]
    assert "key" not in result["failure_context"]["target"]
    assert "handle" not in result["failure_context"]["target"]
    assert "field-1" not in str(result)
    assert "frame-2" not in str(result)


def test_cell_suggested_call_uses_opaque_ref(tmp_path):
    native = ResponseNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)

    result = server.tc_field("get_cell_text", table_ref, column="Код")

    arguments = result["suggested_call"]["arguments"]
    assert result["target"] == table_ref
    assert arguments["action"] == "is_visible"
    assert arguments["ref"]
    assert "key" not in arguments
    assert "handle" not in arguments
    assert "field-1" not in str(result)


def test_close_error_uses_opaque_window_ref(tmp_path):
    native = ResponseNative()
    native.close_removes = False
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    window_ref = server.tc_app("list_windows")["native_windows"][0]["id"]

    result = server.tc_window("close_window", window_ref)

    assert result["code"] == "close_unverified"
    assert result["target"] == window_ref
    assert "frame-1" not in str(result)
