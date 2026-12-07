# SPDX-License-Identifier: GPL-3.0-or-later
"""Sketches on a plane (W16, first slice): a worksheet used as a free 2D drawing surface at a chosen
height, then converted to model elements.

A sketch is an ordinary worksheet (``KIMBIM_Worksheet.IsWorksheet``) with a ``KIMBIM_Sketch`` pset:
``IsSketch``, ``Plane`` (origin, x, y, normal, source) and ``Converted`` (the last conversion's
GlobalIds). Every 2D tool already works on a worksheet, so the user draws lines, polylines, arcs,
rectangles and fills exactly as in the worksheets they like.

Conversion is one undo step:
- walls: lines and polylines to straight walls, arcs to curved walls; consecutive segments are joined;
- slab or roof: closed polylines, rectangles, circles and fills to a slab or a flat roof.

This slice supports level and horizontal-face planes (normal 0,0,±1). Tilted and vertical faces
need a sketch view aligned to the plane; they are the next slice. The conversion target is a building
level; the sketch's height above it becomes the element offset (walls are moved up, slabs/roofs use
their offset).
"""
from __future__ import annotations

import json
import math

import ifcopenshell
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from . import app_bridge as B
from . import annotations as N
from . import authoring as A
from . import curved_walls
from . import drafting as D
from . import drawgen as G
from . import drawings
from . import roofs
from . import worksheets

SKETCH_PSET = "KIMBIM_Sketch"
TOL = 0.002  # metres: two wall ends that meet
MODES = ("walls", "slab", "roof")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def is_sketch(storey) -> bool:
    return bool(ifcopenshell.util.element.get_psets(storey).get(SKETCH_PSET, {}).get("IsSketch"))


def _sketch(guid: str):
    try:
        storey = B._model.by_guid(guid) if B._model is not None else None
    except (RuntimeError, AttributeError):
        return None
    return storey if storey is not None and storey.is_a("IfcBuildingStorey") and is_sketch(storey) else None


def _plane(storey) -> dict:
    data = ifcopenshell.util.element.get_psets(storey).get(SKETCH_PSET, {})
    try:
        return json.loads(data.get("Plane") or "{}")
    except ValueError:
        return {}


def _normal(value: str) -> tuple[float, float, float] | None:
    if not value:
        return 0.0, 0.0, 1.0
    try:
        nx, ny, nz = (float(v) for v in json.loads(value))
    except (TypeError, ValueError):
        return None
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length < 1e-9:
        return None
    return nx / length, ny / length, nz / length


def create_sketch(name: str, z, source: str = "level", normal: str = "") -> str:
    """A sketch worksheet at height ``z`` (metres above project zero). ``source`` is ``level`` or
    ``face``; a face must be horizontal in this slice. One undo step."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip()
    if not name:
        return _fail("a sketch needs a name")
    if any((s.Name or "") == name for s in B._model.by_type("IfcBuildingStorey")):
        return _fail(f"there is already a level, model, worksheet or sketch called {name}")
    try:
        height = float(z)
    except (TypeError, ValueError):
        return _fail("the sketch height must be a number")
    direction = _normal(normal)
    if direction is None:
        return _fail("bad plane normal")
    if abs(direction[2]) < 0.99:
        return _fail("only a horizontal face can be sketched in this slice")
    if source not in ("level", "face"):
        return _fail(f"unknown sketch source {source}")
    made = {}

    def action():
        storey = A._make_storey(name, height)
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=worksheets.PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"IsWorksheet": True})
        plane = {"origin": [0.0, 0.0, height], "x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0],
                 "normal": [0.0, 0.0, 1.0], "source": source}
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=SKETCH_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
            "IsSketch": True, "Plane": json.dumps(plane), "Converted": "[]", "Source": source})
        drawing = drawings._new(name, {"kind": "plan", "points": [], "look": [], "depth": None, "auto": True,
                                       "side": "", "storey": storey.GlobalId, "cut": G.PLAN_CUT,
                                       "worksheet": True},
                                bounds=[[-10.0, -10.0, height], [10.0, 10.0, height + 3.0]])
        made["guid"], made["drawing"] = storey.GlobalId, drawing.GlobalId
        return 1

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "drawing": made["drawing"],
                    "plane": {"origin": [0.0, 0.0, height], "source": source}})


def sketches() -> str:
    """Every sketch, newest name order, with its plane and the last conversion."""
    if B._model is None:
        return B._dump({"ok": True, "sketches": []})
    out = []
    for s in B._model.by_type("IfcBuildingStorey"):
        if not is_sketch(s):
            continue
        data = ifcopenshell.util.element.get_psets(s).get(SKETCH_PSET, {})
        try:
            converted = json.loads(data.get("Converted") or "[]")
        except ValueError:
            converted = []
        out.append({"guid": s.GlobalId, "name": s.Name or "", "plane": _plane(s), "converted": converted})
    out.sort(key=lambda s: s["name"].lower())
    return B._dump({"ok": True, "sketches": out})


def _annotations(storey) -> list:
    out = []
    for a in N.on_level(storey.GlobalId):
        data = N._read(a)
        if data is not None and data[0] in ("line", "polyline", "arc", "circle", "fill", "spline"):
            out.append((a, data[0], N.world_points(a), N.extra_of(a)))
    return out


def _loops(storey) -> list[dict]:
    out = []
    for a, kind, world, extra in _annotations(storey):
        if kind not in ("polyline", "circle", "fill", "spline"):
            continue
        poly = D.polygon_of(kind, world, extra)
        if poly is None or len(poly) < 3:
            continue
        out.append({"guid": a.GlobalId, "points": [[round(float(x), 6), round(float(y), 6)] for x, y in poly]})
    return out


def _chains(storey) -> list[list[dict]]:
    """Separate chains of straight and curved segments; a closed polyline ends where it began."""
    chains = []
    for a, kind, world, extra in _annotations(storey):
        if kind == "line" and len(world) >= 2:
            chains.append([{"kind": "line", "points": [world[0], world[1]], "guid": a.GlobalId}])
        elif kind == "polyline" and len(world) >= 2:
            chain = [{"kind": "line", "points": [p, q], "guid": a.GlobalId}
                     for p, q in zip(world, world[1:])]
            if extra.get("Closed"):
                chain.append({"kind": "line", "points": [world[-1], world[0]], "guid": a.GlobalId})
            chains.append(chain)
        elif kind == "arc" and len(world) >= 3:
            chains.append([{"kind": "arc", "points": list(world[:3]), "guid": a.GlobalId}])
    return chains


def _set_converted(storey, guids: list[str]) -> None:
    """Inside a step: remember what the last conversion made (and create the sketch pset if needed)."""
    data = ifcopenshell.util.element.get_psets(storey).get(SKETCH_PSET, {})
    pset = B._model.by_id(data["id"]) if data.get("id") else None
    if pset is None:
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=SKETCH_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"IsSketch": True})
    ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Converted": json.dumps(guids)})


def convert_sketch(sketch_guid: str, target_storey_guid: str, mode: str = "walls", height=3.0) -> str:
    """Convert the sketch's drawing to walls, a slab or a flat roof on a building level. One undo step."""
    if B._model is None:
        return _fail("no model open")
    sketch = _sketch(sketch_guid)
    if sketch is None:
        return _fail("not a sketch")
    target = A._by_guid(target_storey_guid)
    if target is None or not target.is_a("IfcBuildingStorey") or worksheets.is_worksheet(target) or A._is_model(target):
        return _fail("the conversion target must be a building level")
    if mode not in MODES:
        return _fail(f"unknown conversion {mode}")
    try:
        height = float(height)
    except (TypeError, ValueError):
        return _fail("the wall height must be a number")
    if height <= 0:
        return _fail("the wall height must be positive")
    z = float(_plane(sketch).get("origin", [0, 0, 0])[2])
    offset = z - A._elevation(target)
    created = []
    if mode == "walls":
        wall_types = A._layered_wall_types()
        if not wall_types:
            A.wall_types()
            wall_types = A._layered_wall_types()
        if not wall_types:
            return _fail("the project has no wall type")
        wall_type = wall_types[0]
        chains = _chains(sketch)
        if not chains:
            return _fail("draw a line, polyline or arc on the sketch first")
    else:
        loops = _loops(sketch)
        if not loops:
            return _fail("draw a closed polyline, rectangle, circle or fill on the sketch first")
        if mode == "slab":
            slab_types = A._layered_types("IfcSlabType")
            if not slab_types:
                A.slab_types()
                slab_types = A._layered_types("IfcSlabType")
            if not slab_types:
                return _fail("the project has no slab type")
    try:
        from . import console  # lazy: console imports app_bridge, which imports this module

        with console.edit():
            if mode == "walls":
                for chain in chains:
                    previous = ""
                    previous_end = None
                    first = ""
                    for i, segment in enumerate(chain):
                        points = segment["points"]
                        closed = bool(chain) and i == len(chain) - 1 and first and \
                            math.dist(points[-1], chain[0]["points"][0]) < TOL
                        join_end = first if closed else ""
                        if segment["kind"] == "arc":
                            r = json.loads(curved_walls.create_curved_wall(
                                target.GlobalId, wall_type.GlobalId, *points[0], *points[1], *points[2], height))
                        else:
                            join_start = previous if previous and previous_end is not None and \
                                math.dist(previous_end, points[0]) < TOL else ""
                            r = json.loads(A.create_wall(
                                target.GlobalId, wall_type.GlobalId, *points[0], *points[1], height,
                                join_start, join_end))
                        if not r.get("ok"):
                            raise ValueError(r.get("error") or "could not create a wall")
                        guid = r["guid"]
                        if not first:
                            first = guid
                        created.append(guid)
                        previous, previous_end = guid, points[-1]
                if offset:
                    _raise(created, offset)
            elif mode == "slab":
                for item in loops:
                    r = json.loads(A.create_slab(target.GlobalId, slab_types[0].GlobalId,
                                                 json.dumps(item["points"]), offset))
                    if not r.get("ok"):
                        raise ValueError(r.get("error") or "could not create a slab")
                    created.append(r["guid"])
            else:
                for item in loops:
                    r = json.loads(roofs.create_roof(target.GlobalId, json.dumps(item["points"]),
                                                    "flat", 0, 0.2, offset))
                    if not r.get("ok"):
                        raise ValueError(r.get("error") or "could not create a roof")
                    created.append(r["guid"])
            _set_converted(sketch, created)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "created": created, "count": len(created), "mode": mode,
                    "offset": round(offset, 6), "sketch": sketch.GlobalId})


def _raise(guids: list[str], dz: float) -> None:
    """Inside a step: move created walls up/down by the sketch's height above the target level."""
    for guid in guids:
        wall = B._model.by_guid(guid)
        matrix = ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement)
        matrix[2, 3] += dz
        ifcopenshell.api.geometry.edit_object_placement(B._model, product=wall, matrix=matrix, is_si=True)


def delete_sketch(guid: str) -> str:
    """A sketch, its drawing and everything drawn on it (the converted model elements stay)."""
    sketch = _sketch(guid)
    if sketch is None:
        return _fail("not a sketch")
    return worksheets.delete_worksheet(guid)
