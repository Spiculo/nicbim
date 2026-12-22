# SPDX-License-Identifier: GPL-3.0-or-later
"""View filters (W5.9): named rule sets that hide matching elements in a drawing.

A filter is project data (``view_filters``): a name and rules in the graphics ``when``/``then``
syntax. A drawing stores the filters assigned to it; generation hides the elements whose rule says
``then.hide``. Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import re

from . import app_bridge as B
from . import authoring as A

KEY = "view_filters"
STYLE_KEYS = ("halftone", "line_color", "line_weight", "fill", "transparency", "surface")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _stored() -> dict:
    from . import settings

    data = settings.current().get(KEY) or {}
    return dict(data) if isinstance(data, dict) else {}


def view_filters() -> str:
    """Every view filter with its id, name and rules."""
    return B._dump({"ok": True, "filters": [{"id": k, **v} for k, v in _stored().items()]})


def save_view_filter(filter_id: str, name: str, rules_json: str) -> str:
    """Save a view filter: id, name and rules [{name, when, then}]. One undo step."""
    from . import settings

    filter_id = (filter_id or "").strip()
    name = (name or "").strip()
    if not filter_id or not name:
        return _fail("a view filter needs an id and a name")
    try:
        rules = json.loads(rules_json)
        if not isinstance(rules, list):
            raise ValueError
        for rule in rules:
            if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict) \
                    or not isinstance(rule.get("then"), dict):
                raise ValueError
            then = rule["then"]
            if "halftone" in then and not isinstance(then["halftone"], bool):
                raise ValueError("halftone is true or false")
            for key in ("line_color", "fill"):
                if key in then and not (isinstance(then[key], str) and _HEX.match(then[key])):
                    raise ValueError(f"{key} is #rrggbb")
            if "line_weight" in then:
                weight = float(then["line_weight"])
                if not 0.01 <= weight <= 5.0:
                    raise ValueError("the line weight is 0.01..5 mm")
            if "transparency" in then:
                transparency = float(then["transparency"])
                if not 0.0 <= transparency <= 1.0:
                    raise ValueError("transparency is 0..1")
    except (TypeError, ValueError) as ex:
        return _fail(f"rules are [{{name, when, then}}]: {ex}")
    table = _stored()
    table[filter_id] = {"name": name, "rules": rules}
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not save the view filter")
    return B._dump({**result, "id": filter_id})


def delete_view_filter(filter_id: str) -> str:
    """Remove a view filter (drawings that used it stop hiding its elements)."""
    from . import settings

    table = _stored()
    if filter_id not in table:
        return _fail("unknown view filter")
    del table[filter_id]
    result = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not delete the view filter")
    return B._dump(result)


def assign_view_filter(drawing_guid: str, filter_id: str, enabled="true") -> str:
    """Assign or remove a view filter on a drawing. One undo step."""
    if filter_id and filter_id not in _stored():
        return _fail("unknown view filter")
    from . import drawings

    drawing = A._by_guid(drawing_guid) if B._model is not None else None
    if drawing is None:
        return _fail("unknown drawing")
    on = str(enabled).strip().lower() in ("1", "true", "yes", "on")

    def change(d):
        from . import drawgen as G

        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        filters = dict(s.get("filters") or {})
        if on:
            filters[filter_id] = True
        else:
            filters.pop(filter_id, None)
        s["filters"] = filters
        G.write_settings(B._model, d, s)

    try:
        return drawings._edit(drawing_guid, change)
    except ValueError as ex:
        return _fail(str(ex))


def drawing_filters(drawing_guid: str) -> str:
    """The filters assigned to a drawing."""
    drawing = A._by_guid(drawing_guid) if B._model is not None else None
    if drawing is None:
        return _fail("unknown drawing")
    from . import drawgen as G

    s = G.settings_of(drawing)
    if s is None:
        return _fail("not a drawing")
    return B._dump({"ok": True, "filters": s.get("filters") or {}})


def _rules(drawing) -> list:
    """The rules of the filters assigned to the drawing, in filter order."""
    from . import drawgen as G

    s = G.settings_of(drawing)
    if not s:
        return []
    rules = []
    for filter_id, on in (s.get("filters") or {}).items():
        if not on:
            continue
        flt = _stored().get(filter_id)
        if flt:
            rules += [r for r in flt.get("rules", []) if isinstance(r, dict)]
    return rules


def hidden_elements(drawing) -> set:
    """GlobalIds hidden by the drawing's assigned view filters."""
    from . import graphics

    rules = _rules(drawing)
    if not rules:
        return set()
    hidden = set()
    shared = {}
    for element in B._model.by_type("IfcProduct"):
        facts = graphics._Facts(element, shared)
        for rule in rules:
            if graphics.matches(rule.get("when", {}), element, facts) and (rule.get("then") or {}).get("hide"):
                hidden.add(element.GlobalId)
                break
    return hidden


def overrides(drawing) -> dict:
    """{guid: then}: the style overrides the drawing's filters give matching elements (not hidden)."""
    from . import graphics

    rules = _rules(drawing)
    if not rules:
        return {}
    out = {}
    shared = {}
    for element in B._model.by_type("IfcProduct"):
        facts = graphics._Facts(element, shared)
        for rule in rules:
            if not graphics.matches(rule.get("when", {}), element, facts):
                continue
            then = rule.get("then") or {}
            if then.get("hide"):
                break
            style = {key: then[key] for key in STYLE_KEYS if key in then}
            if style:
                out[element.GlobalId] = style
            break
    return out
