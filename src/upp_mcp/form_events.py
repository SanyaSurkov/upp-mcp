from __future__ import annotations

import re
from typing import Any


ACTION_GUID = "e1692cc2-605b-4535-84dd-28440238746c"
MAPPING_VERSION = "3"
SUPPORTED_FORM_VERSIONS = {19, 20, 23, 25, 26, 27}
MAPPING_REVISION = "47611847a2c4e0487466f93e054960ee517ec1b3"
_REFERENCE_ROOT = (
    "https://raw.githubusercontent.com/mussolene/onec-ordinary-forms/"
    + MAPPING_REVISION
    + "/sidecars/onec-form-native/"
)
MAPPING_PROVENANCE = {
    "revision": MAPPING_REVISION,
    "source_urls": {
        "metamodel.cpp": _REFERENCE_ROOT + "src/model/metamodel.cpp",
        "metamodel.hpp": _REFERENCE_ROOT + "include/oof/model/metamodel.hpp",
        "form_stream.cpp": _REFERENCE_ROOT + "src/storage/form_stream.cpp",
    },
}
FORM_EXTENSION_GUIDS = {
    "00000000-0000-0000-0000-000000000000": "none",
    "59d6c227-97d3-46f6-84a0-584c5a2807e1": "data_processor",
    "c5251418-7f99-4a2f-ba62-7f3c9e7bf914": "catalog_item",
    "53fb5449-841a-459c-9a83-576f05941e1f": "catalog_list",
    "343b4e00-29f0-11d6-a3c7-0050bae0a776": "report",
}
CONTROL_TYPE_GUIDS = {
    "381ed624-9217-4e63-85db-c4c3cb87daae": "Field",
    "35af3d93-d7c7-4a2e-a8eb-bac87a1a3f26": "CheckBox",
    "782e569a-79a7-4a4f-a936-b48d013936ec": "RadioBtn",
    "64483e7f-3833-48e2-8c75-2c31aac49f6e": "SelectField",
    "e69bf21d-97b2-4f37-86db-675aea9ec2cb": "CommandPanel",
    "6ff79819-710e-4145-97cd-1618da79e3e2": "Button",
    "151ef23e-6bb2-4681-83d0-35bc2217230c": "Image",
    "90db814a-c75f-4b54-bc96-df62e554d67d": "Group",
    "ea83fe3a-ac3c-4cce-8045-3dddf35b28b1": "Table",
    "236a17b3-7f44-46d9-a907-75f9cdc61ab5": "TableField",
    "09ccdc77-ea1a-4a6d-ab1c-3435eada2433": "Panel",
    "0fc7e20d-f241-460c-bdf4-5ad88e5474a5": "Label",
    "19f8b798-314e-4b4e-8121-905b2a7a03f5": "ListField",
    "36e52348-5d60-4770-8e89-a16ed50a2006": "Separator",
    "d92a805c-98ae-4750-9158-d9ce7cec2f20": "FieldHtml",
    "b1db1f86-abbb-4cf0-8852-fe6ae21650c2": "Indicator",
    "e3c063d8-ef92-41be-9c89-b70290b5368b": "CalendarBox",
    "6c06cd5d-8481-4b6f-a90a-7a97a8bb8bef": "TrackBar",
    "14c4a229-bfc3-42fe-9ce1-2da049fd0109": "TextDocumentField",
    "42248403-7748-49da-b782-e4438fd7bff3": "GraphicalSchemaField",
    "ad37194e-555e-4305-b718-5dca84baf145": "GeographicalSchemaField",
    "a8b97779-1a4b-4059-b09c-807f86d2a461": "Chart",
    "e5fdc112-5c84-4a16-9728-72b85692b6e2": "GanttChart",
    "a26da99e-184a-4823-b0d6-62816d38dc4e": "PivotChart",
    "984981b1-622d-4ebc-94f7-885f0cdfb59a": "Dendrogram",
}
FORM_EVENT_NAMES = {
    70000: ("BeforeOpen", "ПередОткрытием"),
    70001: ("OnOpen", "ПриОткрытии"),
    70002: ("BeforeClose", "ПередЗакрытием"),
    70003: ("OnClose", "ПриЗакрытии"),
    70004: ("ChoiceProcessing", "ОбработкаВыбора"),
    70005: ("ObjectActivationProcessing", "ОбработкаАктивацииОбъекта"),
    70006: ("NewObjectWriteProcessing", "ОбработкаЗаписиНовогоОбъекта"),
    70007: ("NotificationProcessing", "ОбработкаОповещения"),
    70008: ("OnReopen", "ПриПовторномОткрытии"),
    70009: ("RefreshDisplay", "ОбновлениеОтображения"),
    70010: ("ExternalEvent", "ВнешнееСобытие"),
    70011: ("AddInDetachmentOnError", "ОтключениеВнешнейКомпонентыПриОшибке"),
    70012: ("FillCheckProcessing", "ОбработкаПроверкиЗаполнения"),
}
EXTENSION_EVENT_NAMES = {
    80000: [
        ("catalog_item", "BeforeWrite", "ПередЗаписью"),
        ("data_processor", "BeforeSaveValues", "ПередСохранениемЗначений"),
        ("report", "BeforeSaveValues", "ПередСохранениемЗначений"),
    ],
    80001: [
        ("catalog_item", "OnWrite", "ПриЗаписи"),
        ("data_processor", "AfterRestoreValues", "ПослеВосстановленияЗначений"),
        ("report", "AfterRestoreValues", "ПослеВосстановленияЗначений"),
    ],
    80002: [("catalog_item", "AfterWrite", "ПослеЗаписи")],
    80003: [("catalog_item", "OnDataChange", "ПриИзмененииДанных")],
}
_CHOICE_INPUT_EVENTS = {
    1: ("StartListChoice", "НачалоВыбораИзСписка"),
    2: ("StartChoice", "НачалоВыбора"),
    3: ("Clearing", "Очистка"),
    4: ("Tuning", "Регулирование"),
    5: ("Opening", "Открытие"),
    7: ("ChoiceProcessing", "ОбработкаВыбора"),
    2147483647: ("OnChange", "ПриИзменении"),
    10: ("TextEditEnd", "ОкончаниеВводаТекста"),
    11: ("AutoCompleteText", "АвтоПодборТекста"),
}
_TABLE_EVENTS = {
    34: ("Selection", "Выбор"),
    48: ("ValueChoice", "ВыборЗначения"),
    900: ("DragStart", "НачалоПеретаскивания"),
    46: ("OnCurrentParentChange", "ПриСменеТекущегоРодителя"),
    52: ("ChoiceProcessing", "ОбработкаВыбора"),
    50: ("NewObjectWriteProcessing", "ОбработкаЗаписиНовогоОбъекта"),
    902: ("DragEnd", "ОкончаниеПеретаскивания"),
    40: ("BeforeAddRow", "ПередНачаломДобавления"),
    41: ("BeforeRowChange", "ПередНачаломИзменения"),
    44: ("BeforeEditEnd", "ПередОкончаниемРедактирования"),
    42: ("BeforeDeleteRow", "ПередУдалением"),
    903: ("Drag", "Перетаскивание"),
    51: ("AfterDeleteLine", "ПослеУдаления"),
    36: ("OnActivateColumn", "ПриАктивизацииКолонки"),
    35: ("OnActivateRow", "ПриАктивизацииСтроки"),
    37: ("OnActivateCell", "ПриАктивизацииЯчейки"),
    47: ("OnRowOutput", "ПриВыводеСтроки"),
    45: ("OnCheckChange", "ПриИзмененииФлажка"),
    43: ("OnStartEdit", "ПриНачалеРедактирования"),
    49: ("OnEditEnd", "ПриОкончанииРедактирования"),
    53: ("OnDataGet", "ПриПолученииДанных"),
    901: ("DragCheck", "ПроверкаПеретаскивания"),
}
_DRAG_EVENTS = {
    3: ("DragStart", "НачалоПеретаскивания"),
    4: ("DragCheck", "ПроверкаПеретаскивания"),
    5: ("DragEnd", "ОкончаниеПеретаскивания"),
    6: ("Drag", "Перетаскивание"),
}
_CHART_EVENTS = {
    0: ("Selection", "Выбор"),
    1: ("DetailProcessing", "ОбработкаРасшифровки"),
}
CONTROL_EVENT_NAMES = {
    "Field": _CHOICE_INPUT_EVENTS,
    "SelectField": _CHOICE_INPUT_EVENTS,
    "CheckBox": {2147483647: ("OnChange", "ПриИзменении")},
    "RadioBtn": {2147483647: ("OnChange", "ПриИзменении")},
    "TrackBar": {2147483647: ("OnChange", "ПриИзменении")},
    "Button": {0: ("Click", "Нажатие")},
    "Label": {0: ("Click", "Нажатие")},
    "Table": _TABLE_EVENTS,
    "TableField": {
        0: ("Selection", "Выбор"),
        1: ("DetailProcessing", "ОбработкаРасшифровки"),
        2: ("OnActivateArea", "ПриАктивизацииОбласти"),
        7: ("OnChangeAreaContent", "ПриИзмененииСодержимогоОбласти"),
        **_DRAG_EVENTS,
    },
    "Panel": {0: ("OnCurrentPageChange", "ПриСменеСтраницы")},
    "Image": {0: ("Click", "Нажатие"), **_DRAG_EVENTS},
    "CalendarBox": {
        0: ("OnActivateDate", "ПриАктивизацииДаты"),
        1: ("Selection", "Выбор"),
        2: ("OnPeriodOutput", "ПриВыводеПериода"),
        2147483647: ("OnChange", "ПриИзменении"),
        **_DRAG_EVENTS,
    },
    "GanttChart": {2: ("OnIntervalEditEnd", "ПриОкончанииРедактированияИнтервала"), **_CHART_EVENTS},
    "Chart": _CHART_EVENTS,
    "Dendrogram": _CHART_EVENTS,
    "GraphicalSchemaField": {0: ("Selection", "Выбор"), 1: ("OnActivate", "ПриАктивизации")},
    "ListField": {
        17: ("OnCheckChange", "ПриИзмененииФлажка"),
        34: ("Selection", "Выбор"),
        37: ("OnActivateRow", "ПриАктивизацииСтроки"),
    },
    "FieldHtml": {
        0: ("DocumentComplete", "ДокументСформирован"),
        2: ("onclick", "onclick"),
        10: ("onmouseout", "onmouseout"),
        11: ("onmouseover", "onmouseover"),
    },
}
TABLE_DATA_GUIDS = {
    "99f52caa-7b96-4bd4-a649-aedbd230a555": "catalog_list",
    "9ab3fa70-d2e0-4e44-baac-730682272ed2": "value_tree",
    "8d9c2111-ed81-11d5-b9b6-0050bae0a95d": "document_list",
    "6438f3ff-436d-4690-a134-d62bf247035b": "task_list",
}
TABLE_SPECIAL_EVENT_NAMES = {
    "99f52caa-7b96-4bd4-a649-aedbd230a555": {
        10000: ("BeforeParentChange", "ПередИзменениемРодителя"),
        10001: ("BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления"),
    },
    "9ab3fa70-d2e0-4e44-baac-730682272ed2": {
        10000: ("BeforeExpand", "ПередРазворачиванием"),
        10001: ("BeforeCollapse", "ПередСворачиванием"),
    },
    "8d9c2111-ed81-11d5-b9b6-0050bae0a95d": {
        10000: ("BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления"),
    },
    "6438f3ff-436d-4690-a134-d62bf247035b": {
        10000: ("BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления"),
    },
}
_GUID = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")


class EventStructureError(ValueError):
    def __init__(self, code: str, raw_path: list[int], message: str) -> None:
        self.code = code
        self.raw_path = raw_path
        super().__init__(f"{code} at {'/'.join(map(str, raw_path))}: {message}")


def _fail(code: str, raw_path: list[int], message: str) -> None:
    raise EventStructureError(code, raw_path, message)


def _uint32(value: Any, raw_path: list[int]) -> int:
    if not isinstance(value, str) or not value.isdigit():
        _fail("invalid_event_id", raw_path, "expected unsigned decimal uint32")
    number = int(value)
    if number > 4294967295:
        _fail("invalid_event_id", raw_path, "event id exceeds uint32")
    return number


def _quoted(value: Any, raw_path: list[int]) -> str:
    if not isinstance(value, str) or len(value) < 2 or not value.startswith('"') or not value.endswith('"'):
        _fail("malformed_action", raw_path, "expected quoted string")
    return value[1:-1].replace('""', '"')


def _mapping_evidence() -> dict:
    return {"evidence": "reference_only", **MAPPING_PROVENANCE}


def _candidate(
    mapping_id: str,
    names: tuple[str, str],
    form_extension: str | None = None,
) -> dict:
    return {
        "mapping_id": mapping_id,
        "event_name": names[0],
        "event_name_ru": names[1],
        "form_extension": form_extension,
        "mapping_evidence": _mapping_evidence(),
    }


def _form_candidates(event_id: int, scope: str, extension: str, form_version: int) -> list[dict]:
    if scope == "common":
        names = FORM_EVENT_NAMES.get(event_id)
        if names is None:
            return []
        return [_candidate(f"form:common:{event_id}", names)]
    candidates = []
    for candidate_extension, english, russian in EXTENSION_EVENT_NAMES.get(event_id, []):
        if extension not in {"unknown", candidate_extension}:
            continue
        candidates.append(_candidate(
            f"form:{candidate_extension}:{event_id}",
            (english, russian),
            candidate_extension,
        ))
    return candidates


def _control_candidates(
    owner_type: str,
    event_id: int,
    form_version: int,
    data_guid: str | None = None,
) -> list[dict]:
    if owner_type == "Table" and data_guid in TABLE_DATA_GUIDS:
        names = TABLE_SPECIAL_EVENT_NAMES.get(data_guid, {}).get(event_id)
        if names is not None:
            mapping_id = f"control:Table:{data_guid}:{event_id}"
            return [_candidate(mapping_id, names)]
    names = CONTROL_EVENT_NAMES.get(owner_type, {}).get(event_id)
    if names is None:
        return []
    mapping_id = f"control:{owner_type}:{event_id}"
    return [_candidate(mapping_id, names)]


def _handler_module(module_id: str) -> str | None:
    suffix = "Ext/Form.bin#module"
    if not module_id.startswith("ordinary://") or not module_id.endswith(suffix):
        return None
    return module_id[: -len(suffix)] + "Ext/Form/Module.bsl"


def _binding_base(module_id: str, raw_path: list[int], owner: dict) -> dict:
    return {
        "binding_id": module_id + "#" + "/".join(map(str, raw_path)),
        "binding_kind": "unresolved",
        **owner,
        "event_id": None,
        "action_guid": None,
        "raw_path": raw_path,
        "event_name": None,
        "event_name_ru": None,
        "name_resolution": "unknown",
        "candidate_names": [],
        "handler": None,
        "handler_raw": None,
        "handler_path": None,
        "handler_extraction": "malformed",
        "handler_resolution": "not_checked",
        "handler_module": _handler_module(module_id),
        "mapping_id": None,
        "mapping_evidence": None,
    }


def _extract_handler(action: Any, raw_path: list[int]) -> tuple[str | None, str | None, str]:
    if not isinstance(action, list) or len(action) != 3:
        _fail("malformed_action", raw_path, "expected [3, quoted_handler, metadata_list]")
    if action[0] != "3":
        return None, None, "unsupported"
    if not isinstance(action[2], list):
        _fail("malformed_action", raw_path + [2], "expected metadata list")
    handler_raw = action[1]
    return _quoted(handler_raw, raw_path + [1]), handler_raw, "extracted"


def _apply_mapping(binding: dict, candidates: list[dict]) -> None:
    binding["candidate_names"] = candidates
    if len(candidates) == 1:
        candidate = candidates[0]
        binding.update(
            event_name=candidate["event_name"],
            event_name_ru=candidate["event_name_ru"],
            name_resolution=candidate["mapping_evidence"]["evidence"],
            mapping_id=candidate["mapping_id"],
            mapping_evidence=candidate["mapping_evidence"],
        )
        if binding["owner_kind"] != "unknown" and binding["handler_extraction"] != "unsupported":
            binding["binding_kind"] = "form_event" if binding["owner_kind"] == "form" else "control_event"
    elif len(candidates) > 1:
        binding["name_resolution"] = "ambiguous"


def _read_event_table(
    table: Any,
    raw_path: list[int],
    owner: dict,
    scope: str,
    extension: str,
    form_version: int,
    module_id: str,
    skip_foreign: bool = False,
) -> list[dict]:
    if not isinstance(table, list) or not table:
        _fail("malformed_event_table", raw_path, "expected nonempty count table")
    count = _uint32(table[0], raw_path + [0])
    if count != len(table) - 1:
        _fail("count_mismatch", raw_path, f"declared {count}, got {len(table) - 1}")
    bindings = []
    for index, record in enumerate(table[1:], start=1):
        record_path = raw_path + [index]
        if not isinstance(record, list) or len(record) != 3:
            _fail("malformed_event_record", record_path, "expected [event_id, action_guid, action]")
        event_id = _uint32(record[0], record_path + [0])
        if not isinstance(record[1], str) or not _GUID.fullmatch(record[1]):
            _fail("bad_action_guid", record_path + [1], f"expected {ACTION_GUID}")
        if skip_foreign and record[1] != ACTION_GUID:
            continue
        if record[1] != ACTION_GUID:
            _fail("bad_action_guid", record_path + [1], f"expected {ACTION_GUID}")
        binding = _binding_base(module_id, record_path, owner)
        handler, handler_raw, extraction = _extract_handler(record[2], record_path + [2])
        binding.update(
            event_id=event_id,
            action_guid=record[1],
            handler=handler,
            handler_raw=handler_raw,
            handler_path=record_path + [2, 1],
            handler_extraction=extraction,
        )
        if owner["owner_kind"] == "form":
            candidates = _form_candidates(event_id, scope, extension, form_version)
        elif owner["owner_kind"] == "control":
            candidates = _control_candidates(
                owner["owner_type"],
                event_id,
                form_version,
                owner.get("owner_data_guid"),
            )
        else:
            candidates = []
        _apply_mapping(binding, candidates)
        bindings.append(binding)
    return bindings


def _read_owner(node: Any, raw_path: list[int]) -> dict | None:
    if not isinstance(node, list) or len(node) < 3 or not isinstance(node[0], str) or not _GUID.fullmatch(node[0]):
        return None
    if not isinstance(node[1], str) or not node[1].isdigit():
        return None
    name_record = node[-2]
    if not isinstance(name_record, list) or len(name_record) < 2 or name_record[0] != "14":
        return None
    owner_type = CONTROL_TYPE_GUIDS.get(node[0])
    owner = {
        "owner_kind": "control" if owner_type else "unknown",
        "owner_type": owner_type or node[0],
        "owner_id": int(node[1]),
        "owner_name": _quoted(name_record[1], raw_path + [len(node) - 2, 1]),
        "owner_path": raw_path,
    }
    if owner_type == "Table":
        data_guid = None
        data_record = node[2][3] if isinstance(node[2], list) and len(node[2]) > 3 else None
        if (
            isinstance(data_record, list)
            and data_record
            and isinstance(data_record[0], str)
            and _GUID.fullmatch(data_record[0])
        ):
            data_guid = data_record[0]
        owner.update(
            owner_data_guid=data_guid,
            owner_data_kind=TABLE_DATA_GUIDS.get(data_guid),
        )
    return owner


def _event_record_shape(record: Any) -> bool:
    return (
        isinstance(record, list)
        and len(record) == 3
        and isinstance(record[0], str)
        and record[0].isdigit()
        and isinstance(record[1], str)
        and _GUID.fullmatch(record[1])
        and isinstance(record[2], list)
    )


def _looks_like_event_table(node: Any, require_action_guid: bool = False) -> bool:
    if not isinstance(node, list) or len(node) < 2 or not isinstance(node[0], str) or not node[0].isdigit():
        return False
    records = node[1:]
    if require_action_guid:
        return any(_event_record_shape(record) and record[1] == ACTION_GUID for record in records)
    return any(
        isinstance(record, list) and len(record) == 3 and record[1] == ACTION_GUID
        for record in records
    ) or all(_event_record_shape(record) for record in records)


def _command_binding(node: list, raw_path: list[int], module_id: str) -> dict:
    owner = {
        "owner_kind": "command",
        "owner_type": "Command",
        "owner_id": node[1],
        "owner_name": None,
        "owner_path": raw_path,
    }
    binding = _binding_base(module_id, raw_path, owner)
    handler, handler_raw, extraction = _extract_handler(node[4], raw_path + [4])
    binding.update(
        binding_kind="command_action" if extraction == "extracted" else "unresolved",
        action_guid=node[3],
        name_resolution="not_applicable",
        handler=handler,
        handler_raw=handler_raw,
        handler_path=raw_path + [4, 1],
        handler_extraction=extraction,
    )
    return binding


def _walk_controls(
    node: Any,
    path: list[int],
    owner: dict | None,
    form_version: int,
    module_id: str,
) -> list[dict]:
    if path in ([0, 3], [0, 4]):
        return []
    if not isinstance(node, list):
        return []
    if len(node) >= 5 and node[0] == "7" and node[2] == "1" and isinstance(node[4], list):
        if node[3] == ACTION_GUID:
            return [_command_binding(node, path, module_id)]
        return []
    current_owner = _read_owner(node, path) or owner
    if current_owner is not None and _looks_like_event_table(node, require_action_guid=True):
        return _read_event_table(
            node,
            path,
            current_owner,
            "control",
            "",
            form_version,
            module_id,
            skip_foreign=True,
        )
    bindings = []
    for index, child in enumerate(node):
        bindings.extend(_walk_controls(child, path + [index], current_owner, form_version, module_id))
    return bindings


def _validate_unique_raw_paths(bindings: list[dict]) -> None:
    seen = set()
    for binding in bindings:
        raw_path = binding["raw_path"]
        key = tuple(raw_path)
        if key in seen:
            _fail("duplicate_raw_path", raw_path, "same structural path occurs twice")
        seen.add(key)


def _form_root(form_data: Any) -> list:
    if not isinstance(form_data, list) or len(form_data) != 1 or not isinstance(form_data[0], list):
        _fail("malformed_form", [], "expected one list-stream form root")
    root = form_data[0]
    if not root or not isinstance(root[0], str) or not root[0].isdigit() or int(root[0]) not in SUPPORTED_FORM_VERSIONS:
        _fail("unsupported_form_version", [0, 0], "unsupported ordinary list-stream version")
    if len(root) < 5:
        _fail("malformed_form", [0], "missing extension or common event table")
    return root


def _extension_event_tables(node: Any, raw_path: list[int]) -> list[tuple[list, list[int]]]:
    if not isinstance(node, list):
        return []
    if _looks_like_event_table(node):
        return [(node, raw_path)]
    tables = []
    for index, child in enumerate(node):
        tables.extend(_extension_event_tables(child, raw_path + [index]))
    return tables


def extract_event_bindings(form_data: list, module_id: str) -> dict:
    root = _form_root(form_data)
    form_version = int(root[0])
    extension_record = root[3]
    if not isinstance(extension_record, list) or not extension_record or not isinstance(extension_record[0], str):
        _fail("malformed_extension", [0, 3], "missing form extension GUID")
    extension_guid = extension_record[0]
    extension = FORM_EXTENSION_GUIDS.get(extension_guid, "unknown")
    form_owner = {
        "owner_kind": "form",
        "owner_type": "Form",
        "owner_id": None,
        "owner_name": None,
        "owner_path": [0],
    }
    bindings = _read_event_table(
        root[4], [0, 4], form_owner, "common", extension, form_version, module_id
    )
    if len(extension_record) == 2:
        extension_tables = []
    elif len(extension_record) >= 3 and isinstance(extension_record[2], list):
        extension_tables = _extension_event_tables(extension_record[2], [0, 3, 2])
    else:
        _fail("malformed_extension", [0, 3, 2], "unsupported extension storage record")
    for table, raw_path in extension_tables:
        bindings.extend(_read_event_table(
            table, raw_path, form_owner, "extension", extension, form_version, module_id
        ))
    bindings.extend(_walk_controls(root, [0], None, form_version, module_id))
    _validate_unique_raw_paths(bindings)
    event_records = sum(binding["event_id"] is not None for binding in bindings)
    command_actions = sum(binding["binding_kind"] == "command_action" for binding in bindings)
    resolved = sum(binding["name_resolution"] == "verified_upp_8_3_24" for binding in bindings)
    reference_only = sum(binding["name_resolution"] == "reference_only" for binding in bindings)
    unresolved = sum(binding["binding_kind"] == "unresolved" for binding in bindings)
    unsupported_owners = sum(binding["owner_kind"] == "unknown" for binding in bindings)
    summary = {
        "event_records": event_records,
        "command_actions": command_actions,
        "resolved": resolved,
        "reference_only": reference_only,
        "unresolved": unresolved,
        "unsupported_owners": unsupported_owners,
        "complete": extension != "unknown" and unresolved == 0 and reference_only == 0,
    }
    return {
        "form_version": form_version,
        "form_extension": extension,
        "form_extension_guid": extension_guid,
        "mapping_version": MAPPING_VERSION,
        "mapping_provenance": MAPPING_PROVENANCE,
        "bindings": bindings,
        "summary": summary,
    }
