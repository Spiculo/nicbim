# SPDX-License-Identifier: GPL-3.0-or-later
"""Shared parameter definitions (W1.3): named project parameters with a kind and a property set.

A definition is project data (``shared_parameters``); applying it writes the property on the selected
elements through the normal property path, so schedules and properties see it. Same protocol as
app_bridge.
"""
from __future__ import annotations

import json

from . import app_bridge as B

KEY = "shared_parameters"
KINDS = ("text", "number", "integer", "boolean", "length", "area", "volume")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _stored() -> dict:
    from . import settings

    data = settings.current().get(KEY) or {}
    return dict(data) if isinstance(data, dict) else {}


def _definition(parameter_id: str) -> dict | None:
    return _stored().get(parameter_id)


def _valid(entry: dict) -> str | None:
    if not isinstance(entry.get("name"), str) or not entry["name"].strip():
        return "the shared parameter needs a name"
    if entry.get("kind") not in KINDS:
        return "the kind is text, number, integer, boolean, length, area or volume"
    if not isinstance(entry.get("pset"), str) or not entry["pset"].strip():
        return "the shared parameter needs a property set"
    if entry.get("group") is not None and not isinstance(entry["group"], str):
        return "the group must be text"
    if entry.get("description") is not None and not isinstance(entry["description"], str):
        return "the description must be text"
    return None


def _value_error(kind: str, value) -> str | None:
    if kind == "text":
        return None if isinstance(value, str) else "the value must be text"
    if kind == "boolean":
        return None if isinstance(value, bool) else "the value must be true or false"
    if kind == "integer":
        return None if isinstance(value, int) and not isinstance(value, bool) else "the value must be a whole number"
    if kind in ("number", "length", "area", "volume"):
        return None if isinstance(value, (int, float)) and not isinstance(value, bool) else "the value must be a number"
    return "unknown kind"


def shared_parameters() -> str:
    """Every shared parameter definition."""
    return B._dump({"ok": True, "parameters": [{"id": key, **value} for key, value in _stored().items()]})


def save_shared_parameter(parameter_id: str, name: str, kind: str, pset: str, group: str = "",
                          description: str = "") -> str:
    """Create or replace a shared parameter definition. One undo step."""
    from . import settings

    parameter_id = (parameter_id or "").strip()
    if not parameter_id:
        return _fail("a shared parameter needs an id")
    entry = {"name": (name or "").strip(), "kind": (kind or "").strip().lower(),
             "pset": (pset or "").strip(), "group": (group or "").strip(),
             "description": (description or "").strip()}
    if (error := _valid(entry)) is not None:
        return _fail(error)
    table = _stored()
    table[parameter_id] = entry
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not save the shared parameter")
    return B._dump({**result, "id": parameter_id})


def delete_shared_parameter(parameter_id: str) -> str:
    """Remove a shared parameter definition; values already written stay. One undo step."""
    from . import settings

    table = _stored()
    if parameter_id not in table:
        return _fail("unknown shared parameter")
    del table[parameter_id]
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not delete the shared parameter")
    return B._dump(result)


def apply_shared_parameter(guids_json: str, parameter_id: str, value_json: str) -> str:
    """Write a shared parameter value on the selected elements. One undo step."""
    entry = _definition(parameter_id)
    if entry is None:
        return _fail("unknown shared parameter")
    try:
        value = json.loads(value_json)
    except ValueError as ex:
        return _fail(str(ex))
    if (error := _value_error(entry["kind"], value)) is not None:
        return _fail(error)
    result = json.loads(B.set_property(guids_json, entry["pset"], entry["name"], json.dumps(value)))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not write the parameter")
    return B._dump({**result, "id": parameter_id, "name": entry["name"]})


def remove_shared_parameter(guids_json: str, parameter_id: str) -> str:
    """Remove a shared parameter value from the selected elements. One undo step."""
    entry = _definition(parameter_id)
    if entry is None:
        return _fail("unknown shared parameter")
    result = json.loads(B.remove_property(guids_json, entry["pset"], entry["name"]))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not remove the parameter")
    return B._dump({**result, "id": parameter_id})
