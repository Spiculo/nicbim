# SPDX-License-Identifier: GPL-3.0-or-later
"""Key schedules (W5.4): named keys that assign shared property values to elements.

A key schedule is stored in the project settings as ``{id: {name, classes, keys}}``, where each key
maps property sets to property values. Applying a key writes those values on the selected elements
and labels them with ``KIMBIM_Key`` (Key and Schedule), so a normal schedule can show or group by
the key. One undo step per call; same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B

KEY = "key_schedules"
PSET = "KIMBIM_Key"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _stored() -> dict:
    from . import settings

    data = settings.current().get(KEY) or {}
    return dict(data) if isinstance(data, dict) else {}


def key_schedules() -> str:
    """Every key schedule with its keys and their property values."""
    return B._dump({"ok": True, "schedules": _stored()})


def save_key_schedule(schedule_id: str, name: str, keys_json: str, classes_json: str = "[]") -> str:
    """Save a key schedule: id, name, optional IFC classes and {key: {pset: {property: value}}}."""
    from . import settings

    schedule_id = (schedule_id or "").strip()
    name = (name or "").strip()
    if not schedule_id or not name:
        return _fail("a key schedule needs an id and a name")
    try:
        keys = json.loads(keys_json)
        classes = json.loads(classes_json or "[]")
        if not isinstance(keys, dict) or not isinstance(classes, list):
            raise ValueError
        for key, values in keys.items():
            if not isinstance(key, str) or not key.strip() or not isinstance(values, dict):
                raise ValueError
            for pset, props in values.items():
                if not isinstance(pset, str) or not isinstance(props, dict):
                    raise ValueError
    except (TypeError, ValueError):
        return _fail("keys are {name: {pset: {property: value}}}")
    table = _stored()
    table[schedule_id] = {"name": name, "classes": classes, "keys": keys}
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not save the key schedule")
    return B._dump(result)


def delete_key_schedule(schedule_id: str) -> str:
    """Remove a key schedule (the values already applied to elements stay)."""
    from . import settings

    table = _stored()
    if schedule_id not in table:
        return _fail("unknown key schedule")
    del table[schedule_id]
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not delete the key schedule")
    return B._dump(result)


def apply_key(schedule_id: str, key: str, guids_json: str) -> str:
    """Apply a key's property values to the selected elements. One undo step."""
    if B._model is None:
        return _fail("no model open")
    schedule = _stored().get(schedule_id)
    if schedule is None:
        return _fail("unknown key schedule")
    values = (schedule.get("keys") or {}).get(key)
    if not isinstance(values, dict):
        return _fail("unknown key")
    try:
        elements = B._elements(guids_json)
    except ValueError as ex:
        return _fail(str(ex))
    if not elements:
        return _fail("nothing selected")
    from . import console

    applied = 0
    try:
        with console.edit():
            for element in elements:
                for pset, props in values.items():
                    for prop, value in props.items():
                        r = json.loads(B.set_property(json.dumps([element.GlobalId]), pset, prop,
                                                      json.dumps(value)))
                        if not r.get("ok"):
                            raise ValueError(r.get("error") or "could not set a property")
                for prop, value in (("Key", key), ("Schedule", schedule.get("name") or schedule_id)):
                    r = json.loads(B.set_property(json.dumps([element.GlobalId]), PSET, prop,
                                                  json.dumps(value)))
                    if not r.get("ok"):
                        raise ValueError(r.get("error") or "could not label the key")
                applied += 1
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "count": applied, "key": key})


def clear_key(guids_json: str) -> str:
    """Remove the key label from the selected elements (their values stay). One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        elements = B._elements(guids_json)
    except ValueError as ex:
        return _fail(str(ex))
    from . import console

    cleared = 0
    try:
        with console.edit():
            for element in elements:
                data = ifcopenshell.util.element.get_pset(element, PSET) or {}
                if not data:
                    continue
                pset = B._model.by_id(data["id"])
                if pset is not None:
                    ifcopenshell.api.pset.remove_pset(B._model, product=element, pset=pset)
                cleared += 1
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "count": cleared})
