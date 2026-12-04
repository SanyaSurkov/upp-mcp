import pytest

from upp_mcp.native import NativeOrdinary
from upp_mcp.uia import UiaError


def _policy():
    from upp_mcp import policy

    return policy


def test_command_class_covers_read_navigation_and_write():
    policy = _policy()

    assert policy.command_class("snapshot") == "read"
    assert policy.command_class("read_rows") == "navigation"
    assert policy.command_class("get_current_error") == "read"
    assert policy.command_class("activate") == "navigation"
    assert policy.command_class("goto_row") == "navigation"
    assert policy.command_class("choose_row") == "navigation"
    assert policy.command_class("change_row") == "navigation"
    assert policy.command_class("answer_dialog") == "navigation"
    assert policy.command_class("click") == "write"
    assert policy.command_class("input_text") == "write"
    assert policy.command_class("execute_code") == "write"

    with pytest.raises(UiaError) as caught:
        policy.command_class("drop_table")
    assert caught.value.code == "invalid_action"


def test_retryable_requires_read_and_known_recoverable_error():
    policy = _policy()

    assert policy.retryable("ACTION_FAILED", "read") is True
    assert policy.retryable("stale_ref", "read") is True
    assert policy.retryable("forbidden_pid", "read") is False
    assert policy.retryable("ACTION_FAILED", "navigation") is False
    assert policy.retryable("ACTION_FAILED", "write") is False
    assert policy.retryable("forbidden_code", "write") is False
    assert policy.retryable("operation_failed", policy.command_class("read_rows")) is False


def test_native_adapter_rejects_unregistered_action_before_client_call():
    calls = []

    class FakeNative:
        def call(self, action, check=True, **kwargs):
            calls.append(action)
            return {"ok": True}

    adapter = NativeOrdinary(FakeNative(), generation="test-session")

    with pytest.raises(UiaError) as caught:
        adapter._native_call("drop_table")

    assert caught.value.code == "invalid_action"
    assert calls == []
