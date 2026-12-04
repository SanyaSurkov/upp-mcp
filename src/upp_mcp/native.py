from __future__ import annotations

from .policy import command_class
from .uia import UiaError


class NativeOrdinary:
    def __init__(self, client, generation: str) -> None:
        self.client = client
        self.generation = generation
        self._refs: dict[str, dict] = {}
        self._keys: dict[str, str] = {}
        self._counter = 0

    def clear(self) -> None:
        self._refs.clear()
        self._keys.clear()
        self._counter = 0

    def owns(self, ref: str) -> bool:
        return ref in self._refs

    def _native_call(self, action: str, **kwargs) -> dict:
        command_class(action)
        result = self.client.call(action, check=False, **kwargs)
        if not isinstance(result, dict):
            raise UiaError("INVALID_RESPONSE", "Native response is not an object")
        return result

    def _issue_ref(self, row: dict) -> str:
        key = row.get("key")
        if not isinstance(key, str) or not key:
            raise UiaError("INVALID_RESPONSE", "Native object key is missing")
        ref = self._keys.get(key)
        if ref is None:
            self._counter += 1
            ref = f"n:{self.generation}:{self._counter}"
            self._keys[key] = ref
        current = self._refs.get(ref, {})
        self._refs[ref] = {
            "key": key,
            "handle": row.get("handle", current.get("handle")),
            "class": row.get("class", current.get("class")),
            "title": row.get("title", current.get("title")),
        }
        return ref

    def _resolve(self, ref: str) -> dict:
        if ref not in self._refs:
            raise UiaError("stale_ref", "Native ref was not issued by this session")
        return self._refs[ref]

    def _project(self, row: dict) -> dict:
        result = {"ref": self._issue_ref(row)}
        for field in ("class", "name", "title", "type"):
            value = row.get(field)
            if value is not None and value != "":
                result[field] = value
        return result

    def _project_response_object(self, row: dict) -> dict:
        ref = self._issue_ref(row)
        result = {
            field: value
            for field, value in row.items()
            if field not in {"key", "handle"}
        }
        result["ref"] = ref
        return result

    def _ref_for_native_key(self, key: str) -> str:
        return self._issue_ref({"key": key})

    def _sanitize_payload(self, value):
        if isinstance(value, list):
            return [self._sanitize_payload(item) for item in value]
        if not isinstance(value, dict):
            return value
        if isinstance(value.get("key"), str):
            ref = self._issue_ref(value)
            result = {
                field: self._sanitize_payload(item)
                for field, item in value.items()
                if field not in {"key", "handle"}
            }
            result["ref"] = ref
            return result
        result = {}
        for field, item in value.items():
            if field == "handle":
                continue
            if field == "root_key" and isinstance(item, str):
                result["root_ref"] = self._ref_for_native_key(item)
            elif field == "target" and isinstance(item, str):
                result[field] = self._ref_for_native_key(item)
            elif field == "rows":
                result[field] = item
            else:
                result[field] = self._sanitize_payload(item)
        return result

    def _clean_response(
        self, response: dict, ref: str | None = None, choose: bool = False
    ) -> dict:
        result = self._sanitize_payload(response)
        if choose:
            for field in ("value_before", "value_after"):
                if isinstance(result.get(field), str):
                    result[field] = self._ref_for_native_key(result[field])
        if ref is not None:
            result["ref"] = ref
            if "target" in result:
                result["target"] = ref
        return result

    def list_windows(self) -> dict:
        response = self._native_call("get_child_objects", scope="application")
        if response.get("ok") is False:
            return response
        children = response.get("children")
        if not isinstance(children, list):
            raise UiaError("INVALID_RESPONSE", "Native window list is missing")
        windows = []
        for row in children:
            if not isinstance(row, dict):
                raise UiaError("INVALID_RESPONSE", "Native window is not an object")
            ref = self._issue_ref(row)
            windows.append(
                {
                    "id": ref,
                    "window_id": ref,
                    "title": row.get("title") or row.get("name") or "",
                    "class": row.get("class"),
                    "provider": "native",
                }
            )
        return {"ok": True, "windows": windows}

    def find_objects(
        self, window_ref: str, title: str | None = None, timeout: int = 0
    ) -> dict:
        window = self._resolve(window_ref)
        kwargs = {"root_key": window["key"]}
        if title is not None:
            kwargs["title"] = title
        if timeout:
            kwargs["timeout"] = timeout
        response = self._native_call("find_objects", **kwargs)
        if response.get("ok") is False:
            return response
        rows = response.get("objects")
        if not isinstance(rows, list):
            raise UiaError("INVALID_RESPONSE", "Native object list is missing")
        objects = []
        for row in rows:
            if not isinstance(row, dict):
                raise UiaError("INVALID_RESPONSE", "Native object is not a map")
            objects.append(self._project(row))
        return {
            "ok": True,
            "objects": objects,
            "complete": bool(objects) or not timeout,
        }

    def snapshot(self, window_ref: str) -> dict:
        return self.find_objects(window_ref)

    def get_cell_text(self, ref: str, column: str) -> dict:
        table = self._resolve(ref)
        if table.get("class") != "Table":
            raise UiaError("invalid_args", "Native ref is not a table")
        kwargs = {"key": table["key"], "column": column}
        if table.get("handle") is not None:
            kwargs["handle"] = table["handle"]
        response = self._native_call("get_cell_text", **kwargs)
        return self._clean_response(response, ref)

    def field_action(
        self,
        action: str,
        ref: str,
        text: str | None = None,
        finish: bool = True,
    ) -> dict:
        if action not in {
            "get_text",
            "is_visible",
            "is_enabled",
            "activate",
            "click",
            "input_text",
        }:
            raise UiaError("invalid_action", f"Unsupported native field action: {action}")
        element = self._resolve(ref)
        if element.get("handle") is None:
            raise UiaError("invalid_args", "Native element has no action handle")
        kwargs = {"key": element["key"], "handle": element["handle"]}
        if action == "input_text":
            if text is None:
                raise UiaError("invalid_args", "Text is required")
            kwargs.update({"text": text, "finish": finish})
        response = self._native_call(action, **kwargs)
        return self._clean_response(response, ref)

    def _read_rows_without_active_window(self, table: dict, max_rows: int) -> dict:
        target = table["key"]
        handle = table["handle"]
        first = self._native_call("goto_first_row", key=target, handle=handle)
        if first.get("ok") is False:
            first["selection_cleared"] = False
            return first
        rows = []
        for _ in range(10000):
            response = self._native_call("get_selected_rows", key=target, handle=handle)
            if response.get("ok") is False:
                response["selection_cleared"] = False
                return response
            current = response.get("rows", [])
            if not current:
                break
            if len(current) != 1:
                return {
                    "ok": False,
                    "target": target,
                    "selection_cleared": False,
                    "error": "Ordinary row traversal requires one current row",
                }
            row = current[0]
            if rows and row == rows[-1]:
                break
            rows.append(row)
            next_row = self._native_call("goto_next_row", key=target, handle=handle)
            if next_row.get("ok") is False:
                next_row["selection_cleared"] = False
                return next_row
        if rows:
            cleared = self._native_call(
                "goto_row", key=target, handle=handle, toggle_selection=True
            )
            if cleared.get("ok") is False:
                cleared["selection_cleared"] = False
                return cleared
            final = self._native_call("get_selected_rows", key=target, handle=handle)
            if final.get("rows"):
                return {
                    "ok": False,
                    "target": target,
                    "selection_cleared": False,
                    "error": "Table selection could not be cleared",
                }
        return {
            "ok": True,
            "target": target,
            "scope": "selectable_rows",
            "rows": rows[:max_rows],
            "row_count": len(rows),
            "returned_rows": min(len(rows), max_rows),
            "truncated": len(rows) > max_rows,
            "selection_cleared": True,
            "complete": False,
            "stop_reason": "repeated_row",
            "compatibility": "ordinary_active_window",
        }

    def table_action(
        self,
        action: str,
        ref: str,
        column=None,
        value=None,
        direction: str = "down",
        toggle_selection: bool = False,
        fields: dict | None = None,
        max_rows: int = 500,
        subordinates: bool = False,
    ) -> dict:
        if action not in {
            "read_rows",
            "select_all_rows",
            "get_selected_rows",
            "get_current_item",
            "goto_first_row",
            "goto_last_row",
            "goto_next_row",
            "goto_previous_row",
            "goto_row",
            "choose_row",
            "change_row",
            "expand",
            "collapse",
        }:
            raise UiaError("invalid_action", f"Unsupported native table action: {action}")
        table = self._resolve(ref)
        if table.get("class") != "Table":
            raise UiaError("invalid_args", "Native ref is not a table")
        if table.get("handle") is None:
            raise UiaError("invalid_args", "Native table has no action handle")
        kwargs = {"key": table["key"], "handle": table["handle"]}
        if action == "read_rows":
            kwargs["max_rows"] = max_rows
        if action in {
            "goto_first_row",
            "goto_last_row",
            "goto_next_row",
            "goto_previous_row",
            "goto_row",
        }:
            kwargs["toggle_selection"] = toggle_selection
            if column is not None:
                kwargs["column"] = column
        if action == "goto_row":
            kwargs["direction"] = direction
            if value is not None:
                kwargs["value"] = value
            if fields is not None:
                kwargs["fields"] = fields
        if action in {"expand", "collapse"}:
            kwargs["subordinates"] = subordinates
            if column is not None:
                kwargs["row_column"] = column
            if value is not None:
                kwargs["row_value"] = value
        response = self._native_call(action, **kwargs)
        if action == "read_rows" and "active window changed or is unavailable" in str(
            response.get("error", "")
        ):
            response = self._read_rows_without_active_window(table, max_rows)
        return self._clean_response(
            response, ref, choose=action == "choose_row"
        )

    def get_active_window(self) -> dict:
        response = self._native_call("get_active_window")
        if response.get("key"):
            return self._project_response_object(response)
        return response

    def get_current_error(self) -> dict:
        return self._native_call("get_current_error")

    def form_action(
        self,
        action: str,
        ref: str | None = None,
        window_title: str | None = None,
        timeout: int = 60,
    ) -> dict:
        if action == "wait_for_closing":
            return self._native_call(
                action, window_title=window_title, timeout=timeout
            )
        if action not in {"current_modified", "get_current_element"}:
            raise UiaError("invalid_action", f"Unsupported native form action: {action}")
        form = self._resolve(ref)
        if form.get("class") != "UnmanagedForm":
            raise UiaError("invalid_args", "Native ref is not an unmanaged form")
        if form.get("handle") is None:
            raise UiaError("invalid_args", "Native form has no action handle")
        response = self._native_call(
            action, key=form["key"], handle=form["handle"]
        )
        return self._clean_response(response, ref)

    def get_user_message_texts(self) -> dict:
        return self._native_call("get_user_message_texts")

    def answer_dialog(self, confirm: bool = True, timeout: int = 5) -> dict:
        response = self._native_call("answer_dialog", confirm=confirm, timeout=timeout)
        if not response.get("ok") or response.get("answered") is not None:
            return response
        listed = self.list_windows()
        if not listed.get("ok"):
            return {
                "ok": False,
                "code": listed.get("code", "dialog_unavailable"),
                "answered": None,
                "question": None,
            }
        dialogs = [
            row for row in listed["windows"] if row.get("title") == "1С:Предприятие"
        ]
        if not dialogs:
            return response
        if len(dialogs) != 1:
            return {
                "ok": False,
                "code": "ambiguous_dialog",
                "answered": None,
                "question": None,
            }
        found = self.find_objects(dialogs[0]["id"])
        if not found.get("ok"):
            return found
        objects = found["objects"]
        question = next(
            (
                row.get("title")
                for row in objects
                if row.get("class") in {"Decoration", "EditField"} and row.get("title")
            ),
            None,
        )
        wanted = "Да" if confirm else "Нет"
        buttons = [
            row
            for row in objects
            if row.get("class") == "Button" and row.get("title") == wanted
        ]
        if len(buttons) != 1:
            return {
                "ok": False,
                "code": "dialog_button_unavailable",
                "answered": None,
                "question": question,
            }
        clicked = self.field_action("click", buttons[0]["ref"])
        if not clicked.get("ok"):
            return {**clicked, "answered": None, "question": question}
        readback = self.list_windows()
        if not readback.get("ok"):
            return {
                "ok": False,
                "code": "dialog_unverified",
                "answered": None,
                "question": question,
            }
        if any(row["id"] == dialogs[0]["id"] for row in readback["windows"]):
            return {
                "ok": False,
                "code": "dialog_unverified",
                "answered": None,
                "question": question,
            }
        return {
            "ok": True,
            "answered": wanted,
            "question": question,
            "verification": "application_windows",
        }

    def execute_command(self, command: str) -> dict:
        if not command:
            raise UiaError("invalid_args", "Navigation command is required")
        response = self._native_call("execute_command", command=command)
        return self._clean_response(response)

    def close_window(self, window_ref: str) -> dict:
        window = self._resolve(window_ref)
        response = self._native_call("close_window", key=window["key"])
        readback = self._native_call("get_child_objects", scope="application")
        children = readback.get("children")
        if readback.get("ok") is False or not isinstance(children, list):
            raise UiaError("close_unverified", "Native window close was not verified")
        if any(row.get("key") == window["key"] for row in children if isinstance(row, dict)):
            if response.get("ok") is False:
                return self._clean_response(response, window_ref)
            raise UiaError("close_unverified", "Native window remains open")
        self._refs.pop(window_ref, None)
        self._keys.pop(window["key"], None)
        return {
            "ok": True,
            "closed": True,
            "changed": True,
            "window_id": window_ref,
        }
