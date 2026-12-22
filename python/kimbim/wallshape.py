# SPDX-License-Identifier: GPL-3.0-or-later
"""Change a placed wall's shape (W16.5, first part): straight to curved and back, with a radius.

A wall keeps its type, height, reference line, layer, renovation status, group and property sets.
Walls with doors or windows are refused for now: moving their openings onto a new arc is a separate
step. The change is one undo step; joins to the neighbouring walls are rebuilt.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.attribute
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import configure
from . import curved_walls
from . import layers
from . import renovation

TOL = 0.002


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _snapshot(wall) -> dict:
    layer = layers.element_layer(wall)
    return {
        "type": ifcopenshell.util.element.get_type(wall),
        "storey": ifcopenshell.util.element.get_container(wall),
        "height": A._wall_height(wall) or 3.0,
        "reference": configure.reference_of(wall),
        "psets": ifcopenshell.util.element.get_psets(wall),
        "attrs": {name: getattr(wall, name, None)
                  for name in ("Name", "Tag", "Description", "ObjectType", "PredefinedType")},
        "layer": layer.Name if layer is not None else "",
        "status": renovation.status_of(wall),
        "openings": bool(wall.HasOpenings),
    }


def _pset(product, name: str):
    data = ifcopenshell.util.element.get_psets(product).get(name)
    if data and data.get("id"):
        return B._model.by_id(data["id"])
    return ifcopenshell.api.pset.add_pset(B._model, product=product, name=name)


def _restore(new, snap: dict) -> None:
    f = B._model
    attrs = {k: v for k, v in snap["attrs"].items() if v is not None}
    if attrs:
        ifcopenshell.api.attribute.edit_attributes(f, product=new, attributes=attrs)
    for name, values in snap["psets"].items():
        if name == "KIMBIM_Wall":
            continue  # the new wall's own arc/height pset
        props = {k: v for k, v in values.items() if k != "id"}
        pset = _pset(new, name)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
    old_wall = snap["psets"].get("KIMBIM_Wall", {})
    extra = {k: old_wall[k] for k in ("TopLink", "TopOffset", "Profile") if k in old_wall}
    if extra:
        pset = _pset(new, "KIMBIM_Wall")
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=extra)
    if snap["layer"]:
        if not json.loads(layers.assign_layer(json.dumps([new.GlobalId]), snap["layer"])).get("ok"):
            layers.create_layer(snap["layer"])
            layers.assign_layer(json.dumps([new.GlobalId]), snap["layer"])
    if snap["status"] != "new":
        renovation.set_status(json.dumps([new.GlobalId]), snap["status"])


def _joins(wall, p1, p2) -> tuple[str, str]:
    out = ["", ""]
    for rel in list(getattr(wall, "ConnectedTo", ()) or ()) + list(getattr(wall, "ConnectedFrom", ()) or ()):
        if not rel.is_a("IfcRelConnectsPathElements"):
            continue
        other = rel.RelatedElement if rel.RelatingElement == wall else rel.RelatingElement
        if other is None or not other.is_a("IfcWall"):
            continue
        ends = curved_walls.ends_world(other) if curved_walls.is_curved(other) else A._axis_world(other)
        if not ends:
            continue
        for i, point in enumerate((p1, p2)):
            if min(math.dist(point, tuple(end)) for end in ends) < TOL:
                out[i] = other.GlobalId
    return out[0], out[1]


def _check(wall) -> str | None:
    if wall is None or not wall.is_a("IfcWall"):
        return "that is not a wall"
    if wall.HasOpenings:
        return "a wall with doors or windows cannot change shape yet; remove them first"
    snap = _snapshot(wall)
    if snap["type"] is None:
        return "the wall has no type"
    if snap["storey"] is None or not snap["storey"].is_a("IfcBuildingStorey"):
        return "the wall is not on a level"
    return None


def _join(new, joins, points) -> None:
    """Inside a step: join a new curved wall to the neighbours its old wall had at these points."""
    for guid, point in zip(joins, points):
        if not guid:
            continue
        try:
            other = B._model.by_guid(guid)
        except RuntimeError:
            continue
        if other is None or not other.is_a("IfcWall"):
            continue
        joined = False
        if not curved_walls.is_curved(other):
            joined = curved_walls.join_to_curved(other, new, np.asarray(point, dtype=float))
        if not joined:
            ifcopenshell.api.geometry.connect_wall(
                B._model, wall1=new, wall2=other, is_atpath=not A._is_at_end(point, other))
        if curved_walls.is_curved(other):
            curved_walls.rebuild(other)
        else:
            A._regenerate(B._model, other, length=A._wall_length(other), height=A._wall_height(other))
    curved_walls.rebuild(new)


def curve_wall(wall_guid: str, radius, side: str = "left") -> str:
    """Curve a straight wall by a radius (metres); side is left or right of the drawn line. One step."""
    if B._model is None:
        return _fail("no model open")
    wall = A._by_guid(wall_guid)
    if (err := _check(wall)) is not None:
        return _fail(err)
    if curved_walls.is_curved(wall):
        return _fail("the wall is already curved")
    axis = A._axis_world(wall)
    if axis is None:
        return _fail("the wall has no axis")
    p1, p2 = axis
    length = math.dist(p1, p2)
    if length < 1e-6:
        return _fail("the wall has no length")
    try:
        radius = float(radius)
    except (TypeError, ValueError):
        return _fail("the radius must be a number")
    if side not in ("left", "right"):
        return _fail("the side must be left or right")
    if radius <= length / 2 + 1e-6:
        return _fail(f"the radius must be more than half the wall ({length / 2:.2f} m)")
    sagitta = radius - math.sqrt(radius * radius - (length / 2) ** 2)
    if sagitta < 1e-4:
        return _fail("the radius is too large to show a curve")
    nx, ny = -(p2[1] - p1[1]) / length, (p2[0] - p1[0]) / length
    if side == "right":
        nx, ny = -nx, -ny
    mid = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
    through = (mid[0] + nx * sagitta, mid[1] + ny * sagitta)
    snap = _snapshot(wall)
    join_start, join_end = _joins(wall, p1, p2)
    try:
        from . import console  # lazy: console imports app_bridge, which imports this module

        with console.edit():
            ifcopenshell.api.root.remove_product(B._model, product=wall)
            r = json.loads(curved_walls.create_curved_wall(
                snap["storey"].GlobalId, snap["type"].GlobalId, *p1, *through, *p2,
                snap["height"], snap["reference"]))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the curved wall")
            new = B._model.by_guid(r["guid"])
            _restore(new, snap)
            _join(new, (join_start, join_end), (p1, p2))
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": new.GlobalId, "radius": radius,
                    "sagitta": round(sagitta, 6), "side": side})


def straighten_wall(wall_guid: str) -> str:
    """Replace a curved wall with the straight wall between its ends, keeping its settings. One step."""
    if B._model is None:
        return _fail("no model open")
    wall = A._by_guid(wall_guid)
    if (err := _check(wall)) is not None:
        return _fail(err)
    if not curved_walls.is_curved(wall):
        return _fail("the wall is already straight")
    ends = curved_walls.ends_world(wall)
    if len(ends) < 2:
        return _fail("the curved wall has no ends")
    p1, p2 = tuple(float(v) for v in ends[0]), tuple(float(v) for v in ends[1])
    snap = _snapshot(wall)
    join_start, join_end = _joins(wall, p1, p2)
    try:
        from . import console

        with console.edit():
            ifcopenshell.api.root.remove_product(B._model, product=wall)
            r = json.loads(A.create_wall(
                snap["storey"].GlobalId, snap["type"].GlobalId, *p1, *p2, snap["height"],
                join_start, join_end, snap["reference"]))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the straight wall")
            new = B._model.by_guid(r["guid"])
            _restore(new, snap)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": new.GlobalId, "length": round(math.dist(p1, p2), 6)})
