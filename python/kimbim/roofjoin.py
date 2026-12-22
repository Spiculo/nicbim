# SPDX-License-Identifier: GPL-3.0-or-later
"""Roof joins (W8.4): a valley or ridge member where two roofs share an edge.

The join is an ``IfcMember`` along the shared edge at the roof thickness, with
``KIMBIM_RoofJoin`` values for both roofs. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import layers
from . import roofs as R
from . import renovation

PSET = "KIMBIM_RoofJoin"
KINDS = ("valley", "ridge")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _outline(roof):
    info = json.loads(R.roof_info(roof.GlobalId))
    if not info.get("ok"):
        return None
    return info


def _shared_edge(a_points, b_points, tolerance=0.01):
    for i, a1 in enumerate(a_points):
        a2 = a_points[(i + 1) % len(a_points)]
        for j, b1 in enumerate(b_points):
            b2 = b_points[(j + 1) % len(b_points)]
            if ((math.dist(a1, b1) <= tolerance and math.dist(a2, b2) <= tolerance)
                    or (math.dist(a1, b2) <= tolerance and math.dist(a2, b1) <= tolerance)):
                return (a1, a2) if math.dist(a1, b1) <= tolerance else (a2, a1)
    return None


def join_roofs(a_guid: str, b_guid: str, kind: str = "valley", width=0.15) -> str:
    """A valley or ridge member along the edge two roofs share. One undo step."""
    if B._model is None:
        return _fail("no model open")
    a = A._by_guid(a_guid)
    b = A._by_guid(b_guid)
    if a is None or b is None or not a.is_a("IfcRoof") or not b.is_a("IfcRoof"):
        return _fail("a roof join needs two roofs")
    if a == b:
        return _fail("a roof join needs two different roofs")
    kind = str(kind or "valley").strip().lower()
    if kind not in KINDS:
        return _fail("the roof join is a valley or a ridge")
    try:
        width = float(width)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.02 <= width <= 1.0:
        return _fail("the join width is between 2 cm and 1 m")
    info_a, info_b = _outline(a), _outline(b)
    if info_a is None or info_b is None:
        return _fail("both roofs must be NicBim roofs")
    edge = _shared_edge([tuple(p) for p in info_a["points"]], [tuple(p) for p in info_b["points"]])
    if edge is None:
        return _fail("the roofs do not share an edge")
    (x1, y1), (x2, y2) = edge
    length = math.dist((x1, y1), (x2, y2))
    if length < 0.1:
        return _fail("the shared edge is too short")
    height = max(float(info_a.get("thickness") or 0.2), float(info_b.get("thickness") or 0.2))
    z = (float(info_a.get("eaves") or 0.0) + float(info_b.get("eaves") or 0.0)) / 2.0 + height / 2.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    made = {}

    def action():
        f = B._model
        member = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name=f"Roof {kind}")
        representation = ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=length, height=height, thickness=width)
        ifcopenshell.api.geometry.assign_representation(f, product=member, representation=representation)
        matrix = np.eye(4)
        matrix[:3, 0] = [ux, uy, 0.0]
        matrix[:3, 1] = [-uy, ux, 0.0]
        matrix[:3, 3] = [x1, y1, z - height / 2.0]
        ifcopenshell.api.geometry.edit_object_placement(f, product=member, matrix=matrix, is_si=True)
        storey = ifcopenshell.util.element.get_container(a)
        if storey is not None and storey.is_a("IfcBuildingStorey"):
            ifcopenshell.api.spatial.assign_container(f, products=[member], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=member, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "RoofA": a.GlobalId, "RoofB": b.GlobalId, "Kind": kind, "Length": length,
            "Width": width, "Height": height, "X1": x1, "Y1": y1, "X2": x2, "Y2": y2})
        layers.assign_active(member)
        renovation.stamp_new(member)
        made["member"] = member
        return 1, [member.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["member"].GlobalId, "roof_a": a.GlobalId,
                    "roof_b": b.GlobalId, "kind": kind, "length": round(length, 3),
                    "point": [round((x1 + x2) / 2.0, 6), round((y1 + y2) / 2.0, 6), round(z, 6)]})


def roof_joins(roof_guid: str = "") -> str:
    """Every roof join, or the joins that touch one roof."""
    if B._model is None:
        return B._dump({"ok": True, "joins": []})
    out = []
    for member in B._model.by_type("IfcMember"):
        data = ifcopenshell.util.element.get_pset(member, PSET) or {}
        if not data:
            continue
        if roof_guid and roof_guid not in (data.get("RoofA"), data.get("RoofB")):
            continue
        out.append({"guid": member.GlobalId, "roofs": [data.get("RoofA") or "", data.get("RoofB") or ""],
                    "kind": data.get("Kind") or "", "length": data.get("Length"),
                    "width": data.get("Width"), "height": data.get("Height")})
    return B._dump({"ok": True, "joins": out})


def delete_roof_join(guid: str) -> str:
    """Remove a roof join. One undo step."""
    member = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(member, PSET) if member is not None else {}
    if not data:
        return _fail("not a roof join")

    def action():
        A._remove_products([member])
        return 1, [member.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
