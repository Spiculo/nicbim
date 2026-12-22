# SPDX-License-Identifier: GPL-3.0-or-later
"""Elements from picked faces (W16.4): a vertical face becomes a wall along its base, a horizontal
face becomes a slab or a flat roof.

The face is the set of mesh triangles on the picked plane (the same extraction as painted faces).
The new element goes on the host's level and keeps the face's height or outline. One undo step.

Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import math

import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A
from . import paint as P
from . import roofs
from . import sketch

WALL = "wall"
SLAB = "slab"
ROOF = "roof"
KINDS = (WALL, SLAB, ROOF)


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _world_outline(element, point, normal) -> list | None:
    face = P._face_polygon(element, point, normal)
    if face is None:
        return None
    outline, x_axis, y_axis = face
    origin = [float(v) for v in point]
    return [[origin[0] + u * x_axis[0] + v * y_axis[0],
             origin[1] + u * x_axis[1] + v * y_axis[1],
             origin[2] + u * x_axis[2] + v * y_axis[2]] for u, v in outline]


def _wall_type(host):
    wall_types = A._layered_wall_types()
    if not wall_types:
        A.wall_types()
        wall_types = A._layered_wall_types()
    if not wall_types:
        return None
    host_type = ifcopenshell.util.element.get_type(host)
    if host_type is not None and host_type.is_a("IfcWallType") and A._layer_set(host_type) is not None:
        return host_type
    return wall_types[0]


def _slab_type():
    slab_types = A._layered_types("IfcSlabType")
    if not slab_types:
        A.slab_types()
        slab_types = A._layered_types("IfcSlabType")
    return slab_types[0] if slab_types else None


def wall_from_face(guid: str, x, y, z, nx, ny, nz) -> str:
    """A wall along the base of a picked vertical face, with the face's height. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the picked face is not on a building element")
    try:
        point = (float(x), float(y), float(z))
        normal = (float(nx), float(ny), float(nz))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if abs(normal[2]) >= 0.5:
        return _fail("a wall needs a vertical face")
    outline = _world_outline(host, point, normal)
    if outline is None or len(outline) < 3:
        return _fail("the picked point is not on a planar face")
    zmin = min(p[2] for p in outline)
    edges = []
    for i, a in enumerate(outline):
        b = outline[(i + 1) % len(outline)]
        if abs(a[2] - zmin) < 1e-3 and abs(b[2] - zmin) < 1e-3:
            edges.append((math.dist(a[:2], b[:2]), a, b))
    if not edges:
        return _fail("the face has no horizontal base")
    length, a, b = max(edges, key=lambda e: e[0])
    if length < 0.05:
        return _fail("the face's base is too short for a wall")
    height = max(p[2] for p in outline) - zmin
    if height < 0.05:
        return _fail("the face has no height")
    storey = P._storey(host)
    if storey is None:
        return _fail("the element's level is unknown")
    wall_type = _wall_type(host)
    if wall_type is None:
        return _fail("the project has no wall type")
    from . import console

    made = {}
    try:
        with console.edit():
            r = json.loads(A.create_wall(storey.GlobalId, wall_type.GlobalId, a[0], a[1], b[0], b[1], height))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the wall")
            made["guid"] = r["guid"]
            offset = zmin - A._elevation(storey)
            if abs(offset) > 1e-9:
                sketch._raise([made["guid"]], offset)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "length": round(length, 3),
                    "height": round(height, 3)})


def curtain_from_face(guid: str, x, y, z, nx, ny, nz, spacing=1.5, panel_thickness=0.04) -> str:
    """A curtain wall along the base of a picked vertical face, with the face's height. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the picked face is not on a building element")
    try:
        point = (float(x), float(y), float(z))
        normal = (float(nx), float(ny), float(nz))
        spacing, panel_thickness = float(spacing), float(panel_thickness)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if abs(normal[2]) >= 0.5:
        return _fail("a curtain wall needs a vertical face")
    outline = _world_outline(host, point, normal)
    if outline is None or len(outline) < 3:
        return _fail("the picked point is not on a planar face")
    zmin = min(p[2] for p in outline)
    edges = []
    for i, a in enumerate(outline):
        b = outline[(i + 1) % len(outline)]
        if abs(a[2] - zmin) < 1e-3 and abs(b[2] - zmin) < 1e-3:
            edges.append((math.dist(a[:2], b[:2]), a, b))
    if not edges:
        return _fail("the face has no horizontal base")
    length, a, b = max(edges, key=lambda e: e[0])
    if length < 0.05:
        return _fail("the face's base is too short for a curtain wall")
    height = max(p[2] for p in outline) - zmin
    if height < 0.05:
        return _fail("the face has no height")
    storey = P._storey(host)
    if storey is None:
        return _fail("the element's level is unknown")
    if abs(zmin - A._elevation(storey)) > 0.01:
        return _fail("the face's base is not on its level")
    from . import console

    made = {}
    try:
        with console.edit():
            r = json.loads(A.create_curtain_wall(storey.GlobalId, a[0], a[1], b[0], b[1],
                                                 height, spacing, panel_thickness))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the curtain wall")
            made["guid"] = r["guid"]
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "length": round(length, 3),
                    "height": round(height, 3)})


def slab_from_face(guid: str, x, y, z, nx, ny, nz, kind: str = SLAB) -> str:
    """A slab or flat roof from a picked horizontal face. One undo step."""
    if B._model is None:
        return _fail("no model open")
    if kind not in (SLAB, ROOF):
        return _fail("the face makes a slab or a roof")
    host = A._by_guid(guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the picked face is not on a building element")
    try:
        point = (float(x), float(y), float(z))
        normal = (float(nx), float(ny), float(nz))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if abs(normal[2]) < 0.9:
        return _fail("a slab or roof needs a horizontal face")
    outline = _world_outline(host, point, normal)
    if outline is None or len(outline) < 3:
        return _fail("the picked point is not on a planar face")
    storey = P._storey(host)
    if storey is None:
        return _fail("the element's level is unknown")
    offset = point[2] - A._elevation(storey)
    points = [[round(p[0], 6), round(p[1], 6)] for p in outline]
    from . import console

    made = {}
    try:
        with console.edit():
            if kind == SLAB:
                slab_type = _slab_type()
                if slab_type is None:
                    raise ValueError("the project has no slab type")
                r = json.loads(A.create_slab(storey.GlobalId, slab_type.GlobalId, json.dumps(points), offset))
            else:
                r = json.loads(roofs.create_roof(storey.GlobalId, json.dumps(points), "flat", 0, 0.2, offset))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the element")
            made["guid"] = r["guid"]
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    area = abs(sum(points[i][0] * points[(i + 1) % len(points)][1]
                   - points[(i + 1) % len(points)][0] * points[i][1] for i in range(len(points)))) / 2
    return B._dump({"ok": True, "guid": made["guid"], "kind": kind, "area": round(area, 3)})
