from test_upp_mcp import make_server
from test_upp_native_tables import TableNative, _refs


class TreeNative(TableNative):
    def call(self, action, check=True, **kwargs):
        if action in {"expand", "collapse"}:
            self.calls.append((action, kwargs))
            return {"ok": True, "target": "table-1", "expanded": action == "expand"}
        return super().call(action, check=check, **kwargs)


def test_native_tree_expand_and_collapse_use_row_criteria(tmp_path):
    native = TreeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)

    expanded = server.tc_table(
        "expand",
        table_ref,
        column="Наименование",
        value="Склады (места хранения)",
        subordinates=True,
    )
    collapsed = server.tc_table("collapse", table_ref)

    assert expanded["expanded"] is True
    assert collapsed["expanded"] is False
    expand_call = next(kwargs for action, kwargs in native.calls if action == "expand")
    assert expand_call["row_column"] == "Наименование"
    assert expand_call["row_value"] == "Склады (места хранения)"
    assert expand_call["subordinates"] is True
    assert expand_call["key"] == "table-1"
    assert expand_call["handle"] == 202
