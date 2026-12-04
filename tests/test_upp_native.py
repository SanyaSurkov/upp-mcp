import copy

import pytest

from upp_mcp.native import NativeOrdinary
from upp_mcp.uia import UiaError


class FakeNative:
    def __init__(self):
        self.calls = []

    def call(self, action, check=True, **kwargs):
        self.calls.append((action, kwargs))
        if action == "get_child_objects":
            return {
                "ok": True,
                "children": [
                    {
                        "key": "frame-1",
                        "handle": 101,
                        "class": "SecondaryFrame",
                        "name": "",
                        "title": "Контрагенты",
                        "type": None,
                    }
                ],
            }
        if action == "find_objects":
            if kwargs.get("title") is not None:
                return {"ok": True, "objects": []}
            return {
                "ok": True,
                "objects": copy.deepcopy(
                    [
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
                ),
            }
        raise AssertionError((action, kwargs))


def test_native_adapter_projects_compact_objects_and_reuses_refs():
    adapter = NativeOrdinary(FakeNative(), generation="test-session")

    first = adapter.list_windows()
    second = adapter.list_windows()
    objects = adapter.snapshot("n:test-session:1")
    negative = adapter.find_objects("n:test-session:1", title="MCP_ЗАВЕДОМО_НЕТ")

    assert first == second
    assert first["windows"] == [
        {
            "id": "n:test-session:1",
            "window_id": "n:test-session:1",
            "title": "Контрагенты",
            "class": "SecondaryFrame",
            "provider": "native",
        }
    ]
    assert objects["objects"] == [
        {
            "ref": "n:test-session:2",
            "class": "UnmanagedForm",
            "name": "ФормаСписка",
            "title": "Контрагенты",
            "type": "form",
        },
        {"ref": "n:test-session:3", "class": "Table", "name": "СправочникСписок"},
    ]
    assert negative["objects"] == []


def test_native_adapter_rejects_unknown_ref_without_native_call():
    native = FakeNative()
    adapter = NativeOrdinary(native, generation="test-session")

    with pytest.raises(UiaError) as caught:
        adapter.snapshot("n:forged")

    assert caught.value.code == "stale_ref"
    assert native.calls == []
