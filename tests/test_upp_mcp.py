import copy
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from upp_mcp.config import UppConfig
from upp_mcp.server import UppMcp
from upp_mcp.startup import StartupResult
from upp_mcp.uia import Window

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "tests" / "ui" / "upp-mcp.yaml"
PID = 4242


class FakeProcess:
    def __init__(self):
        self.pid = PID
        self.returncode = None

    def poll(self):
        return self.returncode


class FakeOwner:
    def __init__(self, config):
        self.config = config
        self.process = FakeProcess()
        self.pid = PID
        self.port = 63875
        self.process_start_time = 1762680000.25
        self.stop_calls = []

    def validate_running(self):
        return self

    def stop(self, graceful_timeout=15, force=False):
        self.stop_calls.append((graceful_timeout, force))
        self.process.returncode = 0
        return "closed"

    def manifest(self, session_uuid, mode, window_id):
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


class FakeRunner:
    def __init__(self, owner, artifacts):
        self.owner = owner

    def run(self):
        return StartupResult("ready", "w-own", {"negative_control": []})


class FakeDesktop:
    def __init__(self):
        self.window = Window("w-own", PID, "TestInfobase")
        self.tree = {
            "role": "window",
            "name": "TestInfobase",
            "children": [
                {
                    "role": "button",
                    "name": "Открыть",
                    "ref_id": "@s1:e1",
                    "available_actions": ["Click"],
                },
                {
                    "role": "textfield",
                    "name": "Поле",
                    "value": "old",
                    "ref_id": "@s1:e2",
                    "available_actions": ["SetValue"],
                },
            ],
        }
        self.click_calls = []
        self.set_value_calls = []

    def windows_for_pid(self, pid):
        return [self.window] if pid == PID else []

    def snapshot(self, window_id):
        return {
            "ok": True,
            "data": {
                "complete": True,
                "window": {"id": window_id, "title": self.window.title},
                "tree": copy.deepcopy(self.tree),
            },
        }

    def run(self, args, timeout=30, secrets=()):
        command = args[0]
        if command == "snapshot":
            return self.snapshot(args[args.index("--window-id") + 1])
        if command == "get":
            ref, prop = args[1], args[3]
            node = next(node for node in self.tree["children"] if node["ref_id"] == ref)
            value = node.get("value") if prop == "value" else node.get("name")
            return {"ok": True, "data": {"value": value, "live": True}}
        if command == "click":
            self.click_calls.append(args[1])
            self.tree["children"][0]["name"] = "После"
            return {"ok": True, "data": {}}
        if command == "set-value":
            self.set_value_calls.append(args)
            self.tree["children"][1]["value"] = args[2]
            return {"ok": True, "data": {}}
        if command == "screenshot":
            Path(args[-1]).write_bytes(b"png")
            return {"ok": True, "data": {"path": args[-1]}}
        raise AssertionError(args)


class FakeNative:
    def __init__(self):
        self.calls = []
        self.closed = False
        self.close_removes = True
        self.unavailable = False
        self.unverified_close = False
        self.windows = [
            {
                "key": "frame-1",
                "handle": 101,
                "class": "SecondaryFrame",
                "name": "",
                "title": "Контрагенты",
                "type": None,
            }
        ]
        self.objects = [
            {
                "key": "form-1",
                "handle": 201,
                "class": "UnmanagedForm",
                "name": "ФормаСписка",
                "title": "Контрагенты",
                "type": "form",
            },
            {
                "key": "table-1",
                "handle": 202,
                "class": "Table",
                "name": "СправочникСписок",
                "title": "",
                "type": None,
            },
        ]

    def call(self, action, check=True, **kwargs):
        self.calls.append((action, kwargs))
        if action == "connect":
            return {"ok": True, "connection_id": "native-connection"}
        if action == "get_child_objects":
            assert kwargs == {"scope": "application"}
            if self.unavailable:
                return {
                    "ok": False,
                    "code": "target_unavailable",
                    "error": "The target element is unavailable",
                }
            return {"ok": True, "children": copy.deepcopy(self.windows)}
        if action == "find_objects":
            if kwargs.get("scope") == "application":
                return {"ok": True, "objects": copy.deepcopy(self.objects)}
            assert kwargs["root_key"] == "frame-1"
            if kwargs.get("title") is not None:
                return {"ok": True, "objects": []}
            return {"ok": True, "objects": copy.deepcopy(self.objects)}
        if action == "get_cell_text":
            assert kwargs == {
                "key": "table-1",
                "handle": 202,
                "column": "Код",
            }
            return {"ok": True, "text": "01227    "}
        if action == "close_window":
            assert kwargs == {"key": "frame-1"}
            if self.close_removes:
                self.windows = []
            if self.unverified_close:
                return {"ok": False, "code": "close_unverified", "closed": None}
            return {"ok": True, "closed": True}
        if action == "execute_command":
            return {"ok": True, "window": {"title": "Контрагенты"}}
        if action == "execute_code":
            return {"ok": True, "request_id": "request-code", "result": 2}
        if action == "execute_query":
            return {
                "ok": True,
                "columns": ["Поле1"],
                "rows": [{"Поле1": 1}],
                "returned_rows": 1,
                "truncated": False,
            }
        if action == "get_metadata":
            return {
                "ok": True,
                "object": {
                    "name": kwargs["name"],
                    "fields": [
                        {"name": "Справочник.Контрагенты.Реквизит.ИНН"}
                    ],
                },
            }
        raise AssertionError((action, kwargs))

    def close(self):
        self.closed = True


class FakePsutilProcess:
    def __init__(self, config, owner, start_delta=0):
        self.config = config
        self.owner = owner
        self.pid = owner.pid
        self.start_delta = start_delta

    def name(self):
        return "1cv8.exe"

    def exe(self):
        return str(self.config.exe)

    def cmdline(self):
        return [
            str(self.config.exe),
            "ENTERPRISE",
            f"/S{self.config.base}",
            "/TESTCLIENT",
            f"-TPort{self.owner.port}",
        ]

    def create_time(self):
        return self.owner.process_start_time + self.start_delta

    def is_running(self):
        return self.owner.process.poll() is None

    def wait(self, timeout):
        self.owner.process.returncode = 0
        return 0

    def kill(self):
        self.owner.process.returncode = 0


def make_server(
    tmp_path, desktop=None, native_factory=FakeNative, runner_factory=FakeRunner
):
    config = UppConfig.load(PROFILE)
    owners = []

    def session_factory(config, include_helper=False, managed_application=False):
        owner = FakeOwner(config)
        owner.include_helper = include_helper
        owner.managed_application = managed_application
        owners.append(owner)
        return owner

    server = UppMcp(
        config,
        tmp_path / "artifacts",
        desktop=desktop or FakeDesktop(),
        session_factory=session_factory,
        runner_factory=runner_factory,
        native_factory=native_factory,
    )
    return server, owners


def read_log(server):
    return Path(server.log.path).read_text(encoding="utf-8")


def test_session_launch_status_and_stop_return_connection_identity(tmp_path):
    from uuid import UUID

    native = FakeNative()
    server, owners = make_server(tmp_path, native_factory=lambda: native)

    launched = server.tc_session("launch_client")
    status = server.tc_session("list_connections")
    stopped = server.tc_session("stop_client")

    assert launched["ok"] is True
    assert launched["connection_id"] == "upp-4242"
    assert launched["pid"] == PID
    assert launched["window_id"] == "w-own"
    assert launched["process_start_time"] == 1762680000.25
    assert launched["mode"] == "ordinary"
    assert str(UUID(launched["session_uuid"])) == launched["session_uuid"]
    assert status["connections"] == [
        {
            "connection_id": "upp-4242",
            "session_uuid": launched["session_uuid"],
            "pid": PID,
            "process_start_time": 1762680000.25,
            "window_id": "w-own",
            "mode": "ordinary",
        }
    ]
    assert stopped.items() >= {"ok": True, "connection_id": "upp-4242", "status": "closed"}.items()
    assert stopped["command_class"] == "navigation"
    assert stopped["facade_request_id"]
    assert owners[0].stop_calls == [(15, False)]
    assert native.calls[0] == (
        "connect",
        {"port": 63875, "version": "8.3.24.1000"},
    )
    assert native.closed is True
    rows = [json.loads(line) for line in read_log(server).splitlines()]
    assert [row["action"] for row in rows] == [
        "launch_client",
        "list_connections",
        "stop_client",
    ]


def test_ui_calls_are_serialized(tmp_path):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    server, _ = make_server(tmp_path)
    first_entered = threading.Event()
    release_first = threading.Event()
    second_entered = threading.Event()

    def first():
        first_entered.set()
        assert release_first.wait(2)
        return {"ok": True}

    def second():
        second_entered.set()
        return {"ok": True}

    with ThreadPoolExecutor(max_workers=2) as pool:
        first_future = pool.submit(server._call, "snapshot", first)
        assert first_entered.wait(1)
        second_future = pool.submit(server._call, "find_objects", second)
        try:
            assert not second_entered.wait(0.1)
        finally:
            release_first.set()
        assert first_future.result(2)["ok"] is True
        assert second_future.result(2)["ok"] is True


def test_native_form_read_and_close_use_owned_refs(tmp_path):
    native = FakeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")

    listed = server.tc_app("list_windows")
    window_ref = listed["native_windows"][0]["id"]
    snapshot = server.tc_app("snapshot", window_id=window_ref)
    found = server.tc_find("find_objects", window_id=window_ref)
    negative = server.tc_find(
        "find_objects", window_id=window_ref, title="MCP_ЗАВЕДОМО_НЕТ"
    )
    table_ref = found["objects"][1]["ref"]
    cell = server.tc_field("get_cell_text", table_ref, column="Код")
    call_count = len(native.calls)
    forbidden = server.tc_find(
        "find_objects", window_id=window_ref, pid=PID + 1
    )

    assert listed["native_windows"] == [
        {
            "id": window_ref,
            "window_id": window_ref,
            "title": "Контрагенты",
            "class": "SecondaryFrame",
            "provider": "native",
        }
    ]
    assert snapshot["objects"] == found["objects"]
    assert found["objects"][0]["class"] == "UnmanagedForm"
    assert "key" not in found["objects"][0]
    assert "handle" not in found["objects"][0]
    assert negative["objects"] == []
    assert cell["text"] == "01227    "
    assert forbidden["code"] == "forbidden_pid"
    assert len(native.calls) == call_count
    closed = server.tc_window("close_window", window_ref)
    assert closed["ok"] is True
    assert closed["changed"] is True


def test_native_ref_from_previous_session_is_rejected(tmp_path):
    native = FakeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    old_ref = server.tc_app("list_windows")["native_windows"][0]["id"]
    server.tc_session("stop_client")
    server.tc_session("launch_client")
    new_ref = server.tc_app("list_windows")["native_windows"][0]["id"]
    assert new_ref != old_ref
    native.calls.clear()

    result = server.tc_app("snapshot", window_id=old_ref)

    assert result["ok"] is False
    assert result["code"] == "stale_ref"
    assert native.calls == []


def test_helper_operations_require_managed_mode(tmp_path):
    native = FakeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    native.calls.clear()

    code = server.tc_execute_code(code="Результат = 1 + 1;")
    query = server.tc_execute_query(query="ВЫБРАТЬ 1")
    metadata = server.tc_get_metadata(name="Справочник.Контрагенты")

    assert code["code"] == "helper_not_running"
    assert query["code"] == "helper_not_running"
    assert metadata["code"] == "helper_not_running"
    assert native.calls == []


def test_native_close_requires_window_readback(tmp_path):
    native = FakeNative()
    native.close_removes = False
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    window_ref = server.tc_app("list_windows")["native_windows"][0]["id"]

    result = server.tc_window("close_window", window_ref)

    assert result["ok"] is False
    assert result["code"] == "close_unverified"
    assert [action for action, _ in native.calls].count("close_window") == 1


def test_native_close_unverified_response_uses_window_readback(tmp_path):
    native = FakeNative()
    native.unverified_close = True
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")
    window_ref = server.tc_app("list_windows")["native_windows"][0]["id"]

    result = server.tc_window("close_window", window_ref)

    assert result["ok"] is True
    assert result["changed"] is True
    assert native.windows == []
    assert [action for action, _ in native.calls].count("close_window") == 1


def test_target_unavailable_invalidates_native_for_explicit_reconnect(tmp_path):
    native1 = FakeNative()
    native2 = FakeNative()
    clients = iter((native1, native2))
    server, owners = make_server(tmp_path, native_factory=lambda: next(clients))
    server.tc_session("launch_client")
    native1.unavailable = True

    failed = server.tc_app("list_windows")

    assert failed["code"] == "target_unavailable"
    assert native1.closed is True
    assert server.native is None

    connected = server.tc_session("connect")

    assert connected["ok"] is True
    assert len(owners) == 1
    assert server.native is native2
    assert server.tc_session("stop_client")["ok"] is True


def test_native_execute_command_uses_navigation_link(tmp_path):
    native = FakeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_client")

    result = server.tc_window(
        "execute_command", command="e1cib/list/Справочник.Контрагенты"
    )

    assert result["ok"] is True
    assert native.calls[-1] == (
        "execute_command",
        {"command": "e1cib/list/Справочник.Контрагенты"},
    )


def test_snapshot_find_missing_and_foreign_pid(tmp_path):
    server, _ = make_server(tmp_path)
    server.tc_session("launch_client")

    snapshot = server.tc_app("snapshot", pid=PID, window_id="w-own")
    missing = server.tc_find("find_objects", title="Несуществующее", pid=PID, window_id="w-own")
    forbidden = server.tc_app("snapshot", pid=PID + 1, window_id="w-own")

    assert snapshot["ok"] is True
    assert snapshot["data"]["complete"] is True
    assert next(row for row in snapshot["objects"] if row.get("ref"))["ref"] == "@s1:e1"
    assert missing["objects"] == []
    assert forbidden["ok"] is False
    assert forbidden["code"] == "forbidden_pid"


def test_field_get_click_and_input_read_back_values(tmp_path):
    desktop = FakeDesktop()
    server, _ = make_server(tmp_path, desktop)
    server.tc_session("launch_client")

    text = server.tc_field("get_text", "@s1:e1")
    clicked = server.tc_field("click", "@s1:e1")
    entered = server.tc_field("input_text", "@s1:e2", text="secret-value")

    assert text["value"] == "Открыть"
    assert clicked["ok"] is True
    assert clicked["changed"] is True
    assert clicked["value_after"] == "После"
    assert entered["changed"] is True
    assert entered["value_after"] == "secret-value"
    assert desktop.click_calls == ["@s1:e1"]
    assert desktop.set_value_calls == [["set-value", "@s1:e2", "secret-value"]]
    assert "secret-value" not in read_log(server)


def test_click_readback_uses_snapshot_not_stale_ref_get(tmp_path):
    class CountingDesktop(FakeDesktop):
        def __init__(self):
            super().__init__()
            self.text_reads = 0
            self.snapshots = 0

        def run(self, args, timeout=30, secrets=()):
            if args[0] == "get" and args[-1] == "text":
                self.text_reads += 1
            if args[0] == "snapshot":
                self.snapshots += 1
            return super().run(args, timeout=timeout, secrets=secrets)

    desktop = CountingDesktop()
    server, _ = make_server(tmp_path, desktop)
    server.tc_session("launch_client")

    result = server.tc_field("click", "@s1:e1")

    assert result["ok"] is True
    assert desktop.text_reads == 1
    assert desktop.snapshots == 2


def test_physical_click_fallback_and_explicit_delivery(tmp_path):
    from upp_mcp.uia import UiaError

    class PhysicalDesktop(FakeDesktop):
        def __init__(self):
            super().__init__()
            self.mouse_calls = []
            self.focus_calls = []

        def run(self, args, timeout=30, secrets=()):
            command_args = args[1:] if args[0] == "--headed" else args
            command = command_args[0]
            if command == "click":
                self.click_calls.append(command_args[1])
                raise UiaError("POLICY_DENIED", "Semantic delivery is unavailable")
            if command == "get" and command_args[-1] == "bounds":
                return {
                    "ok": True,
                    "data": {
                        "live": True,
                        "value": {"x": 100.0, "y": 200.0, "width": 80.0, "height": 40.0},
                    },
                }
            if command == "focus-window":
                self.focus_calls.append(command_args)
                return {"ok": True, "data": {}}
            if command == "mouse-click":
                self.mouse_calls.append(command_args)
                self.tree["children"][0]["name"] = "После"
                return {"ok": True, "data": {}}
            return super().run(args, timeout=timeout, secrets=secrets)

    for role, expected_focus_calls in (("button", 1), ("menuitem", 0)):
        desktop = PhysicalDesktop()
        desktop.tree["children"][0]["role"] = role
        server, _ = make_server(tmp_path, desktop)
        server.tc_session("launch_client")

        result = server.tc_field("click", "@s1:e1")

        assert result["ok"] is True
        assert result["delivery"] == "physical"
        assert result["changed"] is True
        assert desktop.click_calls == ["@s1:e1"]
        assert len(desktop.focus_calls) == expected_focus_calls
        assert len(desktop.mouse_calls) == 1
        assert desktop.mouse_calls[0][1:3] == ["--xy", "140.000,220.000"]

        explicit_desktop = PhysicalDesktop()
        explicit_desktop.tree["children"][0]["role"] = role
        explicit_server, _ = make_server(tmp_path, explicit_desktop)
        explicit_server.tc_session("launch_client")

        explicit_result = explicit_server.tc_field(
            "click", "@s1:e1", delivery="physical"
        )

        assert explicit_result["ok"] is True
        assert explicit_result["delivery"] == "physical"
        assert explicit_desktop.click_calls == []
        assert len(explicit_desktop.focus_calls) == expected_focus_calls
        assert len(explicit_desktop.mouse_calls) == 1


def test_disappeared_menu_item_uses_fresh_snapshot_readback(tmp_path):
    from upp_mcp.uia import UiaError

    class DisappearingDesktop(FakeDesktop):
        def __init__(self):
            super().__init__()
            self.text_reads = 0

        def run(self, args, timeout=30, secrets=()):
            if args[0] == "get" and args[1] == "@s1:e1":
                self.text_reads += 1
                if self.text_reads > 1:
                    raise UiaError("ACTION_FAILED", "Element tree walk enumeration failure")
            if args[0] == "click":
                self.tree["children"] = [
                    self.tree["children"][1],
                    {"role": "menuitem", "name": "Открыть", "ref_id": "@s2:e9"},
                ]
                return {"ok": True, "data": {}}
            return super().run(args, timeout=timeout, secrets=secrets)

    server, _ = make_server(tmp_path, DisappearingDesktop())
    server.tc_session("launch_client")

    result = server.tc_field("click", "@s1:e1")

    assert result["ok"] is True
    assert result["changed"] is True
    assert result["value_after"] is None


def test_new_owned_window_proves_click_when_original_tree_is_unavailable(tmp_path):
    from upp_mcp.uia import UiaError

    class NewWindowDesktop(FakeDesktop):
        def __init__(self):
            super().__init__()
            self.opened = False
            self.text_reads = 0

        def windows_for_pid(self, pid):
            if pid != PID:
                return []
            if self.opened:
                return [self.window, Window("w-new", PID, "Ordinary form")]
            return [self.window]

        def run(self, args, timeout=30, secrets=()):
            if args[0] == "get" and args[1] == "@s1:e1":
                self.text_reads += 1
                if self.text_reads > 1:
                    raise UiaError("ACTION_FAILED", "Element tree walk enumeration failure")
            if args[0] == "click":
                self.opened = True
                return {"ok": True, "data": {}}
            if args[0] == "snapshot" and self.opened:
                raise UiaError("ACTION_FAILED", "Element tree walk enumeration failure")
            return super().run(args, timeout=timeout, secrets=secrets)

    server, _ = make_server(tmp_path, NewWindowDesktop())
    server.tc_session("launch_client")

    result = server.tc_field("click", "@s1:e1")

    assert result["ok"] is True
    assert result["changed"] is True
    assert result["value_after"] is None


def test_click_error_reports_semantic_delivery_stage(tmp_path):
    from upp_mcp.uia import UiaError

    class FailingDesktop(FakeDesktop):
        def run(self, args, timeout=30, secrets=()):
            if args[0] == "click":
                raise UiaError("ACTION_FAILED", "Element tree walk enumeration failure")
            return super().run(args, timeout=timeout, secrets=secrets)

    server, _ = make_server(tmp_path, FailingDesktop())
    server.tc_session("launch_client")

    result = server.tc_field("click", "@s1:e1")

    assert result["ok"] is False
    assert result["code"] == "ACTION_FAILED"
    assert result["stage"] == "semantic_click"


def test_stale_ref_returns_error_without_repeated_click(tmp_path):
    desktop = FakeDesktop()
    server, _ = make_server(tmp_path, desktop)
    server.tc_session("launch_client")

    result = server.tc_field("click", "@missing:e99")

    assert result["ok"] is False
    assert result["code"] == "stale_ref"
    assert desktop.click_calls == []


def test_snapshot_forwards_menu_surface(tmp_path):
    class SurfaceDesktop(FakeDesktop):
        def __init__(self):
            super().__init__()
            self.snapshot_args = []

        def run(self, args, timeout=30, secrets=()):
            if args[0] == "snapshot":
                self.snapshot_args.append(args)
            return super().run(args, timeout=timeout, secrets=secrets)

    desktop = SurfaceDesktop()
    server, _ = make_server(tmp_path, desktop)
    server.tc_session("launch_client")

    result = server.tc_app("snapshot", window_id="w-own", surface="menu")

    assert result["ok"] is True
    assert desktop.snapshot_args[0][-2:] == ["--surface", "menu"]


def test_window_screenshot_is_saved_under_artifacts(tmp_path):
    from upp_mcp.uia import UiaError

    class AmbiguousDesktop(FakeDesktop):
        def run(self, args, timeout=30, secrets=()):
            if args[0] == "screenshot" and "--app" in args:
                raise UiaError(
                    "AMBIGUOUS_TARGET",
                    "Multiple application instances matched '1cv8.exe'",
                )
            return super().run(args, timeout=timeout, secrets=secrets)

    server, _ = make_server(tmp_path, AmbiguousDesktop())
    server.tc_session("launch_client")

    result = server.tc_window("screenshot", "w-own")

    assert result["ok"] is True
    assert Path(result["path"]).is_file()
    assert Path(result["path"]).parent == server.artifacts


def test_failed_login_can_be_preserved_for_native_connect(tmp_path):
    class FailingRunner:
        def __init__(self, owner, artifacts):
            pass

        def run(self):
            return StartupResult("auth_failed", "w-own", {"login_attempts": 1})

    server, owners = make_server(tmp_path, runner_factory=FailingRunner)

    launched = server.tc_session("launch_client", preserve_on_failure=True)

    assert launched["ok"] is False
    assert launched["code"] == "startup_unverified"
    assert launched["startup_code"] == "auth_failed"
    assert launched["pid"] == PID
    assert owners[0].stop_calls == []
    assert (server.artifacts / "session.json").is_file()
    assert server.tc_session("stop_client")["ok"] is True


def test_helper_launch_accepts_native_ready_windows_after_uia_failure(tmp_path):
    class FailingRunner:
        def __init__(self, owner, artifacts):
            pass

        def run(self):
            return StartupResult("auth_failed", "w-own", {"login_attempts": 1})

    class FlakyNative(FakeNative):
        def call(self, action, check=True, **kwargs):
            if action == "get_child_objects" and any(
                call[0] == "get_child_objects" for call in self.calls
            ):
                self.calls.append((action, kwargs))
                return {"ok": False, "code": "target_unavailable"}
            return super().call(action, check=check, **kwargs)

    native = FlakyNative()
    native.windows = [
        {
            "key": "helper-frame",
            "class": "SecondaryFrame",
            "title": "Testpilot: Helper",
        },
        {
            "key": "main-frame",
            "class": "MainFrame",
            "title": "TestInfobase / Управление производственным предприятием, редакция 1.3 /",
        },
    ]
    server, owners = make_server(
        tmp_path, native_factory=lambda: native, runner_factory=FailingRunner
    )

    launched = server.tc_session("launch_helper")

    assert launched["ok"] is True
    assert launched["mode"] == "helper"
    assert launched["startup_code"] == "auth_failed"
    assert launched["startup_recovery"] == "native_helper_ready"
    assert owners[0].stop_calls == []
    assert server.tc_execute_query("ВЫБРАТЬ 1")["rows"] == [{"Поле1": 1}]
    assert server.tc_session("stop_client")["ok"] is True

    other_server, other_owners = make_server(
        tmp_path / "negative", runner_factory=FailingRunner
    )
    rejected = other_server.tc_session("launch_helper")
    assert rejected["ok"] is False
    assert rejected["code"] == "auth_failed"
    assert other_owners[0].stop_calls == [(2, True)]


def test_connect_reattaches_persisted_owned_session(tmp_path, monkeypatch):
    desktop = FakeDesktop()
    desktop.window = Window(
        "w-own", PID, "TestInfobase / Управление производственным предприятием"
    )
    native1 = FakeNative()
    server1, owners1 = make_server(
        tmp_path, desktop=desktop, native_factory=lambda: native1
    )
    launched = server1.tc_session("launch_client")
    old_ref = server1.tc_app("list_windows")["native_windows"][0]["id"]
    native1.close()
    manifest = server1.artifacts / "session.json"
    assert manifest.is_file()
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data["window_id"] = "w-stale"
    manifest.write_text(json.dumps(data), encoding="utf-8")
    external = FakePsutilProcess(server1.config, owners1[0])
    monkeypatch.setattr("upp_mcp.session.psutil.Process", lambda pid: external)
    monkeypatch.setattr(
        "upp_mcp.windows.AgentDesktop.windows_for_pid", lambda self, pid: []
    )

    native2 = FakeNative()
    server2, owners2 = make_server(
        tmp_path, desktop=desktop, native_factory=lambda: native2
    )
    connected = server2.tc_session("connect")

    assert connected["ok"] is True
    assert connected["session_uuid"] == launched["session_uuid"]
    assert connected["pid"] == PID
    assert connected["mode"] == "ordinary"
    assert connected["window_id"] == "w-own"
    assert owners2 == []
    assert native2.calls[0][0] == "connect"
    new_ref = server2.tc_app("list_windows")["native_windows"][0]["id"]
    assert new_ref != old_ref

    stopped = server2.tc_session("stop_client")
    assert stopped["ok"] is True
    assert owners1[0].process.returncode == 0
    assert not manifest.exists()


def test_connect_rejects_process_start_mismatch(tmp_path, monkeypatch):
    server1, owners1 = make_server(tmp_path)
    server1.tc_session("launch_client")
    external = FakePsutilProcess(server1.config, owners1[0], start_delta=1)
    monkeypatch.setattr("upp_mcp.session.psutil.Process", lambda pid: external)
    native2 = FakeNative()
    server2, _ = make_server(tmp_path, native_factory=lambda: native2)

    connected = server2.tc_session("connect")

    assert connected["ok"] is False
    assert connected["code"] == "stale_session"
    assert native2.calls == []
    assert (server1.artifacts / "session.json").is_file()
    assert server1.tc_session("stop_client")["ok"] is True


def test_failed_launch_keeps_uncleaned_owned_session_for_recovery(tmp_path):
    class UncleanedOwner(FakeOwner):
        def stop(self, graceful_timeout=15, force=False):
            self.stop_calls.append((graceful_timeout, force))
            if len(self.stop_calls) == 1:
                return "not_closed"
            self.process.returncode = 0
            return "closed"

    class FailingRunner:
        def __init__(self, owner, artifacts):
            pass

        def run(self):
            return StartupResult("unknown_dialog", "w-own", {"reason": "test"})

    owner = UncleanedOwner(UppConfig.load(PROFILE))
    native = FakeNative()
    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        session_factory=lambda *args, **kwargs: owner,
        runner_factory=FailingRunner,
        native_factory=lambda: native,
    )

    launched = server.tc_session("launch_client")
    listed = server.tc_session("list_connections")

    assert launched["ok"] is False
    assert native.closed is True
    assert launched["code"] == "cleanup_failed"
    assert launched["startup_code"] == "unknown_dialog"
    assert launched["pid"] == PID
    assert listed["connections"][0]["pid"] == PID
    probe_path = Path(launched["evidence"]["native_probe"])
    probe = json.loads(probe_path.read_text(encoding="utf-8"))
    assert probe["windows"]["children"][0]["title"] == "Контрагенты"
    assert probe["objects"]["objects"][0]["class"] == "UnmanagedForm"

    stopped = server.tc_session("stop_client")
    assert stopped["ok"] is True
    assert owner.stop_calls == [(15, False), (15, False)]


def test_failed_launch_stop_error_is_structured_and_closes_native(tmp_path):
    class StopRaisesOwner(FakeOwner):
        def stop(self, graceful_timeout=15, force=False):
            self.stop_calls.append((graceful_timeout, force))
            if len(self.stop_calls) == 1:
                raise OSError("stop failed")
            return super().stop(graceful_timeout, force)

    class FailingRunner:
        def __init__(self, owner, artifacts):
            pass

        def run(self):
            return StartupResult("unknown_dialog", "w-own", {})

    owner = StopRaisesOwner(UppConfig.load(PROFILE))
    native = FakeNative()
    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        session_factory=lambda *args, **kwargs: owner,
        runner_factory=FailingRunner,
        native_factory=lambda: native,
    )

    launched = server.tc_session("launch_client")

    assert launched["code"] == "cleanup_failed"
    assert native.closed is True
    assert server.native is None
    assert server.owner is owner
    assert server.tc_session("stop_client")["ok"] is True


@pytest.mark.parametrize("preserve", [False, True])
def test_manifest_save_failure_rolls_back_launch(tmp_path, monkeypatch, preserve):
    class ResultRunner:
        def __init__(self, owner, artifacts):
            self.preserve = preserve

        def run(self):
            if preserve:
                return StartupResult("auth_failed", "w-own", {"login_attempts": 1})
            return StartupResult("ready", "w-own", {})

    native = FakeNative()
    server, owners = make_server(
        tmp_path, native_factory=lambda: native, runner_factory=ResultRunner
    )

    def fail_save():
        raise OSError("manifest write failed")

    monkeypatch.setattr(server, "_save_session", fail_save)
    with pytest.raises(OSError, match="manifest write failed"):
        server.tc_session("launch_client", preserve_on_failure=preserve)

    assert server.owner is None
    assert server.native is None
    assert native.closed is True
    assert owners[0].stop_calls == [(15, False)]
    assert not (server.artifacts / "session.json").exists()


def test_stop_native_close_error_still_clears_exited_session(tmp_path):
    class CloseRaisesNative(FakeNative):
        def close(self):
            raise OSError("native close failed")

    server, _ = make_server(tmp_path, native_factory=CloseRaisesNative)
    server.tc_session("launch_client")
    manifest = server.artifacts / "session.json"
    assert manifest.is_file()

    stopped = server.tc_session("stop_client")

    assert stopped["ok"] is False
    assert stopped["code"] == "cleanup_error"
    assert server.owner is None
    assert server.native is None
    assert not manifest.exists()


def test_stop_native_close_error_keeps_running_owner_but_invalidates_native(tmp_path):
    class CloseRaisesNative(FakeNative):
        def close(self):
            raise OSError("native close failed")

    server, owners = make_server(tmp_path, native_factory=CloseRaisesNative)
    server.tc_session("launch_client")
    owners[0].stop = lambda graceful_timeout=15, force=False: "not_closed"
    manifest = server.artifacts / "session.json"

    stopped = server.tc_session("stop_client")

    assert stopped["ok"] is False
    assert stopped["code"] == "not_closed"
    assert server.owner is owners[0]
    assert server.native is None
    assert manifest.is_file()


def test_managed_helper_executes_code_query_and_metadata(tmp_path):
    native = FakeNative()
    server, owners = make_server(tmp_path, native_factory=lambda: native)

    launched = server.tc_session("launch_helper")
    code = server.tc_execute_code(code="Результат = 1 + 1;")
    query = server.tc_execute_query(query="ВЫБРАТЬ 1")
    metadata = server.tc_get_metadata(name="Справочник.Контрагенты")
    stopped = server.tc_session("stop_client")

    assert launched["ok"] is True
    assert code["result"] == 2
    assert code["connection_id"] == "upp-4242"
    assert query["rows"] == [{"Поле1": 1}]
    assert metadata["object"]["name"] == "Справочник.Контрагенты"
    assert stopped["ok"] is True
    assert owners[0].include_helper is True
    assert owners[0].managed_application is True
    assert owners[0].stop_calls == [(2, True)]
    assert native.calls[0] == (
        "connect",
        {"port": 63875, "version": "8.3.24.1000"},
    )
    assert native.closed is True


class FakeSourceProvider:
    def __init__(self):
        self.calls = []

    def record(self, action, **arguments):
        self.calls.append((action, arguments))
        return {"ok": True, "action": action, "arguments": arguments}

    def status(self, deep=False):
        return self.record("status", deep=deep)

    def object(self, name, parts=None, category=None):
        return self.record("object", name=name, parts=parts, category=category)

    def callers(self, method, module=None, direction="in", depth=1, limit=100):
        return self.record(
            "callers", method=method, module=module, direction=direction, depth=depth, limit=limit
        )

    def impact(self, symbol, kind="auto", depth=1, limit=100):
        return self.record("impact", symbol=symbol, kind=kind, depth=depth, limit=limit)

    def events(
        self,
        module,
        owner=None,
        handler=None,
        kind=None,
        generation_id=None,
        offset=0,
        limit=100,
        max_chars=20000,
    ):
        return self.record(
            "events",
            module=module,
            owner=owner,
            handler=handler,
            kind=kind,
            generation_id=generation_id,
            offset=offset,
            limit=limit,
            max_chars=max_chars,
        )

    def read(self, module, method=None, offset=0, limit=100, max_chars=20000):
        return self.record(
            "read", module=module, method=method, offset=offset, limit=limit, max_chars=max_chars
        )


def test_tc_source_actions_work_without_live_owner(tmp_path):
    source = FakeSourceProvider()
    factory_calls = []

    def source_factory(config):
        factory_calls.append(config)
        return source

    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        source_factory=source_factory,
    )

    def forbidden_ui_call(*args, **kwargs):
        raise AssertionError("UI/helper lock must not be used")

    server._call = forbidden_ui_call
    assert server.owner is None
    assert server.source is None

    results = [
        server.tc_source("status", deep=True),
        server.tc_source("object", name="Контрагенты", parts=["forms"], category="Catalogs"),
        server.tc_source(
            "callers", method="Метод", module="Module.bsl", direction="out", depth=2, limit=50
        ),
        server.tc_source("impact", symbol="Метод", kind="method", depth=3, limit=25),
        server.tc_source(
            "read", module="Module.bsl", method="Метод", offset=4, limit=5, max_chars=500
        ),
        server.tc_source(
            "events",
            module="Module.bsl",
            owner="ИНН1",
            handler="ИНН1ПриИзменении",
            kind="control_event",
            generation_id="generation-1",
            offset=2,
            limit=10,
            max_chars=1000,
        ),
        server.tc_source("events", module="Module.bsl"),
    ]

    assert all(result["ok"] is True for result in results)
    assert source.calls == [
        ("status", {"deep": True}),
        ("object", {"name": "Контрагенты", "parts": ["forms"], "category": "Catalogs"}),
        (
            "callers",
            {"method": "Метод", "module": "Module.bsl", "direction": "out", "depth": 2, "limit": 50},
        ),
        ("impact", {"symbol": "Метод", "kind": "method", "depth": 3, "limit": 25}),
        (
            "read",
            {"module": "Module.bsl", "method": "Метод", "offset": 4, "limit": 5, "max_chars": 500},
        ),
        (
            "events",
            {
                "module": "Module.bsl",
                "owner": "ИНН1",
                "handler": "ИНН1ПриИзменении",
                "kind": "control_event",
                "generation_id": "generation-1",
                "offset": 2,
                "limit": 10,
                "max_chars": 1000,
            },
        ),
        (
            "events",
            {
                "module": "Module.bsl",
                "owner": None,
                "handler": None,
                "kind": None,
                "generation_id": None,
                "offset": 0,
                "limit": 100,
                "max_chars": 20000,
            },
        ),
    ]
    assert factory_calls == [server.config]
    assert server.source is source
    assert server.owner is None


def test_tc_source_invalid_action_does_not_initialize_provider(tmp_path):
    factory_calls = []
    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        source_factory=lambda config: factory_calls.append(config),
    )

    result = server.tc_source("sql")

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert "status/object/callers/impact/read/events" in result["error"]
    assert factory_calls == []
    assert server.source is None


def test_source_call_does_not_hold_ui_action_lock(tmp_path):
    server, _ = make_server(tmp_path)
    source_call = server._source_call
    source_entered = threading.Event()
    release_source = threading.Event()
    ui_finished = threading.Event()
    source_results = []
    ui_results = []

    def source_lock_is_held():
        acquired = server._source_lock.acquire(blocking=False)
        if acquired:
            server._source_lock.release()
        return not acquired

    def source_operation():
        source_entered.set()
        assert release_source.wait(2)
        return {"ok": True}

    def ui_operation():
        ui_finished.set()
        return {"ok": True}

    source_thread = threading.Thread(
        target=lambda: source_results.append(source_call("status", source_operation))
    )
    source_thread.start()
    try:
        assert source_entered.wait(1)
        assert source_lock_is_held()
        ui_thread = threading.Thread(target=lambda: ui_results.append(server._call("snapshot", ui_operation)))
        ui_thread.start()
        ui_thread.join(1)
        assert not ui_thread.is_alive()
        assert ui_finished.is_set()
        assert source_lock_is_held()
    finally:
        release_source.set()
        source_thread.join(2)
        ui_thread.join(2)

    assert source_results == [{"ok": True}]
    assert len(ui_results) == 1
    assert ui_results[0].items() >= {"ok": True, "command_class": "read"}.items()


def test_tc_source_rejects_non_string_action_without_provider(tmp_path):
    factory_calls = []
    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        source_factory=lambda config: factory_calls.append(config),
    )

    result = server.tc_source([])

    assert result["ok"] is False
    assert result["code"] == "invalid_source_request"
    assert factory_calls == []


def test_tc_source_search_is_exposed_without_live_owner(tmp_path):
    class SearchSource:
        def search(
            self,
            query,
            module=None,
            case_sensitive=False,
            generation_id=None,
            offset=0,
            limit=100,
            max_chars=20000,
        ):
            return {
                "ok": True,
                "query": query,
                "module": module,
                "case_sensitive": case_sensitive,
                "generation_id": generation_id,
                "offset": offset,
                "limit": limit,
                "max_chars": max_chars,
            }

    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        source_factory=lambda config: SearchSource(),
    )

    result = server.tc_source(
        "search",
        query="ЗаполнитьКППпоИНН",
        module="Catalogs/Контрагенты",
        case_sensitive=True,
        generation_id="generation-1",
        offset=2,
        limit=10,
        max_chars=1000,
    )

    assert result == {
        "ok": True,
        "query": "ЗаполнитьКППпоИНН",
        "module": "Catalogs/Контрагенты",
        "case_sensitive": True,
        "generation_id": "generation-1",
        "offset": 2,
        "limit": 10,
        "max_chars": 1000,
    }
    assert server.owner is None


def test_tc_source_search_objects_uses_existing_metadata_arguments(tmp_path):
    class ObjectSource:
        def search_objects(
            self,
            name,
            category=None,
            generation_id=None,
            offset=0,
            limit=100,
            max_chars=20000,
        ):
            return {
                "ok": True,
                "name": name,
                "category": category,
                "generation_id": generation_id,
                "offset": offset,
                "limit": limit,
                "max_chars": max_chars,
            }

    server = UppMcp(
        UppConfig.load(PROFILE),
        tmp_path / "artifacts",
        desktop=FakeDesktop(),
        source_factory=lambda config: ObjectSource(),
    )

    result = server.tc_source(
        "search_objects",
        name="Контрагент",
        category="Catalogs",
        generation_id="generation-1",
        offset=2,
        limit=10,
        max_chars=1000,
    )

    assert result == {
        "ok": True,
        "name": "Контрагент",
        "category": "Catalogs",
        "generation_id": "generation-1",
        "offset": 2,
        "limit": 10,
        "max_chars": 1000,
    }
    assert server.owner is None


def test_launch_waits_for_slow_native_test_client_port(tmp_path, monkeypatch):
    class SlowConnectNative(FakeNative):
        def __init__(self):
            super().__init__()
            self.connect_attempts = 0

        def call(self, action, check=True, **kwargs):
            if action == "connect":
                self.connect_attempts += 1
                if self.connect_attempts == 1:
                    self.calls.append((action, kwargs))
                    return {"ok": False, "code": "connection_failed"}
            return super().call(action, check=check, **kwargs)

    native = SlowConnectNative()
    monkeypatch.setattr("upp_mcp.server.time.sleep", lambda _seconds: None)
    server, _ = make_server(tmp_path, native_factory=lambda: native)

    launched = server.tc_session("launch_helper")

    assert launched["ok"] is True
    assert native.connect_attempts == 2


def test_uia_close_without_id_uses_selected_window_for_readback(tmp_path, monkeypatch):
    desktop = FakeDesktop()
    desktop.window = Window("w:123", PID, "TestInfobase")
    server, _ = make_server(tmp_path, desktop=desktop)
    server.tc_session("launch_client")
    server.main_window_id = None
    monkeypatch.setattr("upp_mcp.server.ctypes.windll.user32.PostMessageW", lambda *args: 1)
    monkeypatch.setattr("upp_mcp.server.time.monotonic", iter([0.0, 0.0, 6.0]).__next__)
    monkeypatch.setattr("upp_mcp.server.time.sleep", lambda seconds: None)

    result = server.tc_window("close_window")

    assert result["ok"] is False
    assert result["code"] == "close_unverified"


def test_ui_action_rejects_reused_pid_before_window_enumeration(tmp_path, monkeypatch):
    desktop = FakeDesktop()
    server, owners = make_server(tmp_path, desktop=desktop)
    server.tc_session("launch_client")

    def reject_owner():
        raise ValueError("Session process start differs")

    monkeypatch.setattr(owners[0], "validate_running", reject_owner)

    def unexpected_enumeration(pid):
        raise AssertionError("window enumeration must not run")

    monkeypatch.setattr(desktop, "windows_for_pid", unexpected_enumeration)

    result = server.tc_app("list_windows")

    assert result["ok"] is False
    assert result["code"] == "stale_session"
    assert server.owner is None
    assert server._ref_windows == {}
    assert server._ref_nodes == {}
