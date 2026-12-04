import json
from uuid import UUID

from test_upp_mcp import FakeNative, make_server, read_log


def test_facade_envelope_preserves_helper_request_id(tmp_path):
    native = FakeNative()
    server, _ = make_server(tmp_path, native_factory=lambda: native)
    server.tc_session("launch_helper")

    result = server.tc_execute_code(code="Результат = 1 + 1;")

    assert result["request_id"] == "request-code"
    assert str(UUID(result["facade_request_id"])) == result["facade_request_id"]
    assert result["command_class"] == "write"
    logged = json.loads(read_log(server).splitlines()[-1])
    assert logged["facade_request_id"] == result["facade_request_id"]
    assert logged["command_class"] == "write"


def test_read_envelope_and_find_deadline_completeness(tmp_path):
    server, _ = make_server(tmp_path)
    server.tc_session("launch_client")

    listed = server.tc_app("list_windows")
    missing = server.tc_find("find_objects", title="MCP_ЗАВЕДОМО_НЕТ", timeout=1)

    assert listed["command_class"] == "read"
    assert listed["complete"] is True
    assert listed["truncated"] is False
    assert listed["facade_request_id"]
    assert missing["objects"] == []
    assert missing["complete"] is False


def test_error_retryability_depends_on_action_class(tmp_path):
    server, _ = make_server(tmp_path)
    server.tc_session("launch_client")

    failed_read = server.tc_app("snapshot", window_id="n:forged")
    failed_write = server.tc_field("click", "@missing:e99")

    assert failed_read["code"] == "stale_ref"
    assert failed_read["retryable"] is True
    assert failed_write["code"] == "stale_ref"
    assert failed_write["retryable"] is False
