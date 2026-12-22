# SPDX-License-Identifier: GPL-3.0-or-later
"""Roof openings (W8.4): a polygonal opening cut through a roof.

The opening is an ``IfcOpeningElement`` with a vertical prism from just below the roof to just above
it, related to the roof with ``IfcRelVoidsElement`` and carrying ``KIMBIM_RoofOpening`` values.
Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.geom
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_RoofOpening"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _bounds(element):
    import ifcopenshell.geom

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, element)
    verts = shape.geometry.verts
    if not verts:
        return None
    return (min(verts[0::3]), min(verts[1::3]), min(verts[2::3]),
            max(verts[0::3]), max(verts[1::3]), max(verts[2::3]))


def _area(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1]
                   - points[(i + 1) % n][0] * points[i][1] for i in range(n))) / 2.0


def create_roof_opening(roof_guid: str, points_json: str, name: str = "Roof opening") -> str:
    """A polygonal opening cut through a roof. One undo step."""
    if B._model is None:
        return _fail("no model open")
    roof = A._by_guid(roof_guid)
    if roof is None or not roof.is_a("IfcRoof"):
        return _fail("the opening needs a roof")
    try:
        points = [(float(p[0]), float(p[1])) for p in json.loads(points_json)]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if len(points) < 3:
        return _fail("a roof opening needs at least three points")
    if _area(points) < 1e-6:
        return _fail("the roof opening has no area")
    bounds = _bounds(roof)
    if bounds is None:
        return _fail("the roof has no geometry")
    x0, y0, z0, x1, y1, _z1 = bounds
    if any(not (x0 - 1e-6 <= x <= x1 + 1e-6 and y0 - 1e-6 <= y <= y1 + 1e-6)
           for x, y in points):
        return _fail("the opening is outside the roof")
    depth = (_z1 - z0) + 0.2
    made = {}

    def action():
        f = B._model
        opening = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name=name)
        ifcopenshell.api.feature.add_feature(f, feature=opening, element=roof)
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=A._body_context(), depth=depth, polyline=[(x, y) for x, y in points])
        ifcopenshell.api.geometry.assign_representation(f, product=opening, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = z0 - 0.1
        ifcopenshell.api.geometry.edit_object_placement(f, product=opening, matrix=matrix, is_si=True)
        pset = ifcopenshell.api.pset.add_pset(f, product=opening, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Host": roof.GlobalId, "PointCount": len(points), "Area": round(_area(points), 3),
            "Points": json.dumps([[round(x, 6), round(y, 6)] for x, y in points])})
        made["guid"] = opening.GlobalId
        return 1, [roof.GlobalId, opening.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "host": roof.GlobalId,
                    "area": round(_area(points), 3)})


def roof_openings(roof_guid: str = "") -> str:
    """Every roof opening, or the openings of one roof."""
    if B._model is None:
        return B._dump({"ok": True, "openings": []})
    out = []
    for opening in B._model.by_type("IfcOpeningElement"):
        data = ifcopenshell.util.element.get_pset(opening, PSET) or {}
        if not data or (roof_guid and data.get("Host") != roof_guid):
            continue
        out.append({"guid": opening.GlobalId, "host": data.get("Host") or "",
                    "area": data.get("Area"), "points": data.get("Points") or "[]"})
    return B._dump({"ok": True, "openings": out})


def delete_roof_opening(guid: str) -> str:
    """Remove a roof opening and restore the roof. One undo step."""
    opening = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(opening, PSET) if opening is not None else {}
    if not data:
        return _fail("not a roof opening")

    def action():
        A._remove_products([opening])
        return 1, [opening.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
