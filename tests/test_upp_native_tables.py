import asyncio

import pytest

from test_upp_mcp import PROFILE, make_server
from test_upp_native_fields import FieldNative
from upp_mcp.config import UppConfig
from upp_mcp.server import UppMcp, create_mcp
from upp_mcp.uia import UiaError

TABLE_ACTIONS = {
    "read_rows",
    "get_selected_rows",
    "get_current_item",
    "goto_first_row",
    "goto_last_row",
    "goto_next_row",
    "goto_previous_row",
    "goto_row",
    "choose_row",
    "change_row",
}


class TableNative(FieldNative):
    def call(self, action, check=True, **kwargs):
        if action not in TABLE_ACTIONS:
            return super().call(action, check=check, **kwargs)
        self.calls.append((action, kwargs))
        if action == "read_rows":
            return {
                "ok": True,
                "row_count": 1,
                "rows": [{"Код": "01227", "Наименование": "Контрагент"}],
                "complete": True,
            }
        if action == "get_selected_rows":
            return {"ok": True, "rows": [{"Код": "01227"}]}
        if action == "get_current_item":
            return {
                "ok": True,
                "item": [
                    {
                        "key": "row-1",
                        "handle": 404,
                        "class": "TableRow",
                        "name": "01227",
                        "title": "Контрагент",
                    }
                ],
            }
        if action == "choose_row":
            return {
                "ok": True,
                "target": "table-1",
                "action": "choose_row",
                "changed": True,
                "value_before": "frame-1",
                "value_after": "frame-2",
            }
        if action == "change_row":
            return {"ok": True, "target": "table-1", "action": "change_row"}
        return {
            "ok": True,
            "found": True,
            "changed": True,
            "value_before": "Прежняя",
            "value_after": "Новая",
        }


def _refs(server):
    server.tc_session("launch_client")
    window_ref = server.tc_app("list_windows")["native_windows"][0]["id"]
    objects = server.tc_find("find_objects", window_id=window_ref)["objects"]
    return (
        next(row["ref"] for row in objects if row.get("class") == "Table"),
        next(row["ref"] for row in objects if row.get("class") == "UnmanagedForm"),
    )


def test_native_table_read_and_navigation_actions(tmp_path):
    native = TableNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)

    rows = server.tc_table("read_rows", table_ref, max_rows=25)
    selected = server.tc_table("get_selected_rows", table_ref)
    current = server.tc_table("get_current_item", table_ref)
    first = server.tc_table("goto_first_row", table_ref, column="Код")
    last = server.tc_table("goto_last_row", table_ref)
    next_row = server.tc_table("goto_next_row", table_ref, toggle_selection=True)
    previous = server.tc_table("goto_previous_row", table_ref)
    sought = server.tc_table(
        "goto_row",
        table_ref,
        column="Код",
        value="01227",
        direction="up",
        fields={"Наименование": "Контрагент"},
    )
    chosen = server.tc_table("choose_row", table_ref)
    changed = server.tc_table("change_row", table_ref)

    assert rows["rows"][0]["Код"] == "01227"
    assert selected["rows"] == [{"Код": "01227"}]
    assert current["item"][0]["ref"]
    assert current["item"][0]["class"] == "TableRow"
    assert "key" not in current["item"][0]
    assert "handle" not in current["item"][0]
    assert first["changed"] is True
    assert last["changed"] is True
    assert next_row["changed"] is True
    assert previous["changed"] is True
    assert sought["found"] is True
    assert chosen["target"] == table_ref
    assert chosen["value_before"]
    assert chosen["value_after"]
    assert changed["target"] == table_ref
    serialized = __import__("json").dumps(chosen)
    assert "frame-1" not in serialized
    assert "frame-2" not in serialized
    assert "table-1" not in serialized

    calls = [row for row in native.calls if row[0] in TABLE_ACTIONS]
    assert [row[0] for row in calls] == [
        "read_rows",
        "get_selected_rows",
        "get_current_item",
        "goto_first_row",
        "goto_last_row",
        "goto_next_row",
        "goto_previous_row",
        "goto_row",
        "choose_row",
        "change_row",
    ]
    for _, kwargs in calls:
        assert kwargs["key"] == "table-1"
        assert kwargs["handle"] == 202
    assert calls[0][1]["max_rows"] == 25
    assert calls[3][1]["column"] == "Код"
    assert calls[5][1]["toggle_selection"] is True
    assert calls[7][1]["direction"] == "up"
    assert calls[7][1]["fields"] == {"Наименование": "Контрагент"}


def test_native_table_rejects_wrong_class_and_unknown_action(tmp_path):
    native = TableNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, form_ref = _refs(server)
    native.calls.clear()

    wrong_class = server.tc_table("read_rows", form_ref)
    with pytest.raises(UiaError) as caught:
        server.tc_table("delete_rows", table_ref)

    assert wrong_class["code"] == "invalid_args"
    assert caught.value.code == "invalid_action"
    assert native.calls == []


def test_table_tool_is_registered(tmp_path):
    runtime = UppMcp(UppConfig.load(PROFILE), tmp_path / "artifacts", desktop=object())

    tools = asyncio.run(create_mcp(runtime).list_tools())

    assert "tc_table" in {tool.name for tool in tools}
