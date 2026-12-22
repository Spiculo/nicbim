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
import re

import ifcopenshell
import ifcopenshell.api.feature
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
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
from . import layers
from . import renovation
from . import roofs
from . import settings
from . import worksheets

SKETCH_PSET = "KIMBIM_Sketch"
PLANES = "work_planes"
TOL = 0.002  # metres: two wall ends that meet
MODES = ("walls", "slab", "roof", "opening", "ceiling")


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


def _basis(normal):
    """An orthonormal x, y for a plane with this normal. A level keeps world X/Y; a face takes
    horizontal X across it and Y up."""
    nx, ny, nz = normal
    if abs(nz) > 0.99:
        return (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)
    # x = a horizontal line across the face, y = up the face
    x = (ny, -nx, 0.0)
    length = math.hypot(*x)
    x = (x[0] / length, x[1] / length, 0.0)
    y = (x[1] * nz - x[2] * ny, x[2] * nx - x[0] * nz, x[0] * ny - x[1] * nx)
    return x, y, (nx, ny, nz)


def _origin(value: str, height: float):
    if not value:
        return (0.0, 0.0, height)
    try:
        x, y, z = (float(v) for v in json.loads(value))
    except (TypeError, ValueError):
        return None
    return (x, y, z)


def _vector(value: str):
    if not value:
        return None
    try:
        x, y, z = (float(v) for v in json.loads(value))
    except (TypeError, ValueError):
        return None
    return (x, y, z)


def create_sketch(name: str, z, source: str = "level", normal: str = "", origin: str = "",
                  host: str = "", x_axis: str = "", y_axis: str = "", plane_id: str = "",
                  plane_name: str = "") -> str:
    """A sketch worksheet on a level, a picked plane or a named work plane. ``z`` is the level height;
    ``origin``/``normal`` describe a face; ``x_axis``/``y_axis`` keep a named plane's frame. One step."""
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
    if source not in ("level", "face", "named"):
        return _fail(f"unknown sketch source {source}")
    if source == "named":
        saved = (settings.current().get(PLANES) or {}).get(plane_id)
        if not isinstance(saved, dict):
            return _fail("unknown work plane")
        origin = json.dumps(saved.get("origin") or [0.0, 0.0, height])
        normal = json.dumps(saved.get("normal") or [0.0, 0.0, 1.0])
        x_axis = json.dumps(saved.get("x") or [])
        y_axis = json.dumps(saved.get("y") or [])
        plane_name = saved.get("name") or plane_name
        direction = _normal(normal)
        if direction is None:
            return _fail("the work plane's normal is bad")
    host_element = None
    if host:
        host_element = A._by_guid(host)
        if host_element is None or not host_element.is_a("IfcElement") or host_element.is_a("IfcOpeningElement"):
            return _fail("the sketch host is not a building element")
    point = _origin(origin, height)
    if point is None:
        return _fail("bad plane origin")
    if origin:
        height = point[2]
    basis_x, basis_y, normal_axis = _basis(direction)
    frame_x = _vector(x_axis) or basis_x
    frame_y = _vector(y_axis) or basis_y
    x_axis, y_axis = frame_x, frame_y
    made = {}

    def action():
        storey = A._make_storey(name, height)
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=worksheets.PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"IsWorksheet": True})
        plane = {"origin": list(point), "x": list(x_axis), "y": list(y_axis),
                 "normal": list(normal_axis), "source": source, "host": host,
                 "id": plane_id, "name": plane_name}
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=SKETCH_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
            "IsSketch": True, "Plane": json.dumps(plane), "Converted": "[]", "Source": source,
            "Host": host or None})
        drawing = drawings._new(name, {"kind": "plan", "points": [], "look": [], "depth": None, "auto": True,
                                       "side": "", "storey": storey.GlobalId, "cut": G.PLAN_CUT,
                                       "worksheet": True},
                                bounds=[[point[0] - 10.0, point[1] - 10.0, height],
                                        [point[0] + 10.0, point[1] + 10.0, height + 3.0]])
        made["guid"], made["drawing"] = storey.GlobalId, drawing.GlobalId
        return 1

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "drawing": made["drawing"],
                    "plane": {"origin": list(point), "x": list(x_axis), "y": list(y_axis),
                              "normal": list(normal_axis), "source": source, "host": host,
                              "id": plane_id, "name": plane_name}})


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
        out.append({"guid": s.GlobalId, "name": s.Name or "", "plane": _plane(s), "converted": converted,
                    "host": _plane(s).get("host") or ""})
    out.sort(key=lambda s: s["name"].lower())
    return B._dump({"ok": True, "sketches": out})


def work_planes() -> str:
    """Every named work plane, by name: a saved origin and frame for sketches and reference geometry."""
    planes = settings.current().get(PLANES) or {}
    out = [{"id": pid, **plane} for pid, plane in planes.items()]
    out.sort(key=lambda p: str(p.get("name", "")).lower())
    return B._dump({"ok": True, "work_planes": out})


def save_work_plane(name: str, origin_json: str = "", normal_json: str = "", x_json: str = "",
                    y_json: str = "", plane_id: str = "") -> str:
    """Save a named work plane from an origin and normal, or from a picked face. One undo step."""
    name = (name or "").strip()
    if not name:
        return _fail("a work plane needs a name")
    origin = _vector(origin_json) if origin_json else (0.0, 0.0, 0.0)
    normal = _normal(normal_json)
    if origin is None:
        return _fail("bad plane origin")
    if normal is None:
        return _fail("bad plane normal")
    basis_x, basis_y, normal = _basis(normal)
    x = _vector(x_json) or basis_x
    y = _vector(y_json) or basis_y
    for vector in (x, y):
        if math.sqrt(sum(v * v for v in vector)) < 1e-9:
            return _fail("bad plane axis")
    pid = plane_id or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "plane"
    planes = dict(settings.current().get(PLANES) or {})
    base, n = pid, 2
    while pid in planes and planes[pid].get("name") != name:
        pid = f"{base}-{n}"
        n += 1
    planes[pid] = {"name": name, "origin": list(origin), "x": list(x), "y": list(y),
                   "normal": list(normal)}
    result = json.loads(settings.set_project_settings(json.dumps({PLANES: planes})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not save the work plane")
    return B._dump({**result, "id": pid, "plane": planes[pid]})


def grid_work_plane(storey_guid: str, axis_tag: str, name: str = "") -> str:
    """Save a vertical work plane along a grid axis. One undo step."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    tag = str(axis_tag or "").strip()
    if not tag:
        return _fail("choose a grid axis")
    line = next((l for l in A._grid_lines(storey) if str(l.get("tag") or "") == tag), None)
    if line is None:
        return _fail(f"the level has no grid axis {tag}")
    x1, y1, x2, y2 = (float(line[k]) for k in ("x1", "y1", "x2", "y2"))
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 1e-9:
        return _fail("the grid axis has no length")
    dx, dy = (x2 - x1) / length, (y2 - y1) / length
    origin = (x1, y1, A._elevation(storey))
    x_axis = (dx, dy, 0.0)
    y_axis = (0.0, 0.0, 1.0)
    normal = (dy, -dx, 0.0)
    return save_work_plane(name or f"Grid {tag}", json.dumps(origin), json.dumps(normal),
                           json.dumps(x_axis), json.dumps(y_axis))


def delete_work_plane(plane_id: str) -> str:
    """Remove a named work plane. Sketches already made on it keep their own frame."""
    planes = dict(settings.current().get(PLANES) or {})
    if plane_id not in planes:
        return _fail("unknown work plane")
    del planes[plane_id]
    result = json.loads(settings.set_project_settings(json.dumps({PLANES: planes})))
    if not result.get("ok"):
        return _fail(result.get("error") or "could not delete the work plane")
    return B._dump(result)


def _element_plan_outlines(element) -> list:
    """World plan outlines of an element: [("line"|"polyline", points)]."""
    from . import editing

    if element.is_a("IfcWall"):
        axis = A._axis_world(element)
        return [("line", [list(axis[0]), list(axis[1])])] if axis else []
    if element.is_a("IfcSlab") or element.is_a("IfcRoof") or element.is_a("IfcCovering"):
        outline = editing._slab_outline_world(element)
        return [("polyline", outline)] if len(outline) >= 3 else []
    try:
        import ifcopenshell.geom

        shape = ifcopenshell.geom.create_shape(B._mesh_settings(), element)
        verts = shape.geometry.verts
    except Exception:
        return []
    if len(verts) < 9:
        return []
    xs, ys = verts[0::3], verts[1::3]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    if x1 - x0 < 1e-6 or y1 - y0 < 1e-6:
        return []
    return [("polyline", [[x0, y0], [x1, y0], [x1, y1], [x0, y1]])]


def _pick_xy(plane, point):
    """A world point in the coordinate a sketch annotation stores: world x/y on a level or a
    horizontal sketch, plane u/v on a tilted or vertical sketch."""
    normal = plane.get("normal") or [0.0, 0.0, 1.0]
    if abs(float(normal[2])) >= 0.99:
        return [float(point[0]), float(point[1])]
    origin = plane.get("origin") or [0.0, 0.0, 0.0]
    x = plane.get("x") or [1.0, 0.0, 0.0]
    y = plane.get("y") or [0.0, 1.0, 0.0]
    d = [float(point[i]) - float(origin[i]) for i in range(3)]
    return [sum(d[i] * float(x[i]) for i in range(3)),
            sum(d[i] * float(y[i]) for i in range(3))]


def pick_lines(sketch_guid: str, guids_json: str) -> str:
    """Trace selected elements' plan edges onto the sketch as lines: a wall's axis, a slab/roof/
    ceiling outline, another element's footprint. One undo step."""
    sketch = _sketch(sketch_guid)
    if sketch is None:
        return _fail("not a sketch")
    try:
        guids = json.loads(guids_json)
        if not isinstance(guids, list):
            raise ValueError
    except (TypeError, ValueError):
        return _fail("bad element list")
    plane = _plane(sketch)
    if not plane:
        return _fail("the sketch has no plane")
    shapes = []
    for guid in guids:
        element = A._by_guid(str(guid))
        if element is None or not element.is_a("IfcElement") or element.is_a("IfcOpeningElement"):
            continue
        for kind, points in _element_plan_outlines(element):
            local = [_pick_xy(plane, p) for p in points]
            if len(local) >= 2:
                shapes.append((kind, local))
    if not shapes:
        return _fail("select walls, slabs, roofs or other elements with a plan outline first")
    made = []
    from . import console

    with console.edit():
        for kind, points in shapes:
            options = {"closed": True} if kind == "polyline" else {}
            r = json.loads(D.add_drafting(sketch.GlobalId, kind, json.dumps(points), json.dumps(options)))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not add the line")
            made.append(r["guid"])
    return B._dump({"ok": True, "count": len(made), "created": made})


def _annotation_points(a):
    """Plane coordinates for a tilted/vertical sketch; world x/y for a level or worksheet."""
    storey = ifcopenshell.util.element.get_container(a)
    if storey is not None and N._sketch_plane(storey) is not None:
        data = N._read(a)
        return [list(p) for p in data[2]] if data is not None else []
    return N.world_points(a)


def _annotations_from(elements) -> list:
    out = []
    for a in elements:
        if not a.is_a("IfcAnnotation"):
            continue
        data = N._read(a)
        if data is not None and data[0] in ("line", "polyline", "arc", "circle", "fill", "spline"):
            out.append((a, data[0], _annotation_points(a), N.extra_of(a)))
    return out


def _annotations(storey) -> list:
    return _annotations_from(N.on_level(storey.GlobalId))


def _loops_from(annotations) -> list[dict]:
    out = []
    for a, kind, world, extra in annotations:
        if kind not in ("polyline", "circle", "fill", "spline"):
            continue
        poly = D.polygon_of(kind, world, extra)
        if poly is None or len(poly) < 3:
            continue
        out.append({"guid": a.GlobalId, "points": [[round(float(x), 6), round(float(y), 6)] for x, y in poly]})
    return out


def _chains_from(annotations) -> list[list[dict]]:
    """Separate chains of straight and curved segments; a closed polyline ends where it began."""
    chains = []
    for a, kind, world, extra in annotations:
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


def _set_converted(storey, guids: list[str], mode: str = "", target=None, height: float = 0.0) -> None:
    """Inside a step: remember what the last conversion made and how, so an edit can re-run it."""
    data = ifcopenshell.util.element.get_psets(storey).get(SKETCH_PSET, {})
    pset = B._model.by_id(data["id"]) if data.get("id") else None
    if pset is None:
        pset = ifcopenshell.api.pset.add_pset(B._model, product=storey, name=SKETCH_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"IsSketch": True})
    properties = {"Converted": json.dumps(guids)}
    if mode:
        properties.update({"Mode": mode, "Target": target.GlobalId if target is not None else "",
                           "Height": float(height)})
    ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties=properties)


def _panel(target, points, plane):
    """Inside a step: a slab panel on a tilted/vertical plane (profile in the plane, normal thickness)."""
    f = B._model
    slab = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSlab", name="Panel")
    try:
        slab.PredefinedType = "USERDEFINED"
    except (AttributeError, TypeError):
        pass
    slab.ObjectType = "PANEL"
    matrix = np.eye(4)
    matrix[:3, 0] = plane.get("x") or [1.0, 0.0, 0.0]
    matrix[:3, 1] = plane.get("y") or [0.0, 1.0, 0.0]
    matrix[:3, 2] = plane.get("normal") or [0.0, 0.0, 1.0]
    matrix[:3, 3] = plane.get("origin") or [0.0, 0.0, 0.0]
    ifcopenshell.api.geometry.edit_object_placement(f, product=slab, matrix=matrix, is_si=True)
    representation = ifcopenshell.api.geometry.add_slab_representation(
        f, context=A._body_context(), depth=0.2, polyline=points)
    ifcopenshell.api.geometry.assign_representation(f, product=slab, representation=representation)
    ifcopenshell.api.spatial.assign_container(f, products=[slab], relating_structure=target)
    layers.assign_active(slab)
    renovation.stamp_new(slab)
    return slab


def _opening(host, points, plane):
    """Inside a step: an opening through `host` from a closed loop on the plane."""
    f = B._model
    opening = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement", name="Sketch opening")
    ifcopenshell.api.feature.add_feature(f, feature=opening, element=host)
    matrix = np.eye(4)
    matrix[:3, 0] = plane.get("x") or [1.0, 0.0, 0.0]
    matrix[:3, 1] = plane.get("y") or [0.0, 1.0, 0.0]
    matrix[:3, 2] = plane.get("normal") or [0.0, 0.0, 1.0]
    origin = plane.get("origin") or [0.0, 0.0, 0.0]
    normal = plane.get("normal") or [0.0, 0.0, 1.0]
    matrix[:3, 3] = [origin[i] - normal[i] * 2.0 for i in range(3)]
    ifcopenshell.api.geometry.edit_object_placement(f, product=opening, matrix=matrix, is_si=True)
    representation = ifcopenshell.api.geometry.add_slab_representation(
        f, context=A._body_context(), depth=4.0, polyline=points)
    ifcopenshell.api.geometry.assign_representation(f, product=opening, representation=representation)
    return opening


def _ceiling(target, points, offset):
    """Inside a step: a ceiling over a closed loop, underside at the sketch height."""
    r = json.loads(A.create_ceiling(target.GlobalId, json.dumps(points), 0.2, offset))
    if not r.get("ok"):
        raise ValueError(r.get("error") or "could not create the ceiling")
    return B._model.by_guid(r["guid"])


def _convert(annotations, target, mode: str, height: float, offset: float, sketch=None,
             plane=None, host=None) -> list[str]:
    """Inside one undo step: build the walls, slab, roof or face panel from the annotations."""
    created: list[str] = []
    normal = (plane or {}).get("normal") or [0.0, 0.0, 1.0]
    face = plane if plane is not None and abs(float(normal[2])) < 0.99 else None
    if face is not None:
        if mode == "walls":
            raise ValueError("walls need a horizontal plane; use slab or roof for a panel on a face")
        if mode == "ceiling":
            raise ValueError("a ceiling needs a horizontal plane")
        loops = _loops_from(annotations)
        if not loops:
            raise ValueError("draw a closed polyline, rectangle, circle or fill first")
        from . import console  # lazy: console imports app_bridge, which imports this module

        with console.edit():
            if mode == "opening":
                if not host:
                    raise ValueError("select the wall or slab before sketching the opening")
                element = A._by_guid(host)
                if element is None or not element.is_a("IfcElement"):
                    raise ValueError("the sketch's host element is gone")
                for item in loops:
                    created.append(_opening(element, item["points"], face).GlobalId)
            else:
                for item in loops:
                    created.append(_panel(target, item["points"], face).GlobalId)
            if sketch is not None:
                _set_converted(sketch, created, mode, target, height)
        return created
    if mode in ("ceiling", "opening"):
        loops = _loops_from(annotations)
        if not loops:
            raise ValueError("draw a closed polyline, rectangle, circle or fill first")
        if mode == "opening" and not host:
            raise ValueError("select the wall or slab before sketching the opening")
        element = A._by_guid(host) if host else None
        if mode == "opening" and (element is None or not element.is_a("IfcElement")):
            raise ValueError("the sketch's host element is gone")
        plane = {"origin": [0.0, 0.0, A._elevation(target) + offset], "x": [1.0, 0.0, 0.0],
                 "y": [0.0, 1.0, 0.0], "normal": [0.0, 0.0, 1.0]}
        from . import console

        with console.edit():
            for item in loops:
                if mode == "ceiling":
                    created.append(_ceiling(target, item["points"], offset).GlobalId)
                else:
                    created.append(_opening(element, item["points"], plane).GlobalId)
            if sketch is not None:
                _set_converted(sketch, created, mode, target, height)
        return created
    if mode == "walls":
        wall_types = A._layered_wall_types()
        if not wall_types:
            A.wall_types()
            wall_types = A._layered_wall_types()
        if not wall_types:
            raise ValueError("the project has no wall type")
        wall_type = wall_types[0]
        chains = _chains_from(annotations)
        if not chains:
            raise ValueError("draw a line, polyline or arc first")
    else:
        loops = _loops_from(annotations)
        if not loops:
            raise ValueError("draw a closed polyline, rectangle, circle or fill first")
        if mode == "slab":
            slab_types = A._layered_types("IfcSlabType")
            if not slab_types:
                A.slab_types()
                slab_types = A._layered_types("IfcSlabType")
            if not slab_types:
                raise ValueError("the project has no slab type")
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
        if sketch is not None:
            _set_converted(sketch, created, mode, target, height)
    return created


def _source_offset(source, target) -> float:
    """The source plane's height above the target level: a sketch's plane, 0 for a worksheet."""
    if source is None:
        return 0.0
    if is_sketch(source):
        return float(_plane(source).get("origin", [0, 0, 0])[2]) - A._elevation(target)
    if worksheets.is_worksheet(source):
        return 0.0  # a worksheet is a free 2D space far below the building; x/y map directly
    return A._elevation(source) - A._elevation(target)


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
    offset = _source_offset(sketch, target)
    plane = _plane(sketch)
    try:
        created = _convert(_annotations(sketch), target, mode, height, offset, sketch, plane=plane,
                           host=plane.get("host") or "")
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "created": created, "count": len(created), "mode": mode,
                    "offset": round(offset, 6), "sketch": sketch.GlobalId})


def update_sketch(sketch_guid: str) -> str:
    """Re-run the sketch's last conversion after its lines changed: remove the old elements and build
    new ones with the same mode, level and height. One undo step."""
    if B._model is None:
        return _fail("no model open")
    sketch = _sketch(sketch_guid)
    if sketch is None:
        return _fail("not a sketch")
    data = ifcopenshell.util.element.get_psets(sketch).get(SKETCH_PSET, {})
    mode = str(data.get("Mode") or "")
    target = A._by_guid(str(data.get("Target") or ""))
    if not mode or target is None:
        return _fail("convert the sketch first")
    if mode not in MODES:
        return _fail("the sketch's conversion mode is not known")
    try:
        height = float(data.get("Height") or 3.0)
        previous = json.loads(data.get("Converted") or "[]")
        if not isinstance(previous, list):
            previous = []
    except (TypeError, ValueError):
        height, previous = 3.0, []
    plane = _plane(sketch)
    from . import console

    try:
        with console.edit():
            old = [e for e in (A._by_guid(str(g)) for g in previous) if e is not None]
            if old:
                A._remove_products(old)
            created = _convert(_annotations(sketch), target, mode, height,
                               _source_offset(sketch, target), sketch, plane=plane,
                               host=plane.get("host") or "")
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "created": created, "count": len(created), "mode": mode,
                    "sketch": sketch.GlobalId})


def convert_shapes(guids_json: str, target_storey_guid: str, mode: str = "walls", height=3.0) -> str:
    """Convert selected 2D lines/loops on a level or worksheet to walls, a slab or a roof. One step."""
    if B._model is None:
        return _fail("no model open")
    try:
        elements = B._elements(guids_json)
    except ValueError as ex:
        return _fail(str(ex))
    annotations = _annotations_from(elements)
    if not annotations:
        return _fail("select 2D lines, polylines, arcs, circles or fills first")
    storeys = {ifcopenshell.util.element.get_container(a) for a, *_ in annotations}
    storeys.discard(None)
    if len(storeys) != 1:
        return _fail("the selected shapes must be on one level or worksheet")
    source = next(iter(storeys))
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
    offset = _source_offset(source, target)
    try:
        created = _convert(annotations, target, mode, height, offset,
                           plane=_plane(source) if is_sketch(source) else None)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "created": created, "count": len(created), "mode": mode,
                    "offset": round(offset, 6)})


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
