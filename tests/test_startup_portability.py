from upp_mcp.startup import _contains_exact_path


def test_external_dialog_without_helper_is_not_accepted():
    assert _contains_exact_path("Open external processing?", None) is False
