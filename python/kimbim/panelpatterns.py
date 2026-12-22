# SPDX-License-Identifier: GPL-3.0-or-later
"""Curtain-wall panel patterns (W8.1): apply a repeating panel family to the bays.

A pattern sets each bay to glass or solid (or open) in one undo step. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

from . import app_bridge as B
from . import authoring as A
from . import console

PATTERNS = ("checker", "bands", "solid", "glass")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def panel_patterns() -> str:
    """The available panel patterns and their options."""
    return B._dump({"ok": True, "patterns": [
        {"id": "checker", "label": "Checker", "options": []},
        {"id": "bands", "label": "Bands", "options": ["every", "kind", "thickness"]},
        {"id": "solid", "label": "All solid", "options": ["thickness"]},
        {"id": "glass", "label": "All glass", "options": []},
    ]})


def apply_panel_pattern(guid: str, pattern: str = "checker", options_json: str = "") -> str:
    """Apply a repeating panel pattern to a curtain wall's bays. One undo step."""
    wall = A._by_guid(guid) if B._model is not None else None
    if wall is None or not wall.is_a("IfcCurtainWall"):
        return _fail("not a curtain wall")
    info = json.loads(A.curtain_wall_info(guid))
    if not info.get("ok"):
        return B._dump(info)
    panels = info.get("panels") or []
    if not panels:
        return _fail("the curtain wall has no bays")
    try:
        options = json.loads(options_json) if options_json else {}
    except (TypeError, ValueError) as ex:
        return _fail(f"bad options: {ex}")
    if not isinstance(options, dict):
        return _fail("the options are an object")
    pattern = str(pattern or "checker").strip().lower()
    if pattern not in PATTERNS:
        return _fail(f"the pattern is {', '.join(PATTERNS)}")
    kind = str(options.get("kind") or "solid").strip().lower()
    if kind not in ("solid", "open"):
        return _fail("the band kind is solid or open")
    if pattern == "checker":
        kinds = ["solid" if index % 2 == 0 else "glass" for index in range(len(panels))]
    elif pattern == "bands":
        try:
            every = int(options.get("every") or 3)
        except (TypeError, ValueError) as ex:
            return _fail(str(ex))
        if not 2 <= every <= 20:
            return _fail("the band interval is 2 to 20 bays")
        kinds = [kind if (index + 1) % every == 0 else "glass" for index in range(len(panels))]
    elif pattern == "solid":
        kinds = ["solid"] * len(panels)
    else:
        kinds = ["glass"] * len(panels)
    thickness = options.get("thickness")
    if thickness is not None:
        try:
            thickness = float(thickness)
        except (TypeError, ValueError) as ex:
            return _fail(str(ex))
        if not 0.01 <= thickness <= 1.0:
            return _fail("the panel thickness is between 1 cm and 1 m")
    made = []

    def action():
        with console.edit():
            for index, bay_kind in enumerate(kinds):
                change = {"kind": bay_kind}
                if bay_kind == "solid" and thickness is not None:
                    change["thickness"] = thickness
                result = json.loads(A.set_curtain_panel(guid, index, json.dumps(change)))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not set the panel")
                made.append(bay_kind)
        return len(made), [guid], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": guid, "pattern": pattern, "panels": len(kinds), "kinds": kinds})
