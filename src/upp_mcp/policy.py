from __future__ import annotations

from .uia import UiaError

_READ = frozenset({
    "list_connections",
    "list_windows",
    "snapshot",
    "find_objects",
    "get_active_window",
    "get_current_error",
    "get_text",
    "get_cell_text",
    "is_visible",
    "is_enabled",
    "screenshot",
    "get_user_message_texts",
    "execute_query",
    "get_metadata",
    "get_selected_rows",
    "get_current_item",
    "current_modified",
    "get_current_element",
    "wait_for_closing",
    "get_child_objects",
})
_NAVIGATION = frozenset({
    "launch_client",
    "launch_helper",
    "connect",
    "stop_client",
    "activate",
    "close_window",
    "execute_command",
    "answer_dialog",
    "read_rows",
    "select_all_rows",
    "expand",
    "collapse",
    "goto_first_row",
    "goto_last_row",
    "goto_next_row",
    "goto_previous_row",
    "goto_row",
    "choose_row",
    "change_row",
})
_WRITE = frozenset({"click", "input_text", "execute_code"})
_RECOVERABLE_READ_ERRORS = frozenset({
    "ACTION_FAILED",
    "target_unavailable",
    "incomplete_snapshot",
    "stale_ref",
    "operation_failed",
    "timeout",
    "native_connect_failed",
})


def command_class(action: str) -> str:
    if action in _READ:
        return "read"
    if action in _NAVIGATION:
        return "navigation"
    if action in _WRITE:
        return "write"
    raise UiaError("invalid_action", f"Unsupported action: {action}")


def retryable(code: str | None, action_class: str) -> bool:
    return action_class == "read" and code in _RECOVERABLE_READ_ERRORS
