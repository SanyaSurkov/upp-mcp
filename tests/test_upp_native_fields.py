from test_upp_mcp import FakeNative, make_server, read_log


class FieldNative(FakeNative):
    def __init__(self):
        super().__init__()
        self.objects.append(
            {
                "key": "field-1",
                "handle": 303,
                "class": "InputField",
                "name": "Наименование",
                "title": "Наименование",
                "type": "input",
            }
        )

    def call(self, action, check=True, **kwargs):
        if action not in {
            "get_text",
            "is_visible",
            "is_enabled",
            "activate",
            "click",
            "input_text",
        }:
            return super().call(action, check=check, **kwargs)
        self.calls.append((action, kwargs))
        responses = {
            "get_text": {"ok": True, "text": "Старое", "key": "field-1", "handle": 303},
            "is_visible": {"ok": True, "visible": True},
            "is_enabled": {"ok": True, "enabled": True},
            "activate": {"ok": True, "changed": True},
            "click": {
                "ok": True,
                "changed": True,
                "value_before": "Старое",
                "value_after": "Новое",
            },
            "input_text": {
                "ok": True,
                "changed": True,
                "committed": True,
                "value_after": kwargs.get("text"),
            },
        }
        return responses[action]


def _field_ref(server, native):
    server.tc_session("launch_client")
    window_ref = server.tc_app("list_windows")["native_windows"][0]["id"]
    objects = server.tc_find("find_objects", window_id=window_ref)["objects"]
    return next(row["ref"] for row in objects if row.get("class") == "InputField")


def test_native_semantic_field_actions_use_opaque_ref_and_preserve_results(tmp_path):
    native = FieldNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    ref = _field_ref(server, native)

    text = server.tc_field("get_text", ref)
    visible = server.tc_field("is_visible", ref)
    enabled = server.tc_field("is_enabled", ref)
    activated = server.tc_field("activate", ref)
    clicked = server.tc_field("click", ref)
    entered = server.tc_field("input_text", ref, text="secret-value", finish=False)

    assert text == {
        "ok": True,
        "text": "Старое",
        "ref": ref,
        "connection_id": "upp-4242",
        "facade_request_id": text["facade_request_id"],
        "command_class": "read",
        "complete": True,
        "truncated": False,
    }
    assert visible["visible"] is True
    assert enabled["enabled"] is True
    assert activated["changed"] is True
    assert clicked["value_before"] == "Старое"
    assert clicked["value_after"] == "Новое"
    assert entered["committed"] is True
    assert entered["value_after"] == "secret-value"

    calls = [row for row in native.calls if row[0] in {
        "get_text", "is_visible", "is_enabled", "activate", "click", "input_text"
    }]
    assert [row[0] for row in calls] == [
        "get_text",
        "is_visible",
        "is_enabled",
        "activate",
        "click",
        "input_text",
    ]
    for action, kwargs in calls:
        assert kwargs["key"] == "field-1"
        assert kwargs["handle"] == 303
    assert calls[-1][1]["finish"] is False
    assert "secret-value" not in read_log(server)
    assert "key" not in clicked
    assert "handle" not in clicked


def test_native_field_stale_ref_does_not_call_testclient(tmp_path):
    native = FieldNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    native.calls.clear()

    result = server.tc_field("get_text", "n:forged")

    assert result["ok"] is False
    assert result["code"] == "stale_ref"
    assert native.calls == []
