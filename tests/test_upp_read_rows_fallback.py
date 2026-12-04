from test_upp_mcp import make_server
from test_upp_native_tables import TableNative, _refs


class FallbackNative(TableNative):
    def __init__(self):
        super().__init__()
        self.selection = []
        self.rows = ["row-1", "row-2", "row-3"]
        self.index = 0

    def call(self, action, check=True, **kwargs):
        if action == "read_rows":
            self.calls.append((action, kwargs))
            return {
                "ok": False,
                "target": "table-1",
                "rows": [],
                "row_count": None,
                "error": "the active window changed or is unavailable; inspect it before continuing",
            }
        if action == "select_all_rows":
            self.calls.append((action, kwargs))
            self.selection = self.selection[:1] or self.rows[:1]
            return {"ok": True, "target": "table-1", "action": "select_all"}
        if action == "goto_first_row":
            self.calls.append((action, kwargs))
            self.index = 0
            self.selection = self.rows[:1]
            return {"ok": True, "target": "table-1", "action": "first_row"}
        if action == "goto_next_row":
            self.calls.append((action, kwargs))
            self.index = min(self.index + 1, len(self.rows) - 1)
            self.selection = [self.rows[self.index]]
            return {"ok": True, "target": "table-1", "action": "next_row"}
        if action == "get_selected_rows":
            self.calls.append((action, kwargs))
            return {
                "ok": True,
                "target": "table-1",
                "rows": [{"Код": row} for row in self.selection],
            }
        if action == "goto_row" and not kwargs.get("column") and not kwargs.get("fields"):
            self.calls.append((action, kwargs))
            self.selection = [] if kwargs["toggle_selection"] else self.selection[:1]
            return {"ok": True, "target": "table-1", "criteria": {}}
        return super().call(action, check=check, **kwargs)


def test_read_rows_falls_back_without_active_window_and_clears_selection(tmp_path):
    native = FallbackNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)

    result = server.tc_table("read_rows", table_ref, max_rows=2)

    assert result["ok"] is True
    assert result["row_count"] == 3
    assert result["returned_rows"] == 2
    assert result["truncated"] is True
    assert result["selection_cleared"] is True
    assert result["complete"] is False
    assert result["stop_reason"] == "repeated_row"
    assert result["compatibility"] == "ordinary_active_window"
    assert native.selection == []
    assert [action for action, _ in native.calls].count("get_selected_rows") >= 3


def test_read_rows_does_not_use_active_window_fallback_for_other_errors(tmp_path):
    native = FallbackNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    table_ref, _ = _refs(server)

    def other_error(action, check=True, **kwargs):
        if action == "read_rows":
            return {"ok": False, "target": "table-1", "error": "row_edit_pending"}
        return TableNative.call(native, action, check=check, **kwargs)

    native.call = other_error

    result = server.tc_table("read_rows", table_ref)

    assert result["ok"] is False
    assert result["error"] == "row_edit_pending"
    assert "selection_cleared" not in result
    assert not any(action == "select_all_rows" for action, _ in native.calls)
