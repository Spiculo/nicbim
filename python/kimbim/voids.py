# SPDX-License-Identifier: GPL-3.0-or-later
"""Voids and cuts (W1.4): rectangular openings through a wall, independent of doors and windows.

A void is an ``IfcOpeningElement`` cut through a wall at a point, with ``KIMBIM_Void`` values. The
wall body and its joins stay; the opening is the usual IFC feature. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.pset
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_Void"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _storey(host):
    node = ifcopenshell.util.element.get_container(host) or \
        ifcopenshell.util.element.get_aggregate(host)
    for _ in range(8):
        if node is None or node.is_a("IfcBuildingStorey"):
            return node
        node = ifcopenshell.util.element.get_container(node) or \
            ifcopenshell.util.element.get_aggregate(node)
    return None


def create_void(host_guid: str, x, y, z, width=1.0, height=2.0, name="Void") -> str:
    """A rectangular void through a wall at plan (x, y), its bottom at z. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcWall"):
        return _fail("a void is cut in a wall")
    axis = A._axis_world(host)
    if axis is None:
        return _fail("the wall has no axis")
    try:
        x, y, z, width, height = (float(v) for v in (x, y, z, width, height))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if width <= 0 or height <= 0:
        return _fail("the void needs a width and a height")
    (x1, y1), (x2, y2) = axis
    length = math.dist((x1, y1), (x2, y2))
    if length < 1e-6:
        return _fail("the wall has no length")
    along = ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length
    if along < 0 or along > length:
        return _fail("the void is not along the wall")
    storey = _storey(host)
    if storey is None:
        return _fail("the wall's level is unknown")
    sill = z - A._elevation(storey)
    if sill < 0:
        return _fail("the void starts below the wall's level")
    from . import console

    made = {}
    try:
        with console.edit():
            result = json.loads(A.create_wall_opening(host_guid, along, width, height, sill, name))
            if not result.get("ok"):
                raise ValueError(result.get("error") or "could not cut the void")
            opening = B._model.by_guid(result["guid"])
            pset = ifcopenshell.api.pset.add_pset(B._model, product=opening, name=PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
                "Host": host.GlobalId, "Width": width, "Height": height,
                "Along": along, "Sill": sill})
            made["guid"] = opening.GlobalId
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made, "host": host.GlobalId,
                    "width": width, "height": height, "along": round(along, 6)})


def voids(host_guid: str = "") -> str:
    """Every NicBim void, or the voids of one wall."""
    if B._model is None:
        return B._dump({"ok": True, "voids": []})
    out = []
    for opening in B._model.by_type("IfcOpeningElement"):
        data = ifcopenshell.util.element.get_pset(opening, PSET) or {}
        if not data or (host_guid and data.get("Host") != host_guid):
            continue
        out.append({"guid": opening.GlobalId, "host": data.get("Host") or "",
                    "width": data.get("Width"), "height": data.get("Height"),
                    "along": data.get("Along"), "sill": data.get("Sill")})
    return B._dump({"ok": True, "voids": out})


def delete_void(guid: str) -> str:
    """Remove a void and restore the wall body. One undo step."""
    opening = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(opening, PSET) if opening is not None else {}
    if not data:
        return _fail("not a void")

    def action():
        A._remove_products([opening])
        return 1, [opening.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
