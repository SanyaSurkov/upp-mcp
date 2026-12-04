from test_upp_mcp import make_server
from test_upp_native_tables import TableNative


class NavigationNative(TableNative):
    def call(self, action, check=True, **kwargs):
        if action == "execute_command":
            self.calls.append((action, kwargs))
            return {
                "ok": True,
                "window": {
                    "key": "frame-2",
                    "handle": 505,
                    "class": "SecondaryFrame",
                    "title": "Склады",
                    "url": "e1cib/list/Справочник.Склады",
                },
            }
        return super().call(action, check=check, **kwargs)


def test_execute_command_projects_opened_window_without_native_address(tmp_path):
    native = NavigationNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")

    result = server.tc_window(
        "execute_command", command="e1cib/list/Справочник.Склады"
    )

    assert result["window"]["ref"]
    assert result["window"]["title"] == "Склады"
    assert result["window"]["url"] == "e1cib/list/Справочник.Склады"
    assert "key" not in result["window"]
    assert "handle" not in result["window"]
