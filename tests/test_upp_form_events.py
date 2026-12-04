from __future__ import annotations

import copy

import pytest

from upp_mcp.form_events import EventStructureError, extract_event_bindings


MODULE_ID = "ordinary://fixture#module"
ACTION_GUID = "e1692cc2-605b-4535-84dd-28440238746c"
NULL_GUID = "00000000-0000-0000-0000-000000000000"
CATALOG_ITEM_GUID = "c5251418-7f99-4a2f-ba62-7f3c9e7bf914"
DATA_PROCESSOR_GUID = "59d6c227-97d3-46f6-84a0-584c5a2807e1"
FIELD_GUID = "381ed624-9217-4e63-85db-c4c3cb87daae"
BUTTON_GUID = "6ff79819-710e-4145-97cd-1618da79e3e2"
UNKNOWN_GUID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"


def make_action(handler: str) -> list:
    return ["3", f'"{handler}"', ["0"]]


def make_event(event_id: int, handler: str, action_guid: str = ACTION_GUID) -> list:
    return [str(event_id), action_guid, make_action(handler)]


def make_extension(extension_guid: str, events: list | None = None) -> list:
    records = events or []
    return [extension_guid, "1", ["0", "0", [str(len(records)), *records], "1"]]


def make_control(type_guid: str, element_id: int, name: str, events: list) -> list:
    return [
        type_guid,
        str(element_id),
        ["0", "0", "0", "0", [str(len(events)), *events]],
        ["0"],
        ["14", f'"{name}"', "4294967295", "0", "0", "0"],
        ["0"],
    ]


def make_form(
    extension_guid: str = NULL_GUID,
    common_events: list | None = None,
    extension_events: list | None = None,
    controls: list | None = None,
    commands: list | None = None,
) -> list:
    common_records = common_events or []
    return [[
        "27",
        controls or [],
        ["0"],
        make_extension(extension_guid, extension_events),
        [str(len(common_records)), *common_records],
        commands or [],
    ]]


def fixture_v27() -> list:
    return make_form(
        common_events=[
            make_event(69999, "НеизвестноеСобытие"),
            make_event(70001, "ПриОткрытии"),
        ],
        controls=[
            make_control(FIELD_GUID, 159, "ИНН1", [make_event(2147483647, "ИНН1ПриИзменении")]),
            make_control(BUTTON_GUID, 279, "КнопкаГенарацииКПП", [make_event(0, "КнопкаГенерацииКППНажатие")]),
        ],
        commands=[[
            "7",
            "67918897-619b-47be-8aad-009a8b173bbe",
            "1",
            ACTION_GUID,
            make_action("ДействияФормыЗаказыПокупателей"),
            "1",
            ["4", "0", ["0"]],
            "1",
        ]],
    )


def fixture_catalog_item(handler: str = "ПередЗаписью") -> list:
    return make_form(
        extension_guid=CATALOG_ITEM_GUID,
        extension_events=[make_event(80000, handler)],
    )


def test_extracts_form_control_command_and_unresolved_with_provenance():
    result = extract_event_bindings(fixture_v27(), MODULE_ID)
    by_handler = {row["handler"]: row for row in result["bindings"]}

    assert by_handler["ПриОткрытии"]["event_name"] == "OnOpen"
    assert by_handler["ПриОткрытии"]["raw_path"] == [0, 4, 2]
    assert by_handler["ПриОткрытии"]["handler_path"] == [0, 4, 2, 2, 1]
    assert by_handler["ПриОткрытии"]["handler_raw"] == '"ПриОткрытии"'
    assert by_handler["ПриОткрытии"]["mapping_evidence"]["evidence"] == "reference_only"
    assert by_handler["ИНН1ПриИзменении"]["owner_name"] == "ИНН1"
    assert by_handler["ИНН1ПриИзменении"]["event_name"] == "OnChange"
    assert by_handler["ИНН1ПриИзменении"]["event_id"] == 2147483647
    assert by_handler["КнопкаГенерацииКППНажатие"]["owner_name"] == "КнопкаГенарацииКПП"
    assert by_handler["КнопкаГенерацииКППНажатие"]["event_name"] == "Click"
    command = by_handler["ДействияФормыЗаказыПокупателей"]
    assert command["binding_kind"] == "command_action"
    assert command["raw_path"] == [0, 5, 0]
    assert command["handler_path"] == [0, 5, 0, 4, 1]
    assert command["event_id"] is None
    assert command["name_resolution"] == "not_applicable"
    assert result["summary"]["event_records"] == 4
    assert result["summary"]["command_actions"] == 1
    assert result["summary"]["resolved"] == 0
    assert result["summary"]["reference_only"] == 3
    assert result["summary"]["unresolved"] == 1
    assert result["summary"]["complete"] is False


def test_catalog_item_extension_and_event_name_come_from_guid_not_handler():
    result = extract_event_bindings(fixture_catalog_item(handler="ПроизвольноеИмя"), MODULE_ID)
    row = result["bindings"][0]

    assert result["form_version"] == 27
    assert result["form_extension"] == "catalog_item"
    assert result["form_extension_guid"] == CATALOG_ITEM_GUID
    assert row["event_id"] == 80000
    assert row["event_name"] == "BeforeWrite"
    assert row["event_name_ru"] == "ПередЗаписью"
    assert row["name_resolution"] == "reference_only"
    assert row["handler"] == "ПроизвольноеИмя"
    assert row["handler_resolution"] == "not_checked"


def test_data_processor_event_is_reference_only():
    data = make_form(
        extension_guid=DATA_PROCESSOR_GUID,
        extension_events=[make_event(80000, "ПередСохранениемЗначений")],
    )

    row = extract_event_bindings(data, MODULE_ID)["bindings"][0]

    assert row["event_name"] == "BeforeSaveValues"
    assert row["event_name_ru"] == "ПередСохранениемЗначений"
    assert row["name_resolution"] == "reference_only"
    assert row["mapping_evidence"]["evidence"] == "reference_only"


def test_label_click_is_reference_only_without_upp_golden():
    data = make_form(
        controls=[make_control(
            "0fc7e20d-f241-460c-bdf4-5ad88e5474a5",
            120,
            "Надежность",
            [make_event(0, "НадежностьНажатие")],
        )]
    )

    row = extract_event_bindings(data, MODULE_ID)["bindings"][0]

    assert row["event_name"] == "Click"
    assert row["event_name_ru"] == "Нажатие"
    assert row["name_resolution"] == "reference_only"


def test_none_extension_differs_from_unknown():
    none_result = extract_event_bindings(make_form(), MODULE_ID)
    unknown_result = extract_event_bindings(make_form(extension_guid=UNKNOWN_GUID), MODULE_ID)

    assert none_result["form_extension"] == "none"
    assert none_result["form_extension_guid"] == NULL_GUID
    assert unknown_result["form_extension"] == "unknown"
    assert unknown_result["form_extension_guid"] == UNKNOWN_GUID


def test_unknown_extension_preserves_ambiguous_candidates():
    data = make_form(
        extension_guid=UNKNOWN_GUID,
        extension_events=[make_event(80000, "ПроизвольноеИмя")],
    )

    row = extract_event_bindings(data, MODULE_ID)["bindings"][0]

    assert row["binding_kind"] == "unresolved"
    assert row["event_name"] is None
    assert row["name_resolution"] == "ambiguous"
    assert {candidate["event_name"] for candidate in row["candidate_names"]} == {
        "BeforeWrite",
        "BeforeSaveValues",
    }


def test_unknown_owner_guid_is_unresolved_not_error():
    data = make_form(
        controls=[make_control(UNKNOWN_GUID, 10, "НовыйЭлемент", [make_event(0, "Нажатие")])]
    )

    result = extract_event_bindings(data, MODULE_ID)
    row = result["bindings"][0]

    assert row["binding_kind"] == "unresolved"
    assert row["owner_kind"] == "unknown"
    assert row["owner_type"] == UNKNOWN_GUID
    assert row["owner_path"] == [0, 1, 0]
    assert result["summary"]["event_records"] == 1
    assert result["summary"]["unresolved"] == 1
    assert result["summary"]["unsupported_owners"] == 1
    assert result["summary"]["complete"] is False


def test_ignores_service_table_with_leading_metadata():
    data = make_form(
        controls=[make_control(FIELD_GUID, 159, "ИНН1", [make_event(2147483647, "ИНН1ПриИзменении")])]
    )
    data[0][1][0][2][3] = [
        "0",
        ["1", "1", ["0", UNKNOWN_GUID, ["2", "2", ["0"], ["-8"]]]],
    ]

    result = extract_event_bindings(data, MODULE_ID)

    assert result["summary"]["event_records"] == 1
    assert result["bindings"][0]["handler"] == "ИНН1ПриИзменении"


def test_unsupported_action_is_unresolved():
    data = fixture_catalog_item()
    data[0][3][2][2][1][2][0] = "4"

    result = extract_event_bindings(data, MODULE_ID)
    row = result["bindings"][0]

    assert row["binding_kind"] == "unresolved"
    assert row["handler"] is None
    assert row["handler_extraction"] == "unsupported"
    assert result["summary"]["unresolved"] == 1
    assert result["summary"]["complete"] is False


def test_count_mismatch_is_structured_error():
    data = fixture_catalog_item()
    data[0][4][0] = "1"

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "count_mismatch"
    assert caught.value.raw_path == [0, 4]


def test_bad_action_guid_is_structured_error():
    data = fixture_catalog_item()
    data[0][3][2][2][1][1] = UNKNOWN_GUID

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "bad_action_guid"
    assert caught.value.raw_path == [0, 3, 2, 2, 1, 1]


def test_malformed_action_payload_is_structured_error():
    data = fixture_catalog_item()
    data[0][3][2][2][1][2] = ["3", '"ПередЗаписью"']

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "malformed_action"
    assert caught.value.raw_path == [0, 3, 2, 2, 1, 2]


def test_duplicate_raw_paths_are_rejected():
    bindings = [{"raw_path": [0, 4, 1]}, {"raw_path": [0, 4, 1]}]

    with pytest.raises(EventStructureError) as caught:
        from upp_mcp.form_events import _validate_unique_raw_paths

        _validate_unique_raw_paths(bindings)

    assert caught.value.code == "duplicate_raw_path"
    assert caught.value.raw_path == [0, 4, 1]


def test_report_extension_uses_nested_event_table_and_allows_empty_variant():
    data = make_form()
    data[0][3] = [
        "343b4e00-29f0-11d6-a3c7-0050bae0a776",
        "1",
        [
            "2",
            "1",
            ["0", "0"],
            ["2", make_event(80000, "ПередСохранениемЗначений"), make_event(80001, "ПослеВосстановленияЗначений")],
            "1",
            "4294967295",
        ],
    ]

    result = extract_event_bindings(data, MODULE_ID)

    assert result["form_extension"] == "report"
    assert result["summary"]["event_records"] == 2
    assert [row["event_name"] for row in result["bindings"]] == [
        "BeforeSaveValues",
        "AfterRestoreValues",
    ]
    assert all(row["name_resolution"] == "reference_only" for row in result["bindings"])

    data[0][3][2][1] = "0"
    data[0][3][2][3] = ["0"]
    empty = extract_event_bindings(data, MODULE_ID)
    assert empty["bindings"] == []
    assert empty["summary"]["complete"] is True


def test_task_extension_variant_is_reference_only_because_guid_is_unknown():
    data = make_form()
    data[0][3] = [
        "4e4d55fb-a9c5-4b82-9812-63e14bcb685c",
        "1",
        ["1", ["1", make_event(80002, "ПослеЗаписи")], "0"],
    ]

    result = extract_event_bindings(data, MODULE_ID)
    row = result["bindings"][0]

    assert result["form_extension"] == "unknown"
    assert row["event_name"] == "AfterWrite"
    assert row["name_resolution"] == "reference_only"
    assert result["summary"]["complete"] is False


def test_list_extension_without_event_table_is_empty_but_not_complete():
    data = make_form()
    data[0][3] = ["9ad84a0d-87fe-46e8-afb6-22c659c547be", "0"]

    result = extract_event_bindings(data, MODULE_ID)

    assert result["bindings"] == []
    assert result["summary"]["event_records"] == 0
    assert result["summary"]["complete"] is False


def test_version_26_never_uses_upp_27_verified_evidence():
    data = fixture_catalog_item()
    data[0][0] = "26"

    result = extract_event_bindings(data, MODULE_ID)
    row = result["bindings"][0]

    assert result["form_version"] == 26
    assert row["event_name"] == "BeforeWrite"
    assert row["name_resolution"] == "reference_only"
    assert row["mapping_evidence"]["evidence"] == "reference_only"


@pytest.mark.parametrize("version", [19, 20, 23, 25])
def test_actual_legacy_versions_are_supported_only_as_reference(version):
    data = fixture_catalog_item()
    data[0][0] = str(version)

    result = extract_event_bindings(data, MODULE_ID)
    row = result["bindings"][0]

    assert result["form_version"] == version
    assert row["event_name"] == "BeforeWrite"
    assert row["name_resolution"] == "reference_only"


def test_control_ignores_foreign_standard_action_table():
    data = make_form(
        controls=[make_control(FIELD_GUID, 159, "ИНН1", [make_event(2147483647, "ИНН1ПриИзменении")])]
    )
    data[0][1][0][2][3] = [
        "0",
        [
            "1",
            [
                "0",
                "fbe38877-b914-4fd5-8540-07dde06ba2e1",
                ["6", "0", NULL_GUID, "142", ["1", "99", "b78f2e80-ec68-11d4-9dcf-0050bae2bc79", "4", "0"], "0", "1"],
            ],
        ],
    ]

    result = extract_event_bindings(data, MODULE_ID)

    assert result["summary"]["event_records"] == 1
    assert result["bindings"][0]["handler"] == "ИНН1ПриИзменении"


def test_non_corpus_form_version_is_structured_error():
    data = copy.deepcopy(fixture_catalog_item())
    data[0][0] = "18"

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "unsupported_form_version"
    assert caught.value.raw_path == [0, 0]


TABLE_FIELD_GUID = "236a17b3-7f44-46d9-a907-75f9cdc61ab5"
SELECT_FIELD_GUID = "64483e7f-3833-48e2-8c75-2c31aac49f6e"
PANEL_GUID = "09ccdc77-ea1a-4a6d-ab1c-3435eada2433"
IMAGE_GUID = "151ef23e-6bb2-4681-83d0-35bc2217230c"
CALENDAR_BOX_GUID = "e3c063d8-ef92-41be-9c89-b70290b5368b"
GANTT_CHART_GUID = "e5fdc112-5c84-4a16-9728-72b85692b6e2"
CHART_GUID = "a8b97779-1a4b-4059-b09c-807f86d2a461"
DENDROGRAM_GUID = "984981b1-622d-4ebc-94f7-885f0cdfb59a"
GRAPHICAL_SCHEMA_FIELD_GUID = "42248403-7748-49da-b782-e4438fd7bff3"
LIST_FIELD_GUID = "19f8b798-314e-4b4e-8121-905b2a7a03f5"
FIELD_HTML_GUID = "d92a805c-98ae-4750-9158-d9ce7cec2f20"
TABLE_GUID = "ea83fe3a-ac3c-4cce-8045-3dddf35b28b1"


@pytest.mark.parametrize(
    ("guid", "owner_type", "event_id", "english", "russian"),
    [
        (TABLE_FIELD_GUID, "TableField", 0, "Selection", "Выбор"),
        (TABLE_FIELD_GUID, "TableField", 1, "DetailProcessing", "ОбработкаРасшифровки"),
        (TABLE_FIELD_GUID, "TableField", 2, "OnActivateArea", "ПриАктивизацииОбласти"),
        (TABLE_FIELD_GUID, "TableField", 3, "DragStart", "НачалоПеретаскивания"),
        (TABLE_FIELD_GUID, "TableField", 4, "DragCheck", "ПроверкаПеретаскивания"),
        (TABLE_FIELD_GUID, "TableField", 5, "DragEnd", "ОкончаниеПеретаскивания"),
        (TABLE_FIELD_GUID, "TableField", 6, "Drag", "Перетаскивание"),
        (TABLE_FIELD_GUID, "TableField", 7, "OnChangeAreaContent", "ПриИзмененииСодержимогоОбласти"),
        (PANEL_GUID, "Panel", 0, "OnCurrentPageChange", "ПриСменеСтраницы"),
        (IMAGE_GUID, "Image", 0, "Click", "Нажатие"),
        (IMAGE_GUID, "Image", 3, "DragStart", "НачалоПеретаскивания"),
        (IMAGE_GUID, "Image", 4, "DragCheck", "ПроверкаПеретаскивания"),
        (IMAGE_GUID, "Image", 5, "DragEnd", "ОкончаниеПеретаскивания"),
        (IMAGE_GUID, "Image", 6, "Drag", "Перетаскивание"),
        (CALENDAR_BOX_GUID, "CalendarBox", 0, "OnActivateDate", "ПриАктивизацииДаты"),
        (CALENDAR_BOX_GUID, "CalendarBox", 1, "Selection", "Выбор"),
        (CALENDAR_BOX_GUID, "CalendarBox", 2, "OnPeriodOutput", "ПриВыводеПериода"),
        (CALENDAR_BOX_GUID, "CalendarBox", 3, "DragStart", "НачалоПеретаскивания"),
        (CALENDAR_BOX_GUID, "CalendarBox", 4, "DragCheck", "ПроверкаПеретаскивания"),
        (CALENDAR_BOX_GUID, "CalendarBox", 5, "DragEnd", "ОкончаниеПеретаскивания"),
        (CALENDAR_BOX_GUID, "CalendarBox", 6, "Drag", "Перетаскивание"),
        (CALENDAR_BOX_GUID, "CalendarBox", 2147483647, "OnChange", "ПриИзменении"),
        (GANTT_CHART_GUID, "GanttChart", 0, "Selection", "Выбор"),
        (GANTT_CHART_GUID, "GanttChart", 1, "DetailProcessing", "ОбработкаРасшифровки"),
        (GANTT_CHART_GUID, "GanttChart", 2, "OnIntervalEditEnd", "ПриОкончанииРедактированияИнтервала"),
        (CHART_GUID, "Chart", 0, "Selection", "Выбор"),
        (CHART_GUID, "Chart", 1, "DetailProcessing", "ОбработкаРасшифровки"),
        (DENDROGRAM_GUID, "Dendrogram", 0, "Selection", "Выбор"),
        (DENDROGRAM_GUID, "Dendrogram", 1, "DetailProcessing", "ОбработкаРасшифровки"),
        (GRAPHICAL_SCHEMA_FIELD_GUID, "GraphicalSchemaField", 0, "Selection", "Выбор"),
        (GRAPHICAL_SCHEMA_FIELD_GUID, "GraphicalSchemaField", 1, "OnActivate", "ПриАктивизации"),
        (LIST_FIELD_GUID, "ListField", 17, "OnCheckChange", "ПриИзмененииФлажка"),
        (LIST_FIELD_GUID, "ListField", 34, "Selection", "Выбор"),
        (LIST_FIELD_GUID, "ListField", 37, "OnActivateRow", "ПриАктивизацииСтроки"),
        (FIELD_HTML_GUID, "FieldHtml", 0, "DocumentComplete", "ДокументСформирован"),
    ],
)
def test_reference_event_candidates_cover_corpus_classes(guid, owner_type, event_id, english, russian):
    data = make_form(controls=[make_control(guid, 1, "Элемент", [make_event(event_id, "Обработчик")])])

    row = extract_event_bindings(data, MODULE_ID)["bindings"][0]

    assert row["owner_type"] == owner_type
    assert row["event_name"] == english
    assert row["event_name_ru"] == russian
    assert row["name_resolution"] == "reference_only"
    assert row["binding_kind"] == "control_event"


def test_select_field_on_change_and_text_events():
    data = make_form(
        controls=[make_control(
            SELECT_FIELD_GUID,
            1,
            "ПолеВыбора",
            [
                make_event(2147483647, "ПолеВыбораПриИзменении"),
                make_event(10, "ПолеВыбораОкончаниеВводаТекста"),
                make_event(11, "ПолеВыбораАвтоПодборТекста"),
            ],
        )]
    )

    by_id = {row["event_id"]: row for row in extract_event_bindings(data, MODULE_ID)["bindings"]}

    assert by_id[2147483647]["event_name"] == "OnChange"
    assert by_id[2147483647]["event_name_ru"] == "ПриИзменении"
    assert by_id[2147483647]["name_resolution"] == "reference_only"
    assert by_id[10]["binding_kind"] == "control_event"
    assert by_id[10]["event_name"] == "TextEditEnd"
    assert by_id[10]["name_resolution"] == "reference_only"
    assert by_id[11]["binding_kind"] == "control_event"
    assert by_id[11]["event_name"] == "AutoCompleteText"
    assert by_id[11]["name_resolution"] == "reference_only"


@pytest.mark.parametrize("event_id,event_name", [(10, "TextEditEnd"), (11, "AutoCompleteText")])
def test_ordinary_field_text_events_remain_reference_only(event_id, event_name):
    row = single_control_event(FIELD_GUID, event_id, "ПроизвольноеИмя")

    assert row["binding_kind"] == "control_event"
    assert row["event_name"] == event_name
    assert row["mapping_id"] == f"control:Field:{event_id}"
    assert row["name_resolution"] == "reference_only"
    assert row["mapping_evidence"]["evidence"] == "reference_only"
    assert "golden" not in row["mapping_evidence"]


def test_table_field_activate_area_is_reference_not_verified():
    data = make_form(controls=[make_control(TABLE_FIELD_GUID, 1, "ПолеДокумента", [make_event(2, "Обработчик")])])

    row = extract_event_bindings(data, MODULE_ID)["bindings"][0]

    assert row["event_name"] == "OnActivateArea"
    assert row["mapping_evidence"]["evidence"] == "reference_only"
    assert row["name_resolution"] != "verified_upp_8_3_24"


def test_residual_unknown_table_and_extension_stay_unresolved():
    html = make_form(controls=[make_control(FIELD_HTML_GUID, 1, "HTML", [make_event(2, "onclick")])])
    table = make_form(controls=[make_control(TABLE_GUID, 1, "Дерево", [make_event(10000, "Действие")])])
    extension = make_form(
        extension_guid=UNKNOWN_GUID,
        extension_events=[make_event(80000, "ПроизвольноеИмя")],
    )

    html_row = extract_event_bindings(html, MODULE_ID)["bindings"][0]
    assert html_row["binding_kind"] == "control_event"
    assert html_row["event_name"] == "onclick"
    assert html_row["name_resolution"] == "reference_only"
    assert extract_event_bindings(table, MODULE_ID)["bindings"][0]["binding_kind"] == "unresolved"
    row = extract_event_bindings(extension, MODULE_ID)["bindings"][0]
    assert row["binding_kind"] == "unresolved"
    assert row["name_resolution"] == "ambiguous"


def foreign_action_record():
    return [
        "0",
        "fbe38877-b914-4fd5-8540-07dde06ba2e1",
        ["6", "0", NULL_GUID, "142", ["0"], "0", "1"],
    ]


@pytest.mark.parametrize("foreign_first", [True, False])
def test_control_mixed_action_orders_preserve_real_events(foreign_first):
    foreign = foreign_action_record()
    genuine = make_event(2147483647, "ИНН1ПриИзменении")
    records = [foreign, genuine] if foreign_first else [genuine, foreign]
    data = make_form(controls=[make_control(FIELD_GUID, 159, "ИНН1", records)])

    result = extract_event_bindings(data, MODULE_ID)

    assert result["summary"]["event_records"] == 1
    assert result["summary"]["unresolved"] == 0
    assert result["bindings"][0]["handler"] == "ИНН1ПриИзменении"


def test_extension_malformed_first_action_guid_is_structured_error():
    data = make_form(
        extension_guid=CATALOG_ITEM_GUID,
        extension_events=[
            ["80000", "not-a-guid", make_action("ПередЗаписью")],
            make_event(80001, "ПриЗаписи"),
        ],
    )

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "bad_action_guid"
    assert caught.value.raw_path == [0, 3, 2, 2, 1, 1]


def test_control_metadata_before_real_event_is_structured_error():
    data = make_form(
        controls=[make_control(
            FIELD_GUID,
            159,
            "ИНН1",
            [],
        )]
    )
    data[0][1][0][2][4] = ["2", "metadata", make_event(2147483647, "ИНН1ПриИзменении")]

    with pytest.raises(EventStructureError) as caught:
        extract_event_bindings(data, MODULE_ID)

    assert caught.value.code == "malformed_event_record"
    assert caught.value.raw_path == [0, 1, 0, 2, 4, 1]


def single_control_event(owner_guid, event_id, handler, form_version=27):
    data = make_form(
        controls=[make_control(owner_guid, 1, "Элемент", [make_event(event_id, handler)])]
    )
    data[0][0] = str(form_version)
    return extract_event_bindings(data, MODULE_ID)["bindings"][0]


def test_select_field_text_events_use_reference_mapping():
    rows = {
        event_id: single_control_event(SELECT_FIELD_GUID, event_id, "Обработчик")
        for event_id in (10, 11)
    }

    assert rows[10]["event_name"] == "TextEditEnd"
    assert rows[10]["event_name_ru"] == "ОкончаниеВводаТекста"
    assert rows[11]["event_name"] == "AutoCompleteText"
    assert rows[11]["event_name_ru"] == "АвтоПодборТекста"
    assert rows[10]["name_resolution"] == "reference_only"
    assert rows[11]["name_resolution"] == "reference_only"
    assert rows[10]["mapping_id"] == "control:SelectField:10"
    assert rows[11]["mapping_id"] == "control:SelectField:11"


def test_field_html_dom_events_use_reference_mapping():
    rows = {
        event_id: single_control_event(FIELD_HTML_GUID, event_id, "Обработчик")
        for event_id in (2, 10, 11)
    }
    legacy = single_control_event(FIELD_HTML_GUID, 2, "Обработчик", form_version=26)

    assert rows[2]["event_name"] == "onclick"
    assert rows[10]["event_name"] == "onmouseout"
    assert rows[11]["event_name"] == "onmouseover"
    assert rows[2]["event_name_ru"] == "onclick"
    assert rows[10]["event_name_ru"] == "onmouseout"
    assert rows[11]["event_name_ru"] == "onmouseover"
    assert all(row["name_resolution"] == "reference_only" for row in rows.values())
    assert legacy["name_resolution"] == "reference_only"


def test_handler_name_does_not_change_event_mapping():
    row = single_control_event(SELECT_FIELD_GUID, 10, "ПроизвольноеИмя")

    assert row["handler"] == "ПроизвольноеИмя"
    assert row["event_name"] == "TextEditEnd"
    assert row["event_name_ru"] == "ОкончаниеВводаТекста"
    assert row["name_resolution"] == "reference_only"


CATALOG_LIST_GUID = "99f52caa-7b96-4bd4-a649-aedbd230a555"
VALUE_TREE_GUID = "9ab3fa70-d2e0-4e44-baac-730682272ed2"
DOCUMENT_LIST_GUID = "8d9c2111-ed81-11d5-b9b6-0050bae0a95d"
TASK_LIST_GUID = "6438f3ff-436d-4690-a134-d62bf247035b"


def single_table_event(data_guid, event_id, form_version=27):
    control = make_control(TABLE_GUID, 1, "Таблица", [make_event(event_id, "Обработчик")])
    if data_guid is not None:
        control[2][3] = [data_guid, ["0"]]
    data = make_form(controls=[control])
    data[0][0] = str(form_version)
    return extract_event_bindings(data, MODULE_ID)["bindings"][0]


@pytest.mark.parametrize("form_version", [26, 27])
def test_table_special_events_use_data_guid_and_reference_mapping(form_version):
    cases = [
        (CATALOG_LIST_GUID, 10000, "BeforeParentChange", "ПередИзменениемРодителя", "catalog_list"),
        (CATALOG_LIST_GUID, 10001, "BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления", "catalog_list"),
        (VALUE_TREE_GUID, 10000, "BeforeExpand", "ПередРазворачиванием", "value_tree"),
        (VALUE_TREE_GUID, 10001, "BeforeCollapse", "ПередСворачиванием", "value_tree"),
        (DOCUMENT_LIST_GUID, 10000, "BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления", "document_list"),
        (TASK_LIST_GUID, 10000, "BeforeSetDeletionMark", "ПередУстановкойПометкиУдаления", "task_list"),
    ]

    for guid, event_id, english, russian, data_kind in cases:
        row = single_table_event(guid, event_id, form_version=form_version)
        assert row["event_name"] == english
        assert row["event_name_ru"] == russian
        assert row["binding_kind"] == "control_event"
        assert row["name_resolution"] == "reference_only"
        assert row["owner_data_guid"] == guid
        assert row["owner_data_kind"] == data_kind
        assert row["mapping_id"] == f"control:Table:{guid}:{event_id}"
        assert "golden" not in row["mapping_evidence"]


def test_table_unknown_or_malformed_data_context_stays_unresolved():
    rows = [
        single_table_event(UNKNOWN_GUID, 10000),
        single_table_event(None, 10000),
        single_table_event(123, 10000),
    ]

    assert all(row["binding_kind"] == "unresolved" for row in rows)
    assert all(row["event_name"] is None for row in rows)
    assert all(row["owner_data_kind"] is None for row in rows)
    assert rows[0]["owner_data_guid"] == UNKNOWN_GUID
    assert rows[1]["owner_data_guid"] is None
    assert rows[2]["owner_data_guid"] is None


def test_known_event_without_version_specific_evidence_is_reference_only():
    row = single_table_event(VALUE_TREE_GUID, 10000, form_version=25)

    assert row["event_name"] == "BeforeExpand"
    assert row["event_name_ru"] == "ПередРазворачиванием"
    assert row["binding_kind"] == "control_event"
    assert row["name_resolution"] == "reference_only"
    assert row["mapping_evidence"]["evidence"] == "reference_only"
    assert "golden" not in row["mapping_evidence"]


def test_public_mapping_uses_reference_only_without_embedded_golden():
    result = extract_event_bindings(fixture_v27(), MODULE_ID)
    mapped = [
        row for row in result["bindings"]
        if row["mapping_evidence"] is not None
    ]

    assert mapped
    assert all(row["name_resolution"] == "reference_only" for row in mapped)
    assert all(row["mapping_evidence"]["evidence"] == "reference_only" for row in mapped)
    assert all("golden" not in row["mapping_evidence"] for row in mapped)
