# SPDX-License-Identifier: GPL-3.0-or-later
"""Adaptive placement (W11.4): repeat a library object on points or along a curve.

Each point places one occurrence of the same type, so the repeats share geometry and parameters.
One undo step for the whole set. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

from . import app_bridge as B
from . import authoring as A


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def place_on_points(storey_guid: str, key: str, points_json: str, angle=0.0,
                    params_json: str = "") -> str:
    """One occurrence of a library object at each (x, y) or (x, y, z) point. One undo step.
    A three-value point lifts that occurrence to its z height."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        points = []
        for point in json.loads(points_json):
            if len(point) < 2:
                raise ValueError("a point needs x and y")
            z = float(point[2]) if len(point) > 2 and point[2] is not None else None
            points.append((float(point[0]), float(point[1]), z))
        angle = float(angle or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not points:
        return _fail("the placement needs at least one point")
    from . import console, library

    elevation = A._elevation(storey)
    guids, type_guid = [], ""
    try:
        with console.edit():
            for x, y, z in points:
                result = json.loads(library.place_object(storey_guid, key, params_json, x, y, angle))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the object")
                guid = result["guid"]
                if z is not None and abs(z - elevation) > 1e-9:
                    moved = json.loads(A.move_elements(json.dumps([guid]), 0, 0, z - elevation))
                    if not moved.get("ok"):
                        raise ValueError(moved.get("error") or "could not raise the object")
                guids.append(guid)
                type_guid = result.get("type") or type_guid
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": guids, "type": type_guid, "count": len(guids)})


def place_on_face(host_guid: str, key: str, x, y, z, nx, ny, nz, columns=3, rows=3,
                  angle=0.0, params_json: str = "") -> str:
    """One occurrence at each cell of a grid on a planar face of a host, horizontal or tilted.
    One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the divided face needs a host element")
    try:
        x, y, z, nx, ny, nz = (float(v) for v in (x, y, z, nx, ny, nz))
        columns, rows, angle = int(columns), int(rows), float(angle or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if abs(nz) < 0.2:
        return _fail("the divided face must face mostly up or down")
    if not 1 <= columns <= 50 or not 1 <= rows <= 50:
        return _fail("the grid needs 1 to 50 columns and rows")
    from . import paint as P

    face = P._face_polygon(host, (x, y, z), (nx, ny, nz))
    if face is None:
        return _fail("the picked point is not on a planar face")
    outline, x_axis, y_axis = face
    from shapely.geometry import Point, Polygon

    polygon = Polygon(outline)
    if not polygon.is_valid or polygon.area <= 1e-9:
        return _fail("the face has no area")
    minx, miny, maxx, maxy = polygon.bounds
    cells = []
    for column in range(columns):
        u = (minx + maxx) / 2.0 if columns == 1 else minx + (maxx - minx) * (column + 0.5) / columns
        for row in range(rows):
            v = (miny + maxy) / 2.0 if rows == 1 else miny + (maxy - miny) * (row + 0.5) / rows
            point = Point(u, v)
            if not (polygon.covers(point) or polygon.contains(point)):
                continue
            cells.append([x + u * x_axis[0] + v * y_axis[0],
                          y + u * x_axis[1] + v * y_axis[1],
                          z + u * x_axis[2] + v * y_axis[2]])
    if not cells:
        return _fail("no grid point falls on the face")
    storey = P._storey(host)
    if storey is None:
        return _fail("the host's level is unknown")
    placed = json.loads(place_on_points(storey.GlobalId, key, json.dumps(cells), angle, params_json))
    if not placed.get("ok"):
        return B._dump(placed)
    return B._dump({"ok": True, "guids": placed["guids"], "type": placed.get("type") or "",
                    "count": len(placed["guids"]), "columns": columns, "rows": rows})


def _surface_z(triangles, x, y):
    """The surface height above (x, y) on the upward triangles, or None."""
    for a, b, c in triangles:
        det = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
        if abs(det) < 1e-12:
            continue
        l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / det
        l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / det
        l3 = 1.0 - l1 - l2
        if min(l1, l2, l3) < -1e-9:
            continue
        return float(l1 * a[2] + l2 * b[2] + l3 * c[2])
    return None


def place_on_surface(host_guid: str, key: str, columns=3, rows=3, angle=0.0,
                     params_json: str = "") -> str:
    """One occurrence at each cell of a grid over the upward, possibly non-planar, surface of a
    host (a roof, a shell, a warped mesh). One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the divided surface needs a host element")
    try:
        columns, rows, angle = int(columns), int(rows), float(angle or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 1 <= columns <= 50 or not 1 <= rows <= 50:
        return _fail("the grid needs 1 to 50 columns and rows")
    import ifcopenshell.geom
    import numpy as np

    from . import paint as P

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    try:
        shape = ifcopenshell.geom.create_shape(settings, host)
        verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
        faces = np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
    except Exception as ex:
        return _fail(f"the host has no mesh: {ex}")
    triangles = []
    for tri in faces:
        a, b, c = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        normal = np.cross(b - a, c - a)
        length = float(np.linalg.norm(normal))
        if length < 1e-12 or normal[2] / length < 0.2:
            continue  # the upward surface only
        if abs((b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])) < 1e-12:
            continue  # vertical in plan: no point above it
        triangles.append((a, b, c))
    if not triangles:
        return _fail("the host has no upward surface")
    xs = [float(v[0]) for tri in triangles for v in tri]
    ys = [float(v[1]) for tri in triangles for v in tri]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    cells = []
    for column in range(columns):
        u = (minx + maxx) / 2.0 if columns == 1 else minx + (maxx - minx) * (column + 0.5) / columns
        for row in range(rows):
            v = (miny + maxy) / 2.0 if rows == 1 else miny + (maxy - miny) * (row + 0.5) / rows
            z = _surface_z(triangles, u, v)
            if z is not None:
                cells.append([u, v, z])
    if not cells:
        return _fail("no grid point falls on the surface")
    storey = P._storey(host)
    if storey is None:
        return _fail("the host's level is unknown")
    placed = json.loads(place_on_points(storey.GlobalId, key, json.dumps(cells), angle, params_json))
    if not placed.get("ok"):
        return B._dump(placed)
    return B._dump({"ok": True, "guids": placed["guids"], "type": placed.get("type") or "",
                    "count": len(placed["guids"]), "columns": columns, "rows": rows})


def place_on_curve(storey_guid: str, key: str, x1, y1, x2, y2, spacing=1.0, angle=0.0,
                   params_json: str = "") -> str:
    """One occurrence every `spacing` metres from (x1, y1) to (x2, y2), with both ends. One undo step."""
    try:
        x1, y1, x2, y2, spacing, angle = (float(v) for v in (x1, y1, x2, y2, spacing, angle or 0.0))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    length = math.dist((x1, y1), (x2, y2))
    if length < 1e-6:
        return _fail("the curve has no length")
    if not 0.05 <= spacing <= 100.0:
        return _fail("the spacing must be between 5 cm and 100 m")
    steps = int(length // spacing)
    distances = [index * spacing for index in range(steps + 1)]
    if length - distances[-1] > 1e-6:
        distances.append(length)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    points = [(x1 + ux * distance, y1 + uy * distance) for distance in distances]
    return place_on_points(storey_guid, key, json.dumps(points), angle, params_json)
