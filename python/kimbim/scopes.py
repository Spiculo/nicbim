# SPDX-License-Identifier: GPL-3.0-or-later
"""Scope boxes (W5.5): named 3D boxes that scope views.

A scope box is project data (``scope_boxes`` in the settings): a name and a min/max corner. A
drawing stores the box's id; its generation keeps only the elements that intersect the box and
frames the drawing to it. Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import re

import ifcopenshell.geom
import numpy as np

from . import app_bridge as B
from . import authoring as A

KEY = "scope_boxes"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _stored() -> dict:
    from . import settings

    data = settings.current().get(KEY) or {}
    return dict(data) if isinstance(data, dict) else {}


def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-") or "scope"
    taken = set(_stored())
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    return out


def _vector(value, field: str) -> list:
    try:
        v = json.loads(value) if isinstance(value, str) else value
        if not isinstance(v, (list, tuple)) or len(v) != 3:
            raise ValueError
        return [float(x) for x in v]
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be [x, y, z]")


def scope_boxes() -> str:
    """Every scope box with its id, name and corners."""
    return B._dump({"ok": True, "scope_boxes": [{"id": k, **v} for k, v in _stored().items()]})


def create_scope_box(name: str, min_json, max_json, box_id: str = "") -> str:
    """Save a named scope box from its min and max corners. One undo step."""
    from . import settings

    name = (name or "").strip()
    if not name:
        return _fail("a scope box needs a name")
    try:
        lo = _vector(min_json, "min")
        hi = _vector(max_json, "max")
    except ValueError as ex:
        return _fail(str(ex))
    if any(lo[i] >= hi[i] for i in range(3)):
        return _fail("the box's min must be below its max")
    table = _stored()
    bid = box_id or _slug(name)
    table[bid] = {"name": name, "min": lo, "max": hi}
    r = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not r.get("ok"):
        return _fail(r.get("error") or "could not save the scope box")
    return B._dump({**r, "id": bid, "box": table[bid]})


def delete_scope_box(box_id: str) -> str:
    """Remove a scope box (drawings that used it lose their scope)."""
    from . import settings

    table = _stored()
    if box_id not in table:
        return _fail("unknown scope box")
    del table[box_id]
    r = json.loads(settings.set_project_settings(json.dumps({KEY: table})))
    if not r.get("ok"):
        return _fail(r.get("error") or "could not delete the scope box")
    return B._dump(r)


def scope_bounds(box_id: str):
    """[x0, y0, z0, x1, y1, z1] for a box, or None."""
    box = _stored().get(box_id)
    if box is None:
        return None
    return [*box["min"], *box["max"]]


def assign_scope_box(drawing_guid: str, box_id: str = "") -> str:
    """Scope a drawing to a box (or clear it with an empty id). One undo step."""
    if box_id and box_id not in _stored():
        return _fail("unknown scope box")
    from . import drawings

    drawing = A._by_guid(drawing_guid) if B._model is not None else None
    if drawing is None:
        return _fail("unknown drawing")

    def change(d):
        from . import drawgen as G

        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        s["scope"] = box_id or ""
        G.write_settings(B._model, d, s)

    try:
        return drawings._edit(drawing_guid, change)
    except ValueError as ex:
        return _fail(str(ex))


def _bounds(element) -> list | None:
    try:
        s = ifcopenshell.geom.settings()
        s.set("use-world-coords", True)
        shape = ifcopenshell.geom.create_shape(s, element)
        verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    except Exception:
        return None
    if len(verts) == 0:
        return None
    return verts.min(axis=0).tolist() + verts.max(axis=0).tolist()


def selection_bounds(guids_json: str) -> str:
    """The world bounding box of the selected elements: {min: [x,y,z], max: [x,y,z]}."""
    if B._model is None:
        return _fail("no model open")
    try:
        elements = B._elements(guids_json)
    except ValueError as ex:
        return _fail(str(ex))
    if not elements:
        return _fail("nothing selected")
    lo = [1e30, 1e30, 1e30]
    hi = [-1e30, -1e30, -1e30]
    found = False
    for element in elements:
        b = _bounds(element)
        if b is None:
            continue
        found = True
        for i in range(3):
            lo[i] = min(lo[i], b[i])
            hi[i] = max(hi[i], b[i + 3])
    if not found:
        return _fail("the selection has no geometry")
    return B._dump({"ok": True, "min": [round(v, 6) for v in lo], "max": [round(v, 6) for v in hi]})
