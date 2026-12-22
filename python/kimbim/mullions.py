# SPDX-License-Identifier: GPL-3.0-or-later
"""Curtain-wall corners (W8.2): a square corner post where two curtain walls meet.

The post is an ``IfcMember`` aggregated to one of the walls and carries ``KIMBIM_CurtainCorner``
values for both walls, the shared point, its size and height. Same protocol as app_bridge.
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
from . import materials
from . import renovation

PSET = "KIMBIM_CurtainCorner"
WALL_PSET = "KIMBIM_CurtainWall"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _ends(wall):
    data = ifcopenshell.util.element.get_pset(wall, WALL_PSET) or {}
    try:
        x1, y1, x2, y2 = (float(v) for v in json.loads(data.get("Axis") or "[]"))
    except (TypeError, ValueError):
        return None
    return (x1, y1), (x2, y2)


def _shared(a, b):
    ends_a, ends_b = _ends(a), _ends(b)
    if not ends_a or not ends_b:
        return None
    for p in ends_a:
        for q in ends_b:
            if math.dist(p, q) <= 0.01:
                return p
    return None


def create_corner(a_guid: str, b_guid: str, size=0.08, material="") -> str:
    """A square corner post where two curtain walls share an end. One undo step."""
    if B._model is None:
        return _fail("no model open")
    a = A._by_guid(a_guid)
    b = A._by_guid(b_guid)
    if a is None or b is None or not a.is_a("IfcCurtainWall") or not b.is_a("IfcCurtainWall"):
        return _fail("a corner joins two curtain walls")
    if a == b:
        return _fail("a corner joins two different curtain walls")
    point = _shared(a, b)
    if point is None:
        return _fail("the curtain walls do not share an end")
    try:
        size = float(size)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.02 <= size <= 0.5:
        return _fail("the corner size is between 2 cm and 50 cm")
    data_a = ifcopenshell.util.element.get_pset(a, WALL_PSET) or {}
    data_b = ifcopenshell.util.element.get_pset(b, WALL_PSET) or {}
    try:
        height = min(float(data_a.get("Height") or 3.0), float(data_b.get("Height") or 3.0))
        base = min(float(data_a.get("Base") or 0.0), float(data_b.get("Base") or 0.0))
    except (TypeError, ValueError):
        return _fail("the curtain walls have no usable height")
    material = (material or "").strip()
    made = {}

    def action():
        f = B._model
        post = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name="Curtain corner")
        representation = ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=size, height=height, thickness=size)
        ifcopenshell.api.geometry.assign_representation(f, product=post, representation=representation)
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3], matrix[2][3] = point[0] - size / 2.0, point[1] - size / 2.0, base
        ifcopenshell.api.geometry.edit_object_placement(f, product=post, matrix=matrix, is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=[post], relating_object=a)
        pset = ifcopenshell.api.pset.add_pset(f, product=post, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "WallA": a.GlobalId, "WallB": b.GlobalId, "Size": size, "Height": height,
            "X": point[0], "Y": point[1], "Base": base, "Material": material})
        if material:
            ifcopenshell.api.material.assign_material(
                f, products=[post], material=materials.ensure(material, f))
        layers.assign_active(post)
        renovation.stamp_new(post)
        made["post"] = post
        return 1, [post.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["post"].GlobalId, "point": [point[0], point[1]],
                    "size": size, "height": height})


def curtain_corners(wall_guid: str = "") -> str:
    """Every curtain corner, or the corners that touch one wall."""
    if B._model is None:
        return B._dump({"ok": True, "corners": []})
    out = []
    for post in B._model.by_type("IfcMember"):
        data = ifcopenshell.util.element.get_pset(post, PSET) or {}
        if not data:
            continue
        if wall_guid and wall_guid not in (data.get("WallA"), data.get("WallB")):
            continue
        out.append({"guid": post.GlobalId, "walls": [data.get("WallA") or "", data.get("WallB") or ""],
                    "point": [data.get("X"), data.get("Y")], "size": data.get("Size"),
                    "height": data.get("Height"), "material": data.get("Material") or ""})
    return B._dump({"ok": True, "corners": out})


def delete_corner(guid: str) -> str:
    """Remove a curtain corner. One undo step."""
    post = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(post, PSET) if post is not None else {}
    if not data:
        return _fail("not a curtain corner")

    def action():
        A._remove_products([post])
        return 1, [post.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


MITRE_PSET = "KIMBIM_CurtainMitre"


def _direction(wall, point):
    ends = _ends(wall)
    if not ends:
        return None
    a, b = ends
    if math.dist(a, point) <= 0.01:
        dx, dy = b[0] - a[0], b[1] - a[1]
    elif math.dist(b, point) <= 0.01:
        dx, dy = a[0] - b[0], a[1] - b[1]
    else:
        return None
    length = math.hypot(dx, dy)
    return (dx / length, dy / length) if length > 1e-9 else None


def create_mitre(a_guid: str, b_guid: str, size=0.08, thickness=0.02, material="") -> str:
    """A diagonal miter plate at the corner where two curtain walls share an end. One undo step."""
    if B._model is None:
        return _fail("no model open")
    a = A._by_guid(a_guid)
    b = A._by_guid(b_guid)
    if a is None or b is None or not a.is_a("IfcCurtainWall") or not b.is_a("IfcCurtainWall"):
        return _fail("a mitre joins two curtain walls")
    if a == b:
        return _fail("a mitre joins two different curtain walls")
    point = _shared(a, b)
    if point is None:
        return _fail("the curtain walls do not share an end")
    direction_a, direction_b = _direction(a, point), _direction(b, point)
    if direction_a is None or direction_b is None:
        return _fail("the curtain walls have no usable axis")
    cross = direction_a[0] * direction_b[1] - direction_a[1] * direction_b[0]
    if abs(cross) < 0.1:
        return _fail("the curtain walls need an angle for a mitre")
    bx, by = direction_a[0] + direction_b[0], direction_a[1] + direction_b[1]
    length = math.hypot(bx, by)
    bx, by = bx / length, by / length
    try:
        size, thickness = float(size), float(thickness)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.02 <= size <= 1.0:
        return _fail("the mitre size is between 2 cm and 1 m")
    if not 0.004 <= thickness <= 0.2:
        return _fail("the mitre thickness is between 4 mm and 20 cm")
    data_a = ifcopenshell.util.element.get_pset(a, WALL_PSET) or {}
    data_b = ifcopenshell.util.element.get_pset(b, WALL_PSET) or {}
    try:
        height = min(float(data_a.get("Height") or 3.0), float(data_b.get("Height") or 3.0))
        base = min(float(data_a.get("Base") or 0.0), float(data_b.get("Base") or 0.0))
    except (TypeError, ValueError):
        return _fail("the curtain walls have no usable height")
    material = (material or "").strip()
    made = {}

    def action():
        f = B._model
        plate = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate", name="Curtain mitre")
        representation = ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=size, height=height, thickness=thickness)
        ifcopenshell.api.geometry.assign_representation(f, product=plate, representation=representation)
        matrix = np.eye(4)
        matrix[:3, 0] = [bx, by, 0.0]
        matrix[:3, 1] = [-by, bx, 0.0]
        matrix[:3, 3] = [point[0] - bx * size / 2.0, point[1] - by * size / 2.0, base]
        ifcopenshell.api.geometry.edit_object_placement(f, product=plate, matrix=matrix, is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=[plate], relating_object=a)
        pset = ifcopenshell.api.pset.add_pset(f, product=plate, name=MITRE_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "WallA": a.GlobalId, "WallB": b.GlobalId, "Size": size, "Height": height,
            "Thickness": thickness, "X": point[0], "Y": point[1], "Base": base,
            "Material": material})
        if material:
            ifcopenshell.api.material.assign_material(
                f, products=[plate], material=materials.ensure(material, f))
        layers.assign_active(plate)
        renovation.stamp_new(plate)
        made["plate"] = plate
        return 1, [plate.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["plate"].GlobalId, "point": [point[0], point[1]],
                    "direction": [bx, by], "size": size, "height": height})


def curtain_mitres(wall_guid: str = "") -> str:
    """Every curtain mitre, or the mitres that touch one wall."""
    if B._model is None:
        return B._dump({"ok": True, "mitres": []})
    out = []
    for plate in B._model.by_type("IfcPlate") + B._model.by_type("IfcMember"):
        data = ifcopenshell.util.element.get_pset(plate, MITRE_PSET) or {}
        if not data:
            continue
        if wall_guid and wall_guid not in (data.get("WallA"), data.get("WallB")):
            continue
        out.append({"guid": plate.GlobalId, "walls": [data.get("WallA") or "", data.get("WallB") or ""],
                    "point": [data.get("X"), data.get("Y")], "size": data.get("Size"),
                    "height": data.get("Height"), "thickness": data.get("Thickness"),
                    "material": data.get("Material") or ""})
    return B._dump({"ok": True, "mitres": out})


def delete_mitre(guid: str) -> str:
    """Remove a curtain mitre. One undo step."""
    plate = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(plate, MITRE_PSET) if plate is not None else {}
    if not data:
        return _fail("not a curtain mitre")

    def action():
        A._remove_products([plate])
        return 1, [plate.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
