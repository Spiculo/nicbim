# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-view work planes (W16.1): the free work plane stored on a level.

The app's work plane is global; this keeps each level's own plane in ``KIMBIM_View.WorkPlane`` so
switching to a plan tab restores it. One undo step per write. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_View"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _plane(storey) -> dict:
    data = ifcopenshell.util.element.get_pset(storey, PSET) or {}
    try:
        return json.loads(data.get("WorkPlane") or "{}")
    except ValueError:
        return {}


def level_work_plane(storey_guid: str) -> str:
    """The work plane stored on a level, or {} when it has none."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    return B._dump({"ok": True, "plane": _plane(storey)})


def set_level_work_plane(storey_guid: str, enabled="false", z="0", angle="0", tilt="0",
                         bearing="0") -> str:
    """Store the work plane on a level. One undo step."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        plane = {"enabled": str(enabled).strip().lower() in ("1", "true", "yes", "on"),
                 "z": float(z), "angle": float(angle), "tilt": float(tilt),
                 "bearing": float(bearing)}
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))

    def action():
        data = ifcopenshell.util.element.get_pset(storey, PSET)
        pset = B._model.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(
            B._model, product=storey, name=PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset,
                                        properties={"WorkPlane": json.dumps(plane)})
        return 1, [storey.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "plane": plane})
