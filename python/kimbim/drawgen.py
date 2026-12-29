# SPDX-License-Identifier: GPL-3.0-or-later
"""Drawing generation (M4, D60): plans, sections and elevations from IfcOpenShell's SVG serializer.

A drawing is an IfcAnnotation with ObjectType DRAWING, as in Bonsai: its placement is the camera
(it looks along its local -Z, X is the drawing's right, Y is up) and its Body is an IfcBlock giving
width x height x depth. The marker line in plan is the camera's X axis over the block's width, so
moving or rotating the annotation moves the drawing. KIMBIM_Drawing keeps the rest (kind, depth,
template elevation side), so infinite ranges (D61, Archicad's default) can follow the model.

This module needs only ifcopenshell and numpy, so it also runs on its own in a child process:
the serializer holds the GIL for its whole hidden-line pass (spike S6), which would freeze the app.

    python drawgen.py SNAPSHOT.ifc DRAWING_GUID [INCLUDE.json]

prints {"ok": true, "svg": ..., "timing": {...}} (or {"ok": false, "error": ...}) as JSON on stdout.
"""
from __future__ import annotations

import json
import math
import multiprocessing
import re
import sys
import threading
import time

import ifcopenshell
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import ifcopenshell.util.unit
import numpy as np

W = ifcopenshell.ifcopenshell_wrapper
PSET = "KIMBIM_Drawing"
KINDS = ("section", "elevation", "plan", "detail", "3d")
TARGET_VIEW = {"section": "SECTION_VIEW", "elevation": "ELEVATION_VIEW", "plan": "PLAN_VIEW",
               "detail": "PLAN_VIEW", "3d": "MODEL_VIEW"}
DETAIL_SCALE = 20  # 1:20: Archicad's default for a detail view
DETAIL_BUBBLE = 4.0  # millimetres on paper: a detail marker's bubble radius
PLAN_CUT = 1.10  # metres above the story: Archicad's default floor plan cut plane
PLAN_DEPTH = 0.5  # metres below the story a plan still sees (D91: Revit's view range)
TEXT_SIZE = 2.5  # millimetres on paper, the default for annotation text
ANNOTATION_PSET = "KIMBIM_Annotation"
SCALE = 100  # 1:100 until drawings get a scale setting
MARGIN = 1.0  # metres added around the model for infinite ranges
EMPTY_BOUNDS = (np.array([0.0, 0.0, 0.0]), np.array([10.0, 10.0, 3.0]))  # a new project has no elements yet
NOT_DRAWN = ("IfcOpeningElement", "IfcSpace", "IfcAnnotation", "IfcGrid", "IfcVirtualElement")


def _svg_overrides() -> dict:
    """Serializer settings from the KIMBIM_SVG_OPTS environment (a JSON object), for tuning the
    hidden-line pass without a code change (e.g. {"svg-poly": false}). Empty when unset."""
    import os

    raw = os.environ.get("KIMBIM_SVG_OPTS")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def is_drawing(e) -> bool:
    return e.is_a("IfcAnnotation") and e.ObjectType == "DRAWING"


def drawn_products(f):
    """The elements a drawing can show: those with a shape, minus voids, rooms and annotations."""
    return [p for p in f.by_type("IfcProduct")
            if p.Representation is not None and not any(p.is_a(c) for c in NOT_DRAWN)]


DETAIL_COARSE = {"walls", "columns", "beams", "slabs", "roofs", "stairs", "railings", "doors",
                 "windows", "coverings", "other"}


def detail_products(f, detail: str):
    """The products a drawing shows at a detail level: coarse leaves out furniture and MEP, medium
    leaves out furniture, fine shows all."""
    from . import graphics

    out = []
    for product in drawn_products(f):
        kind = graphics.kind_of(product)
        if detail == "coarse" and kind not in DETAIL_COARSE:
            continue
        if detail == "medium" and kind == "furniture":
            continue
        out.append(product)
    return out


def placement_cache():
    """get_local_placement with memory: the same matrices (same operations, in the same order),
    each placement and axis placement worked out once. Exporters share them (Revit: one axis
    placement for all), so a whole model costs a fraction (Clinic: 6 s -> well under 1 s)."""
    axes, worlds = {}, {}

    def axis(a):
        m = axes.get(a.id())
        if m is None:
            m = axes[a.id()] = ifcopenshell.util.placement.get_axis2placement(a)
        return m

    def world(placement):
        if placement is None:
            return np.eye(4)
        if not placement.is_a("IfcLocalPlacement"):
            return ifcopenshell.util.placement.get_local_placement(placement)
        m = worlds.get(placement.id())
        if m is None:
            parent = np.eye(4) if placement.PlacementRelTo is None else world(placement.PlacementRelTo)
            m = worlds[placement.id()] = np.dot(parent, axis(placement.RelativePlacement))
        return m

    return world


def _is_worksheet(storey) -> bool:
    """D98 (kimbim.worksheets.is_worksheet; this module also runs as a stand-alone worker script)."""
    return bool(ifcopenshell.util.element.get_psets(storey).get("KIMBIM_Worksheet", {}).get("IsWorksheet"))


def building_products(f):
    """The drawn products inside the building (its storeys and the building itself), not the whole
    site. An imported model is georeferenced across the whole plot (terrain, roads, utilities), so the
    site's extent would make every drawing frame the plot instead of the building."""
    products = drawn_products(f)
    containers = {s.id() for s in f.by_type("IfcBuildingStorey") if not _is_worksheet(s)}  # D98
    containers |= {b.id() for b in f.by_type("IfcBuilding")}
    if not containers:
        return products
    contained = set()
    for rel in f.by_type("IfcRelContainedInSpatialStructure"):
        structure = rel.RelatingStructure
        if structure is not None and structure.id() in containers:
            for e in rel.RelatedElements:
                contained.add(e.id())
    inside = [p for p in products if p.id() in contained]
    return inside or products  # a model without containment falls back to every drawn element


def model_bounds(f):
    """World bounding box of the building's drawn elements in metres, from their placements and the
    points of their axis/footprint representations. Cheap (no tessellation); good enough for infinite
    ranges, which add a margin and get cropped to their content anyway."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    points = []
    world = placement_cache()
    for p in building_products(f):
        if p.ObjectPlacement is None:
            continue
        m = world(p.ObjectPlacement)
        points.append(m[:3, 3] * unit)
        for rep in p.Representation.Representations:
            if rep.RepresentationIdentifier not in ("Axis", "FootPrint"):
                continue
            for item in rep.Items:
                for pt in _item_points(item):
                    local = np.array([*pt, 0.0][:3] + [1.0]) if len(pt) < 3 else np.array([*pt, 1.0])
                    points.append((m @ local)[:3] * unit)
    if not points:
        return EMPTY_BOUNDS
    points = np.array(points)
    if len(points) >= 20:
        # A georeferenced model has a few far-flung elements (site furniture, markers): the 1st/99th
        # percentile ignores them so the drawing frames the building, not a stray element.
        lo, hi = np.percentile(points, 1, axis=0), np.percentile(points, 99, axis=0)
    else:
        lo, hi = points.min(axis=0), points.max(axis=0)
    hi[2] = max(hi[2], lo[2] + 3.0)  # placements sit at the bottom of elements: allow one storey up
    return lo, hi


def _item_points(item):
    if item.is_a("IfcPolyline"):
        return [tuple(float(c) for c in p.Coordinates) for p in item.Points]
    if item.is_a("IfcIndexedPolyCurve"):
        return [tuple(float(c) for c in p) for p in item.Points.CoordList]
    return []


def marker_frame(points, look, tilt=0.0):
    """The marker's plan frame: unit along the first segment (`d`), its horizontal look normal
    (`n_h`), and the cut plane's normal (`n`) tilted about the line by `tilt` degrees.

    The camera looks along +n: it stands on the kept side of the cut, as a section does. A positive
    tilt lifts the normal on the same side as `direction x n_h` (the convention of Cuts.setAngle)."""
    (x1, y1), (x2, y2) = points[0], points[1]
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-6:
        raise ValueError("the marker line needs two different points")
    d = np.array([dx / length, dy / length, 0.0])
    n_h = np.array([-d[1], d[0], 0.0])
    if (look[0] - x1) * n_h[0] + (look[1] - y1) * n_h[1] < 0:
        n_h = -n_h  # the normal points to the side looked at
    up = np.cross(d, n_h)  # = +Z for a +X line looking +Y, as in Cuts.setAngle
    a = math.radians(tilt)
    n = n_h * math.cos(a) + up * math.sin(a)
    if np.linalg.norm(n) < 1e-9:
        n = n_h
    return d, n_h, n / np.linalg.norm(n)


def marker_length(points) -> float:
    """The marker's total length along its path (the unfolded width of a folded section)."""
    return sum(math.dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def camera(points, look, bounds, depth=None, tilt=0.0):
    """Camera matrix (metres, world) and box size (w, h, d) for a marker path looking towards `look`
    (a point on the side the drawing looks at). Infinite depth (None) reaches past the model. For a
    multi-segment path the camera is the first segment's; the drawing itself is unfolded by the app."""
    _d, n_h, n = marker_frame(points, look, tilt)
    x1, y1 = points[0]
    lo, hi = bounds
    z0, z1 = lo[2] - MARGIN, hi[2] + MARGIN
    if depth is None:
        corners = [(x, y) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])]
        depth = max(0.0, *((cx - x1) * n_h[0] + (cy - y1) * n_h[1] for cx, cy in corners)) + MARGIN
    depth = max(float(depth), 0.01)  # zero depth: the cut only
    z = -n  # the camera looks along -z (= +n)
    x = np.array([n_h[1], -n_h[0], 0.0])  # keeps the drawing's up = world Z for a vertical section
    y = np.cross(z, x)
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2] = x, y, z
    m[:3, 3] = [(points[0][0] + points[1][0]) / 2, (points[0][1] + points[1][1]) / 2, (z0 + z1) / 2]
    return m, (marker_length(points), z1 - z0, depth)


def marker(drawing):
    """The marker line (two world points, metres) and a point on the side looked at, from the
    camera placement and box; None without them."""
    block = _block(drawing)
    if block is None or drawing.ObjectPlacement is None:
        return None
    unit = ifcopenshell.util.unit.calculate_unit_scale(drawing.file)
    m = ifcopenshell.util.placement.get_local_placement(drawing.ObjectPlacement)
    o, x, z = m[:2, 3] * unit, m[:2, 0], m[:2, 2]
    half = float(block.XLength) * unit / 2
    p1, p2, look = o - x * half, o + x * half, o - z
    return [[round(float(c), 6) for c in p] for p in (p1, p2)], [round(float(c), 6) for c in look]


def _block(drawing):
    for rep in drawing.Representation.Representations if drawing.Representation else ():
        for item in rep.Items:
            if item.is_a("IfcCsgSolid") and item.TreeRootExpression.is_a("IfcBlock"):
                return item.TreeRootExpression
    return None


def _json_list(value):
    try:
        data = json.loads(value) if isinstance(value, str) else value
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _region_of(value) -> list:
    """A detail's region (world metres, [[x, y], ...]) from its pset's JSON; [] when it is unreadable."""
    out = []
    for p in _json_list(value):
        try:
            out.append([float(p[0]), float(p[1])])
        except (TypeError, ValueError, IndexError):
            return []
    return out


def _crop_of(value) -> list | None:
    """A drawing's hand crop (paper mm, [x0, y0, x1, y1]) from its pset's JSON; None when unset."""
    r = _json_list(value)
    if len(r) != 4 or not all(isinstance(v, (int, float)) for v in r):
        return None
    x0, y0, x1, y1 = (float(v) for v in r)
    if x1 <= x0 or y1 <= y0:
        return None
    return [x0, y0, x1, y1]


def _path_world(drawing, local):
    """Stored local marker points (u along the camera's X, v along its horizontal look normal) to
    world plan metres. Moving or rotating the drawing moves its path with it."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(drawing.file)
    m = ifcopenshell.util.placement.get_local_placement(drawing.ObjectPlacement)
    o, x = m[:3, 3] * unit, m[:3, 0]
    n = -m[:3, 2]
    n_h = np.array([n[0], n[1], 0.0])
    if np.linalg.norm(n_h) < 1e-9:
        n_h = np.array([0.0, 1.0, 0.0])
    n_h = n_h / np.linalg.norm(n_h)
    return [[float(o[0] + x[0] * u + n_h[0] * v), float(o[1] + x[1] * u + n_h[1] * v)]
            for u, v in local if isinstance(u, (int, float)) and isinstance(v, (int, float))]


def _filters_of(value) -> dict:
    try:
        data = json.loads(value or "{}")
    except ValueError:
        return {}
    return {str(k): bool(v) for k, v in data.items()} if isinstance(data, dict) else {}


def settings_of(drawing) -> dict | None:
    data = ifcopenshell.util.element.get_pset(drawing, PSET) or {}
    if data.get("Kind") not in KINDS:
        return None
    if data.get("Parent"):  # W5.6: a dependent view inherits its parent and overrides crop/scale
        try:
            parent = drawing.file.by_guid(str(data["Parent"]))
        except (RuntimeError, ValueError):
            return None
        base = settings_of(parent)
        if base is None:
            return None
        out = json.loads(json.dumps(base))
        out["parent"] = parent.GlobalId
        if data.get("Crop"):
            out["crop"] = _crop_of(data.get("Crop"))
        if data.get("AnnotationCrop"):
            out["annotation_crop"] = _crop_of(data.get("AnnotationCrop"))
        if data.get("Scale"):
            out["scale"] = int(data["Scale"])
        if data.get("Hidden"):
            out["hidden"] = _json_list(data.get("Hidden")) or []
        if data.get("Detail"):
            out["detail"] = data.get("Detail")
        return out
    if data["Kind"] == "3d":
        direction = _json_list(data.get("Direction")) or [1.0, -1.0, -1.0]
        up = _json_list(data.get("Up")) or [0.0, 0.0, 1.0]
        return {"kind": "3d", "points": [], "look": [], "depth": None, "auto": False, "side": "",
                "direction": [float(v) for v in direction[:3]], "up": [float(v) for v in up[:3]],
                "scale": int(data.get("Scale") or SCALE), "bulges": [], "tilt": 0.0, "base": 0.0,
                "crop": _crop_of(data.get("Crop")), "annotation_crop": _crop_of(data.get("AnnotationCrop")),
                "scope": data.get("Scope") or "", "filters": _filters_of(data.get("Filters")),
                "hidden": _json_list(data.get("Hidden")) or [], "detail": data.get("Detail") or ""}
    if data["Kind"] in ("plan", "detail"):
        depth = data.get("ViewDepth")
        out = {"kind": data["Kind"], "points": [], "look": [], "depth": None, "auto": True, "side": "",
               "storey": (data.get("Storey") if data["Kind"] == "plan" else data.get("SourceLevel")) or "",
               "cut": float(data.get("Cut") or PLAN_CUT),
               "view_depth": None if depth is None or depth < 0 else float(depth),
               "scale": int(data.get("Scale") or SCALE), "bulges": [], "tilt": 0.0, "base": 0.0,
               "crop": _crop_of(data.get("Crop")), "annotation_crop": _crop_of(data.get("AnnotationCrop")),
               "scope": data.get("Scope") or "", "filters": _filters_of(data.get("Filters")),
               "hidden": _json_list(data.get("Hidden")) or [], "detail": data.get("Detail") or ""}
        if data["Kind"] == "detail":
            out["region"] = _region_of(data.get("Region"))
            out["scale"] = int(data.get("Scale") or DETAIL_SCALE)
        return out
    points, look = marker(drawing) or ([], [])
    stored = _json_list(data.get("Path"))
    if len(stored) >= 2:
        points = _path_world(drawing, stored)
    bulges = [float(v) for v in _json_list(data.get("Bulges")) if isinstance(v, (int, float))]
    bulges = (bulges + [0.0] * max(0, len(points) - 1))[: max(0, len(points) - 1)]
    depth = data.get("Depth")
    return {"kind": data["Kind"], "points": points, "look": look,
            "annotation_crop": _crop_of(data.get("AnnotationCrop")), "scope": data.get("Scope") or "",
            "filters": _filters_of(data.get("Filters")),
            "hidden": _json_list(data.get("Hidden")) or [], "detail": data.get("Detail") or "",
            "depth": None if depth is None or depth < 0 else float(depth), "auto": bool(data.get("Auto")),
            "side": data.get("Side") or "", "scale": int(data.get("Scale") or SCALE), "bulges": bulges,
            "tilt": float(data.get("Tilt") or 0.0), "base": float(data.get("Base") or 0.0),
            "crop": _crop_of(data.get("Crop"))}


def fitted(s, bounds):
    """An auto template elevation's marker follows the model (D61): its stored points were fitted when the
    drawing was made (an empty new project has default bounds), so anything that shows the marker refits it."""
    if s is not None and s.get("auto") and s.get("side") and bounds is not None:
        s = dict(s)
        points, look = auto_marker(s["side"], bounds)
        s["points"] = [[float(x), float(y)] for x, y in points]  # plain numbers: the settings go to JSON
        s["look"] = [float(v) for v in look]
    return s


def auto_marker(side: str, bounds):
    """Points and look point of a template elevation marker (D61) outside the model's bounds.
    `side` is where the viewer stands: north looks south, and so on."""
    lo, hi = bounds
    gap = 3.0
    if side == "north":
        return [[hi[0] + gap, hi[1] + gap], [lo[0] - gap, hi[1] + gap]], [(lo[0] + hi[0]) / 2, lo[1]]
    if side == "south":
        return [[lo[0] - gap, lo[1] - gap], [hi[0] + gap, lo[1] - gap]], [(lo[0] + hi[0]) / 2, hi[1]]
    if side == "east":
        return [[hi[0] + gap, lo[1] - gap], [hi[0] + gap, hi[1] + gap]], [lo[0], (lo[1] + hi[1]) / 2]
    return [[lo[0] - gap, hi[1] + gap], [lo[0] - gap, lo[1] - gap]], [hi[0], (lo[1] + hi[1]) / 2]  # west


def _body_context(f):
    context = ifcopenshell.util.representation.get_context(f, "Model", "Body", "MODEL_VIEW")
    if context is None:
        model = ifcopenshell.util.representation.get_context(f, "Model") or \
            ifcopenshell.api.context.add_context(f, context_type="Model")
        context = ifcopenshell.api.context.add_context(f, context_type="Model", context_identifier="Body",
                                                       target_view="MODEL_VIEW", parent=model)
    return context


def storey_elevation(storey) -> float:
    """A story's elevation in metres, from its placement (what geometry uses)."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(storey.file)
    if storey.ObjectPlacement is not None:
        return float(ifcopenshell.util.placement.get_local_placement(storey.ObjectPlacement)[2][3]) * unit
    return float(storey.Elevation or 0.0) * unit


def plan_camera(storey, cut, bounds, depth_below=PLAN_DEPTH):
    """A floor plan (Archicad): looking down from the cut plane, `cut` metres above the story, and
    `depth_below` metres below it (D91: Revit's view range), over the whole model's extent."""
    lo, hi = bounds
    z = storey_elevation(storey)
    m = np.eye(4)
    m[:3, 3] = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, z + cut]
    return m, (hi[0] - lo[0] + 2 * MARGIN, hi[1] - lo[1] + 2 * MARGIN, cut + max(0.0, float(depth_below)))


def axonometric_camera(direction, up, bounds):
    """An orthographic 3D camera for a 3D document: X right, Y screen-up, looking along `direction`
    (world vector from the viewer), centred on the model's bounds. Returns (matrix, (w, h, d))."""
    lo, hi = bounds
    d = np.array(direction, dtype=float)
    if np.linalg.norm(d) < 1e-9:
        d = np.array([1.0, -1.0, -1.0])
    d /= np.linalg.norm(d)
    u = np.array(up, dtype=float)
    if np.linalg.norm(u) < 1e-9:
        u = np.array([0.0, 0.0, 1.0])
    right = np.cross(d, u)
    if np.linalg.norm(right) < 1e-9:  # a view straight up or down: screen right is +X
        right = np.array([1.0, 0.0, 0.0])
    right /= np.linalg.norm(right)
    screen_up = np.cross(right, d)
    screen_up /= np.linalg.norm(screen_up)
    center = (np.array(lo, dtype=float) + np.array(hi, dtype=float)) / 2.0
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = right, screen_up, -d, center
    corners = [np.array([x, y, z]) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    rel = np.array(corners) - center
    us, vs, ws = rel @ right, rel @ screen_up, rel @ d
    return m, (float(us.max() - us.min() + 2 * MARGIN), float(vs.max() - vs.min() + 2 * MARGIN),
               float(ws.max() - ws.min() + 2 * MARGIN))


def _storey(drawing, s):
    try:
        return drawing.file.by_guid(s["storey"]) if s.get("storey") else None
    except RuntimeError:
        return None


def place(f, drawing, s, bounds, view_depth=PLAN_DEPTH):
    """Write the camera placement and box of `drawing` from its marker settings `s`."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    if s["auto"] and s.get("side"):
        s["points"], s["look"] = auto_marker(s["side"], bounds)
    if s["kind"] == "3d":
        m, (w, h, d) = axonometric_camera(s.get("direction") or [1, -1, -1],
                                          s.get("up") or [0, 0, 1], bounds)
    elif s["kind"] in ("plan", "detail"):
        storey = _storey(drawing, s)
        if storey is None:
            raise ValueError("the drawing's story no longer exists")
        view = bounds
        if s["kind"] == "detail":
            region = s.get("region") or []
            if len(region) >= 3:  # the camera frames the region, not the whole building
                z = storey_elevation(storey)
                lo = np.array([min(p[0] for p in region), min(p[1] for p in region), z])
                hi = np.array([max(p[0] for p in region), max(p[1] for p in region), z])
                view = (lo, hi)
        m, (w, h, d) = plan_camera(storey, s["cut"], view, view_depth)
    else:
        m, (w, h, d) = camera(s["points"], s["look"], bounds, s["depth"], s.get("tilt", 0.0))
    ifcopenshell.api.geometry.edit_object_placement(f, product=drawing, matrix=m, is_si=True)
    w, h, d = (v / unit for v in (w, h, d))
    block = f.createIfcBlock(f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((-w / 2, -h / 2, -d))), w, h, d)
    rep = f.createIfcShapeRepresentation(_body_context(f), "Body", "CSG", [f.createIfcCsgSolid(block)])
    for old in list(drawing.Representation.Representations) if drawing.Representation else []:
        ifcopenshell.api.geometry.unassign_representation(f, product=drawing, representation=old)
        ifcopenshell.api.geometry.remove_representation(f, representation=old)
    ifcopenshell.api.geometry.assign_representation(f, product=drawing, representation=rep)


def store_path(f, drawing, s, points=None):
    """Write the marker path in the drawing's own frame, so moving or rotating it carries the path
    (a bent or curved marker is not a straight line any more)."""
    if s["kind"] in ("plan", "detail", "3d") or s.get("auto"):
        return
    world = points if points is not None else s.get("points") or []
    if len(world) < 2 or drawing.ObjectPlacement is None:
        return
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    m = ifcopenshell.util.placement.get_local_placement(drawing.ObjectPlacement)
    o, x = m[:3, 3] * unit, m[:3, 0]
    n = -m[:3, 2]
    n_h = np.array([n[0], n[1], 0.0])
    if np.linalg.norm(n_h) < 1e-9:
        n_h = np.array([0.0, 1.0, 0.0])
    n_h = n_h / np.linalg.norm(n_h)
    local = [[float((np.array([px, py, 0.0]) - o) @ x),
              float((np.array([px, py, 0.0]) - o) @ n_h)] for px, py in world]
    bulges = list(s.get("bulges") or [])
    bulges = (bulges + [0.0] * max(0, len(world) - 1))[: max(0, len(world) - 1)]
    pset = ifcopenshell.util.element.get_pset(drawing, PSET)
    pset = f.by_id(pset["id"]) if pset else ifcopenshell.api.pset.add_pset(f, product=drawing, name=PSET)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
        "Path": json.dumps([[round(u, 9), round(v, 9)] for u, v in local], separators=(",", ":")),
        "Bulges": json.dumps([round(float(b), 9) for b in bulges], separators=(",", ":")),
        "Tilt": float(s.get("tilt", 0.0)), "Base": float(s.get("base", 0.0))})


def release(f, drawing):
    """A template elevation the user moved stays where it was put (no longer follows the model)."""
    pset = ifcopenshell.util.element.get_pset(drawing, PSET)
    if pset and pset.get("Auto"):
        # Keep the path it has now, in its own frame, before it stops following the model.
        s = settings_of(drawing)
        ifcopenshell.api.pset.edit_pset(f, pset=f.by_id(pset["id"]), properties={"Auto": False})
        s["auto"] = False
        store_path(f, drawing, s)


def write_settings(f, drawing, s):
    pset = ifcopenshell.util.element.get_pset(drawing, PSET)
    pset = f.by_id(pset["id"]) if pset else ifcopenshell.api.pset.add_pset(f, product=drawing, name=PSET)
    props = {"Kind": s["kind"], "Depth": -1.0 if s["depth"] is None else float(s["depth"]), "Auto": bool(s["auto"]),
             "Tilt": float(s.get("tilt", 0.0)), "Base": float(s.get("base", 0.0)),
             "Crop": (json.dumps([round(float(v), 3) for v in s["crop"]], separators=(",", ":"))
                      if s.get("crop") else ""),
             "AnnotationCrop": (json.dumps([round(float(v), 3) for v in s["annotation_crop"]],
                                           separators=(",", ":")) if s.get("annotation_crop") else ""),
             "Scope": s.get("scope") or "",
             "Filters": (json.dumps({k: bool(v) for k, v in (s.get("filters") or {}).items()},
                                    separators=(",", ":")) if s.get("filters") else ""),
             "Hidden": (json.dumps([str(v) for v in (s.get("hidden") or [])], separators=(",", ":"))
                        if s.get("hidden") else ""),
             "Detail": s.get("detail") or "",
             "Scale": int(s.get("scale") or (DETAIL_SCALE if s["kind"] == "detail" else SCALE)),
             **({"Side": s["side"]} if s.get("side") else {}),
             **({"Parent": s["parent"]} if s.get("parent") else {})}
    if s["kind"] == "3d":
        props.update({"Direction": json.dumps([round(float(v), 9) for v in s["direction"]], separators=(",", ":")),
                      "Up": json.dumps([round(float(v), 9) for v in s["up"]], separators=(",", ":"))})
    elif s["kind"] == "plan":
        props.update({"Storey": s["storey"], "Cut": float(s["cut"]),
                      "ViewDepth": -1.0 if s.get("view_depth") is None else float(s["view_depth"])})
    elif s["kind"] == "detail":
        props.update({"SourceLevel": s["storey"], "Cut": float(s["cut"]),
                      "ViewDepth": -1.0 if s.get("view_depth") is None else float(s["view_depth"]),
                      "Region": json.dumps([[round(float(x), 6), round(float(y), 6)] for x, y in s["region"]],
                                           separators=(",", ":")),
                      "Scale": int(s.get("scale") or DETAIL_SCALE)})
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
    epset = ifcopenshell.util.element.get_pset(drawing, "EPset_Drawing")
    epset = f.by_id(epset["id"]) if epset else ifcopenshell.api.pset.add_pset(f, product=drawing, name="EPset_Drawing")
    scale = int(s.get("scale") or (DETAIL_SCALE if s["kind"] == "detail" else SCALE))
    ifcopenshell.api.pset.edit_pset(f, pset=epset, properties={
        "TargetView": TARGET_VIEW[s["kind"]], "Scale": f"1/{scale}", "HumanScale": f"1:{scale}"})


# ---------------------------------------------------------------- overlay (Slice 15)
# What the serializer does not draw, drawn by NicBim on top, in paper millimetres: door swings and
# window glass lines in plans, plan annotations (text, dimension chains, marks, leaders), and the
# section and elevation markers in plans.

def paper_mapping(svg: str):
    """World metres -> paper millimetres for the drawing in `svg`, from the serializer's drawing
    group: ifc:plane (the drawing plane, local -> world) and ifc:matrix3 (plane 2D -> paper); the
    plane's 2D coordinates are (x, -y). None if the SVG has no drawing group."""
    m = re.search(r'class="section"[^>]*?ifc:plane="([^"]+)"[^>]*?ifc:matrix3="([^"]+)"', svg)
    if m is None:
        return None
    plane = np.array(json.loads(m.group(1)), dtype=float)
    m3 = np.array(json.loads(m.group(2)), dtype=float)
    inverse = np.linalg.inv(plane)
    unit_to_m = 1.0  # the serializer works in metres (setUnitNameAndMagnitude default)

    def to_paper(x, y, z=0.0):
        local = inverse @ np.array([x * unit_to_m, y * unit_to_m, z, 1.0])
        p = m3 @ np.array([local[0], -local[1], 1.0])
        return float(p[0]), float(p[1])

    return to_paper


def _f(v: float) -> str:
    return f"{v:.3f}"


def _path(points, closed=False) -> str:
    d = "M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in points) + (" Z" if closed else "")
    return f'<path d="{d}"/>'


def _text(x, y, value, size, anchor="middle", angle=0.0, baseline="auto") -> str:
    value = (value or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    rotate = f' transform="rotate({_f(angle)} {_f(x)} {_f(y)})"' if abs(angle) > 1e-6 else ""
    return (f'<text x="{_f(x)}" y="{_f(y)}" font-size="{_f(size)}" text-anchor="{anchor}" '
            f'dominant-baseline="{baseline}"{rotate}>{value}</text>')


def _readable(angle: float) -> float:
    """Text along a line keeps reading left to right or bottom to top."""
    while angle > 90:
        angle -= 180
    while angle <= -90:
        angle += 180
    return angle


def _wall_thickness(element) -> float:
    """Thickness (metres) of the wall hosting a door/window, from its layer set; 0 if unknown."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(element.file)
    for fill in getattr(element, "FillsVoids", ()) or ():
        for void in getattr(fill.RelatingOpeningElement, "VoidsElements", ()) or ():
            usage = ifcopenshell.util.element.get_material(void.RelatingBuildingElement)
            layers = getattr(getattr(usage, "ForLayerSet", None), "MaterialLayers", None) or \
                getattr(usage, "MaterialLayers", None) or ()
            total = sum(float(layer.LayerThickness or 0.0) for layer in layers)
            if total:
                return total * unit
    return 0.0


def _operation(door) -> str:
    op = getattr(door, "OperationType", None)
    if not op or op == "NOTDEFINED":
        door_type = ifcopenshell.util.element.get_type(door)
        op = getattr(door_type, "OperationType", None) or getattr(door_type, "OperationType", None)
    return op or "SINGLE_SWING_LEFT"


def door_swings(door, to_paper):
    """Plan symbol of a door: each leaf drawn open at 90 degrees with its swing arc, into the side
    the door's local +Y points to (NicBim places doors on the wall's outer face, +Y into the wall)."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(door.file)
    m = ifcopenshell.util.placement.get_local_placement(door.ObjectPlacement)
    width = float(door.OverallWidth or 0.0) * unit
    if width <= 0:
        return []
    t = _wall_thickness(door)
    o, x, y = m[:3, 3] * unit, m[:3, 0], m[:3, 1]
    z = o[2]

    def world(lx, ly):
        p = o + x * lx + y * ly
        return to_paper(p[0], p[1], z)

    op = _operation(door)
    if "SLIDING" in op:  # D97: sliding leaves, as two overlapping panels in the wall's middle
        panels = 2 if op == "DOUBLE_DOOR_SLIDING" else 1
        lap = 0.05
        out = []
        for i in range(panels * 2 if panels == 2 else 2):
            lo = width / (panels * 2) * i - (lap if i else 0.0)
            hi = width / (panels * 2) * (i + 1) + (lap if i < (panels * 2 if panels == 2 else 2) - 1 else 0.0)
            y = t / 2 + (0.02 if i % 2 else -0.02)
            out.append(_path([world(max(lo, 0.0), y), world(min(hi, width), y)]))
        return out
    if op.startswith("DOUBLE_DOOR"):
        leaves = [(0.0, width / 2, 1), (width, width / 2, -1)]
    elif op.endswith("RIGHT"):
        leaves = [(width, width, -1)]
    else:
        leaves = [(0.0, width, 1)]
    out = []
    for hinge_x, leaf, direction in leaves:
        hinge = world(hinge_x, t)
        closed = world(hinge_x + direction * leaf, t)
        opened = world(hinge_x, t + leaf)
        out.append(_path([hinge, opened]))
        r = math.dist(hinge, opened)
        cross = (closed[0] - hinge[0]) * (opened[1] - hinge[1]) - (closed[1] - hinge[1]) * (opened[0] - hinge[0])
        sweep = 1 if cross > 0 else 0
        out.append(f'<path class="swing" d="M{_f(closed[0])},{_f(closed[1])} A{_f(r)},{_f(r)} 0 0 {sweep} '
                   f'{_f(opened[0])},{_f(opened[1])}"/>')
    return out


def window_symbol(window, to_paper):
    """Plan symbol of a window: the glass as a double line across the middle of the wall."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(window.file)
    m = ifcopenshell.util.placement.get_local_placement(window.ObjectPlacement)
    width = float(window.OverallWidth or 0.0) * unit
    t = _wall_thickness(window)
    if width <= 0 or t <= 0:
        return []
    o, x, y = m[:3, 3] * unit, m[:3, 0], m[:3, 1]
    out = []
    for ly in (t / 2 - 0.02, t / 2 + 0.02):
        a, b = o + y * ly, o + x * width + y * ly
        out.append(_path([to_paper(a[0], a[1], o[2]), to_paper(b[0], b[1], o[2])]))
    return out


STAIR_PSETS = ("KIMBIM_Stair", "KIMBIM_Ramp")  # D88: stairs and ramps keep their plan data (Plan)


def _crossing(walk, cut):
    """Where a walking line (points x, y, z) first rises through the height `cut`: (index of the
    segment, point, unit direction), or None."""
    for i in range(len(walk) - 1):
        a, b = walk[i], walk[i + 1]
        if a[2] <= cut < b[2]:
            t = (cut - a[2]) / (b[2] - a[2])
            d = (b[0] - a[0], b[1] - a[1])
            n = math.hypot(*d)
            if n < 1e-9:  # a vertical step of the line: the next segment's direction
                c = walk[i + 2] if i + 2 < len(walk) else b
                d, n = (c[0] - b[0], c[1] - b[1]), math.hypot(c[0] - b[0], c[1] - b[1]) or 1.0
            return i, (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), (d[0] / n, d[1] / n)
    return None


def stair_symbol(plan: dict, cut: float, upper: bool = False, arrow: str = "top", riser_numbers: bool = False):
    """The plan symbol of a stair or ramp (D88, Archicad's): the walking line from a small circle at its
    start to an arrow at its top, solid up to the break line at the plan cut and dashed above it, the
    stair's lines above the cut dashed, and UP. `upper`: the level it arrives at, showing the part above
    the cut in solid lines with DN. `plan` is the pset's data (local metres, heights above the stair's
    base), `cut` the cut height above the base. Returns (solid, dashed, labels) as local polylines and
    (x, y, text, angle) labels."""
    walk = [tuple(p) for p in plan.get("walk") or []]
    if len(walk) < 2:
        return [], [], []
    w = float(plan.get("w") or 1.0)
    solid, dashed, labels = [], [], []
    above = [[(x1, y1), (x2, y2)] for x1, y1, x2, y2, z in plan.get("lines") or [] if z > cut + 1e-6]
    cross = _crossing(walk, cut)
    flat = [(p[0], p[1]) for p in walk]
    if cross is None:
        below_walk, above_walk = (flat, []) if walk[-1][2] <= cut + 1e-6 else ([], flat)
    else:
        i, p, _ = cross
        below_walk, above_walk = flat[: i + 1] + [p], [p] + flat[i + 1:]
    if upper:
        if cross is None and not above_walk:
            return [], [], []
        solid += above
        if above_walk:
            solid.append(above_walk)
    else:
        dashed += above
        if below_walk:
            solid.append(below_walk)
        if above_walk:
            dashed.append(above_walk)
        x0, y0 = flat[0]
        solid.append([(x0 + 0.06 * math.cos(a * math.pi / 6), y0 + 0.06 * math.sin(a * math.pi / 6)) for a in range(13)])
    # The arrow of the walking line, in the style of the part it ends (D92: top, bottom or both).
    (xa, ya), (xb, yb) = flat[-2], flat[-1]
    n = math.hypot(xb - xa, yb - ya) or 1.0
    ux, uy = (xb - xa) / n, (yb - ya) / n
    if arrow in ("top", "both"):
        head = [(xb - ux * 0.25 - uy * 0.12, yb - uy * 0.25 + ux * 0.12), (xb, yb),
                (xb - ux * 0.25 + uy * 0.12, yb - uy * 0.25 - ux * 0.12)]
        (dashed if above_walk and not upper else solid).append(head)
    if arrow in ("bottom", "both") and len(flat) >= 2:
        (x0, y0), (x1, y1) = flat[0], flat[1]
        n0 = math.hypot(x1 - x0, y1 - y0) or 1.0
        dx, dy = (x1 - x0) / n0, (y1 - y0) / n0  # pointing down the stairs, away from the walk
        down = [(x0 + dx * 0.25 - dy * 0.12, y0 + dy * 0.25 + dx * 0.12), (x0, y0),
                (x0 + dx * 0.25 + dy * 0.12, y0 + dy * 0.25 - dx * 0.12)]
        solid.append(down)
    if cross is not None:  # the break line: slanted across the flight, with a zigzag in its middle
        _, (px, py), (dx, dy) = cross
        nx, ny = -dy, dx
        h, a = w / 2 + 0.05, 0.25 * w
        A_ = (px - nx * h - dx * a, py - ny * h - dy * a)
        B_ = (px + nx * h + dx * a, py + ny * h + dy * a)
        m1 = (A_[0] + (B_[0] - A_[0]) * 0.45, A_[1] + (B_[1] - A_[1]) * 0.45)
        m2 = (A_[0] + (B_[0] - A_[0]) * 0.55, A_[1] + (B_[1] - A_[1]) * 0.55)
        z = 0.08
        solid.append([A_, m1, (m1[0] + dx * z, m1[1] + dy * z), (m2[0] - dx * z, m2[1] - dy * z), m2, B_])
    if upper:
        labels.append((xb + ux * 0.35, yb + uy * 0.35, "DN", 0.0))
    else:
        (x1, y1) = flat[1]
        n0 = math.hypot(x1 - flat[0][0], y1 - flat[0][1]) or 1.0
        labels.append((flat[0][0] - (x1 - flat[0][0]) / n0 * 0.35, flat[0][1] - (y1 - flat[0][1]) / n0 * 0.35, "UP", 0.0))
    if riser_numbers:  # D92: the risers below the cut, numbered along the stair
        for x, y, z, number, dx, dy in plan.get("risers") or []:
            if z > cut + 1e-6:
                continue
            nx, ny = -dy, dx
            labels.append((x + nx * 0.18, y + ny * 0.18, str(int(number)), 0.0))
    return solid, dashed, labels


def stair_symbols_svg(storey, to_paper, cut):
    """The storey's stair and ramp symbols in a plan drawing (paper millimetres): those on the storey,
    and those arriving at it from below (DN)."""
    f = storey.file
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    z = storey_elevation(storey)
    out = []
    for cls in ("IfcStair", "IfcRamp"):
        for e in f.by_type(cls):
            data = {}
            for name in STAIR_PSETS:
                data = ifcopenshell.util.element.get_pset(e, name) or data
            if not data.get("Plan") or e.ObjectPlacement is None:
                continue
            container = ifcopenshell.util.element.get_container(e)
            base = float(ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)[2][3]) * unit
            top = base + float(data.get("Height") or 0.0)
            if container == storey:
                upper = False
            elif abs(top - z) < 0.05 and container is not None:
                upper = True
                cut_here = PLAN_CUT  # the part above the lower level's plan cut
            else:
                continue
            try:
                plan = json.loads(data["Plan"])
            except ValueError:
                continue
            solid, dashed, labels = stair_symbol(plan, (cut - (base - z)) if not upper else cut_here, upper,
                                                 plan.get("arrow") or "top", bool(plan.get("numbers")))
            m = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)

            def P(x, y):
                q = m @ np.array([x / unit, y / unit, 0.0, 1.0])
                return to_paper(q[0] * unit, q[1] * unit, z)

            parts = [_path([P(*p) for p in line]) for line in solid]
            parts += [_path([P(*p) for p in line]).replace("<path ", '<path stroke-dasharray="1.2,0.8" ')
                      for line in dashed]
            for x, y, text, angle in labels:
                px, py = P(x, y)
                parts.append(_text(px, py, text, TEXT_SIZE, baseline="central"))
            out += [f'<g data-guid="{e.GlobalId}">', *parts, "</g>"]
    return out


def symbolic_lines(storey, to_paper, include=None) -> list:
    """View-only lines attached to a host (W12.4), in plan and detail drawings; the host must be visible."""
    f = storey.file
    unit = ifcopenshell.util.unit.calculate_unit_scale(f) or 1.0
    out = []
    for annotation in f.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, "KIMBIM_Symbolic") or {}
        if not data.get("IsSymbolicLine") or ifcopenshell.util.element.get_container(annotation) != storey:
            continue
        try:
            host = f.by_guid(str(data.get("Host") or ""))
        except (RuntimeError, ValueError):
            continue
        if host.ObjectPlacement is None or (include is not None and host.GlobalId not in include):
            continue
        try:
            local = [[float(v) for v in point] for point in json.loads(data.get("Points") or "[]")]
        except (TypeError, ValueError):
            continue
        if len(local) < 2:
            continue
        matrix = np.array(ifcopenshell.util.placement.get_local_placement(host.ObjectPlacement), dtype=float)
        points = []
        for lx, ly, lz in local:
            point = matrix @ np.array([lx / unit, ly / unit, lz / unit, 1.0]) * unit
            points.append(to_paper(point[0], point[1], point[2]))
        path = "M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in points)
        pen = data.get("Pen")
        pen_attr = f' data-pen="{int(pen)}"' if isinstance(pen, (int, float)) else ""
        out.append(f'<g data-kind="symbolic" ifc:guid="{annotation.GlobalId}"{pen_attr}>'
                   f'<path d="{path}" stroke="#000000" stroke-width="0.18" fill="none"/></g>')
    return out


def plan_annotations(storey, to_paper, size_default=TEXT_SIZE, drawing_guid=None):
    """The story's plan annotations (KIMBIM_Annotation): text, dimension chains, marks, leaders. One
    that belongs to a detail drawing only (its "OnlyInDrawing", D236) is left out of every other drawing."""
    f = storey.file
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    out = []
    for a in f.by_type("IfcAnnotation"):
        if a.ObjectPlacement is None or ifcopenshell.util.element.get_container(a) != storey:
            continue
        data = ifcopenshell.util.element.get_pset(a, ANNOTATION_PSET) or {}
        kind = data.get("Kind")
        if kind not in ("text", "mark", "leader", "dimension"):
            continue  # drafting shapes (D84) are added by drafting.add_to_drawing
        if data.get("OnlyInDrawing") and data.get("OnlyInDrawing") != drawing_guid:
            continue  # D236: drawn on one detail only
        try:
            local = json.loads(data.get("Points") or "[]")
        except ValueError:
            continue
        if not local:
            continue
        m = ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement)
        size = float(data.get("Size") or size_default)
        text = data.get("Text") or ""
        if kind == "text" and data.get("AreaBoundary"):  # D392: an area's tag shows its area as it is now
            from . import areas
            from . import authoring

            boundary = authoring._by_guid(data["AreaBoundary"])
            text = areas.tag_text(boundary) if boundary is not None else text
        pen = data.get("Pen")
        pts = []
        for lx, ly in local:
            w = m @ np.array([lx / unit, ly / unit, 0.0, 1.0]) * unit
            pts.append(to_paper(w[0], w[1], w[2]))
        out += note_svg(a.GlobalId, kind, text, pts, size, pen, data.get("Font"))
    return out


def note_svg(guid: str, kind: str, text: str, pts, size: float, pen=None, font=None) -> list:
    """SVG of a text, mark, leader or dimension chain; `pts` in paper millimetres. `font`: a role or a family (D419),
    resolved when the drawing is served."""
    pen_attr = f' data-pen="{int(pen)}"' if isinstance(pen, int) and not isinstance(pen, bool) else ""
    if font := str(font or "").strip():
        pen_attr += ' data-font="%s"' % font.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    out = [f'<g data-kind="annotation" ifc:guid="{guid}"{pen_attr}>']
    if kind == "text":
        out.append(_text(pts[0][0], pts[0][1], text, size, anchor="start"))
    elif kind == "mark":
        (cx, cy), r = pts[0], 0.4 * 1000 / SCALE
        out.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(r)}" fill="none"/>')
        out.append(_text(cx, cy, text, size, baseline="central"))
    elif kind == "leader" and len(pts) >= 2:
        out.append(_path(pts))
        (ax, ay), (bx, by) = pts[0], pts[1]
        ang = math.atan2(ay - by, ax - bx)
        head = 1.5
        out.append(_path([(ax - head * math.cos(ang - 0.35), ay - head * math.sin(ang - 0.35)), (ax, ay),
                          (ax - head * math.cos(ang + 0.35), ay - head * math.sin(ang + 0.35))]))
        end = pts[-1]
        out.append(_text(end[0] + 1.0, end[1], text, size, anchor="start", baseline="central"))
    elif kind == "dimension" and len(pts) >= 3:
        out += dimension_chain(pts[:-1], pts[-1], segment_labels(text, len(pts) - 2), size)
    out.append("</g>")
    return out


def _space_outline(space):
    """A room's outline in world metres from its extruded body, or []."""
    unit = ifcopenshell.util.unit.calculate_unit_scale(space.file)
    body = ifcopenshell.util.representation.get_representation(space, "Model", "Body", "MODEL_VIEW")
    solid = next((i for i in (body.Items if body else ()) if i.is_a("IfcExtrudedAreaSolid")), None)
    if solid is None or not solid.SweptArea.is_a("IfcArbitraryClosedProfileDef"):
        return []
    curve = solid.SweptArea.OuterCurve
    if curve.is_a("IfcPolyline"):
        pts = [p.Coordinates[:2] for p in curve.Points]
    elif curve.is_a("IfcIndexedPolyCurve"):
        pts = [p[:2] for p in curve.Points.CoordList]
    else:
        return []
    if len(pts) > 1 and np.allclose(pts[0], pts[-1]):
        pts = pts[:-1]
    m = ifcopenshell.util.placement.get_local_placement(space.ObjectPlacement)
    if solid.Position is not None:
        m = m @ ifcopenshell.util.placement.get_axis2placement(solid.Position)
    return [tuple((m @ np.array([x, y, 0.0, 1.0]))[:3] * unit) for x, y in pts]


def _inside_2d(p, polygon) -> bool:
    inside = False
    n = len(polygon)
    for i in range(n):
        a, b = polygon[i], polygon[(i + 1) % n]
        if (a[1] > p[1]) != (b[1] > p[1]) and p[0] < a[0] + (p[1] - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
            inside = not inside
    return inside


def room_stamps(storey, to_paper, size=TEXT_SIZE):
    """Archicad's zone stamp for each room on the story: name, number and area at its reference point."""
    out = []
    for space in storey.file.by_type("IfcSpace"):
        if ifcopenshell.util.element.get_aggregate(space) != storey or space.ObjectPlacement is None:
            continue
        pts = _space_outline(space)
        if len(pts) < 3:
            continue
        xy = np.array([p[:2] for p in pts])
        x, y = np.roll(xy[:, 0], -1), np.roll(xy[:, 1], -1)
        cross = xy[:, 0] * y - x * xy[:, 1]
        area = cross.sum() / 2
        if abs(area) < 1e-9:
            continue
        cx = ((xy[:, 0] + x) * cross).sum() / (6 * area)
        cy = ((xy[:, 1] + y) * cross).sum() / (6 * area)
        qto = ifcopenshell.util.element.get_pset(space, "Qto_SpaceBaseQuantities") or {}
        value = float(qto.get("NetFloorArea") or abs(area))
        seed = ifcopenshell.util.element.get_pset(space, "KIMBIM_Room") or {}
        if "SeedX" in seed and _inside_2d((float(seed["SeedX"]), float(seed["SeedY"])), xy):
            cx, cy = float(seed["SeedX"]), float(seed["SeedY"])  # where it was clicked (Archicad's reference point)
        px, py = to_paper(cx, cy, pts[0][2])
        out.append(_text(px, py - 1.6 * size, space.LongName or "", size * 1.2, baseline="central"))
        out.append(_text(px, py, space.Name or "", size, baseline="central"))
        out.append(_text(px, py + 1.6 * size, f"{value:.2f} m²", size, baseline="central"))
    return out


def segment_labels(text: str, segments: int) -> list:
    """One label per dimension segment. A single segment shows its whole text ("2.50 m"); a chain's labels
    are separated by ";" ("a eje A; 3,50": the comma is a decimal separator in Spanish), or by spaces as
    measured ("4.00 3.50", older files)."""
    if segments <= 1:
        labels = [text.strip()]
    elif ";" in text:
        labels = [t.strip() for t in text.split(";")]
    else:
        labels = text.split()
    return (labels + [""] * segments)[:segments]


def dimension_chain(points, through, texts, size):
    """A chain of linear dimensions (paper mm): extension lines from each measured point to the
    dimension line (parallel to first-last, through `through`), ticks, one text per segment."""
    (ax, ay), (bx, by) = points[0], points[-1]
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    off = (through[0] - ax) * nx + (through[1] - ay) * ny
    on_line = [(px + nx * (off - ((px - ax) * nx + (py - ay) * ny)), py + ny * (off - ((px - ax) * nx + (py - ay) * ny)))
               for px, py in points]
    out = [_path([p, q]) for p, q in zip(points, on_line)]
    out.append(_path([on_line[0], on_line[-1]]))
    tick = 1.0
    for px, py in on_line:
        out.append(_path([(px - (ux + nx) * tick, py - (uy + ny) * tick), (px + (ux + nx) * tick, py + (uy + ny) * tick)]))
    angle = _readable(math.degrees(math.atan2(uy, ux)))
    side = 1 if off >= 0 else -1  # the text sits on the far side of the line from what it measures
    for i, (p, q) in enumerate(zip(on_line, on_line[1:])):
        label = texts[i] if i < len(texts) else ""
        mx, my = (p[0] + q[0]) / 2 + nx * side * size * 0.6, (p[1] + q[1]) / 2 + ny * side * size * 0.6
        out.append(_text(mx, my, label, size, angle=angle, baseline="central"))
    return out


def markers(f, to_paper, z):
    """Section and elevation markers in a plan drawing (Archicad style, as in the 3D view's plan)."""
    out = []
    bounds = None
    for d in f.by_type("IfcAnnotation"):
        if not is_drawing(d):
            continue
        s = settings_of(d)
        if s is not None and s.get("auto") and s.get("side"):
            bounds = bounds if bounds is not None else model_bounds(f)
            s = fitted(s, bounds)
        if s is None or s["kind"] not in ("section", "elevation") or len(s["points"]) != 2:
            continue
        (x1, y1), (x2, y2) = s["points"]
        look = s["look"]
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1e-9:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        if (look[0] - x1) * nx + (look[1] - y1) * ny < 0:
            nx, ny = -nx, -ny
        P = lambda x, y: to_paper(x, y, z)  # noqa: E731
        if s["kind"] == "section":
            out.append(_path([P(x1, y1), P(x2, y2)]))
            for ex, ey in ((x1, y1), (x2, y2)):
                tx, ty = ex + nx * 0.8, ey + ny * 0.8
                out.append(_path([P(ex, ey), P(tx, ty)]))
                out.append(_path([P(tx - nx * 0.25 + ux * 0.15, ty - ny * 0.25 + uy * 0.15), P(tx, ty),
                                  P(tx - nx * 0.25 - ux * 0.15, ty - ny * 0.25 - uy * 0.15)]))
            lx, ly = P(x1 - ux * 0.6, y1 - uy * 0.6)
        else:
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            out.append(_path([P(mx - ux * 0.4, my - uy * 0.4), P(mx + nx * 0.6, my + ny * 0.6),
                              P(mx + ux * 0.4, my + uy * 0.4)], closed=True))
            lx, ly = P(mx - nx * 0.6, my - ny * 0.6)
            tip = P(mx, my)
            anchor = "end" if lx < tip[0] - 1 else "start" if lx > tip[0] + 1 else "middle"
            out.append(_text(lx, ly, d.Name or "", TEXT_SIZE, anchor=anchor, baseline="central"))
            continue
        out.append(_text(lx, ly, d.Name or "", TEXT_SIZE, baseline="central"))
    return out


def detail_markers(storey, to_paper):
    """Detail markers on a plan (Archicad's callouts): the detail's region outlined, a bubble with its
    number beside it and a leader from the bubble to the region. The marker's annotation pset carries
    the linked drawing's GlobalId (`Drawing`), so the region and the number come from one source."""
    f = storey.file
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    z = storey_elevation(storey)
    out = []
    for a in f.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(a, ANNOTATION_PSET) or {}
        if data.get("Kind") != "detail" or a.ObjectPlacement is None:
            continue
        if ifcopenshell.util.element.get_container(a) != storey:
            continue
        try:
            local = json.loads(data.get("Points") or "[]")
        except ValueError:
            continue
        if not local:
            continue
        m = ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement)

        def W(x, y, m=m):
            w = m @ np.array([x / unit, y / unit, 0.0, 1.0]) * unit
            return to_paper(float(w[0]), float(w[1]), z)

        parts = []
        region = []
        try:
            drawing = f.by_guid(data["Drawing"]) if data.get("Drawing") else None
            if drawing is not None:
                region = (settings_of(drawing) or {}).get("region") or []
        except RuntimeError:  # the linked drawing was deleted: the marker keeps its bubble only
            drawing = None
        if len(region) >= 3:
            parts.append(_path([to_paper(x, y, z) for x, y in region], closed=True))
        c = W(float(local[0][0]), float(local[0][1]))
        if len(local) >= 2:
            t = W(float(local[1][0]), float(local[1][1]))
            dx, dy = t[0] - c[0], t[1] - c[1]
            n = math.hypot(dx, dy)
            if n > DETAIL_BUBBLE:
                parts.append(_path([(c[0] + dx / n * DETAIL_BUBBLE, c[1] + dy / n * DETAIL_BUBBLE), t]))
        parts.append(f'<circle cx="{_f(c[0])}" cy="{_f(c[1])}" r="{_f(DETAIL_BUBBLE)}" fill="none"/>')
        parts.append(_text(c[0], c[1], data.get("Text") or "", TEXT_SIZE, baseline="central"))
        out.append(f'<g data-kind="marker" data-detail="{a.GlobalId}">')
        out += parts
        out.append("</g>")
    return out


LIBRARY_PSET = "KIMBIM_LibraryObject"  # D86: library objects draw their plan symbol in plans


def _plan_symbol_map(t):
    """The type's plan symbol (Plan context, Annotation) representation map, or None."""
    for rep_map in getattr(t, "RepresentationMaps", None) or ():
        rep = rep_map.MappedRepresentation
        context = rep.ContextOfItems
        if rep.RepresentationIdentifier == "Annotation" and getattr(context, "ContextType", None) == "Plan":
            return rep_map
    return None


def plan_display(e, plan_symbols: bool = True) -> str:
    """D91: whether a plan shows this object's 2D plan symbol or its 3D body seen from above. The
    object's own KIMBIM_LibraryObject.PlanDisplay wins over the project default (`plan_symbols`)."""
    own = ifcopenshell.util.element.get_pset(e, LIBRARY_PSET, should_inherit=False) or {}
    value = own.get("PlanDisplay")
    if value in ("symbol", "body"):
        return value
    return "symbol" if plan_symbols else "body"


def _view_maps(t) -> dict:
    """D426: the type's front/side 2D view representation maps by key."""
    out = {}
    for rep_map in getattr(t, "RepresentationMaps", None) or ():
        ident = rep_map.MappedRepresentation.RepresentationIdentifier
        if ident in ("FrontView", "SideView"):
            out["front" if ident == "FrontView" else "side"] = rep_map
    return out


def view_objects(f, products) -> dict:
    """Library objects among `products` whose type has 2D views (D426): GlobalId -> (element, views)."""
    out = {}
    wanted = {p.id() for p in products}
    for t in f.by_type("IfcTypeProduct"):
        maps = _view_maps(t)
        if not maps:
            continue
        for e in ifcopenshell.util.element.get_types(t):
            if e.id() in wanted and e.ObjectPlacement is not None:
                out[e.GlobalId] = (e, maps)
    return out


def object_views(f, s, objects: dict, to_paper) -> list:
    """D426: sections and elevations draw these objects from their hand-drawn front or side view (the one
    facing the viewer), placed where the object stands, instead of their 3D bodies. An object on the near
    side of a section's cut is left out, as the cut removes it."""
    if not objects or len(s.get("points") or []) < 2:
        return []
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    (x1, y1), (x2, y2) = s["points"][:2]
    look = s["look"]
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 1e-9:
        return []
    nx, ny = -(y2 - y1) / length, (x2 - x1) / length
    if (look[0] - x1) * nx + (look[1] - y1) * ny < 0:
        nx, ny = -nx, -ny  # the viewing direction (towards what is seen)
    depth = s.get("depth")
    out = []
    for guid, (e, maps) in objects.items():
        m = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)
        ox, oy = m[0, 3] * unit, m[1, 3] * unit
        ahead = (ox - x1) * nx + (oy - y1) * ny
        if ahead < -0.05 or (depth is not None and depth >= 0 and ahead > depth + 0.05):
            continue
        ex, ey = m[0, :2], m[1, :2]  # the object's x and y axes in the plan
        along_x = abs(ex[0] * nx + ex[1] * ny)
        along_y = abs(ey[0] * nx + ey[1] * ny)
        key = "front" if along_y >= along_x else "side"
        rep_map = maps.get(key) or maps.get("front") or maps.get("side")
        key = "front" if rep_map is maps.get("front") else "side"
        mm = m
        if rep_map.MappingOrigin is not None and rep_map.MappingOrigin.is_a("IfcAxis2Placement3D"):
            mm = m @ ifcopenshell.util.placement.get_axis2placement(rep_map.MappingOrigin)

        def paper(u, h, mm=mm, key=key):
            local = np.array([u, 0.0, h, 1.0]) if key == "front" else np.array([0.0, u, h, 1.0])
            w = mm @ local
            return to_paper(w[0] * unit, w[1] * unit, w[2] * unit)

        parts = []
        for item in rep_map.MappedRepresentation.Items:
            for c in _curves(item):
                if c[0] == "poly" and len(c[1]) >= 2:
                    parts.append(_path([paper(x, y) for x, y in c[1]]))
                elif c[0] == "circle":
                    pts = [(c[1] + c[3] * math.cos(a), c[2] + c[3] * math.sin(a))
                           for a in np.linspace(0, 2 * math.pi, 33)]
                    parts.append(_path([paper(x, y) for x, y in pts]))
        if parts:
            out += [f'<g class="projection" data-kind="object" ifc:guid="{guid}">', *parts, "</g>"]
    return out


def symbol_objects(f, plan_symbols: bool = True) -> dict:
    """Library objects (D86) whose type has a plan symbol and whose display is the symbol (D91):
    GlobalId -> (element, representation map)."""
    out = {}
    for t in f.by_type("IfcTypeProduct"):
        if not any(getattr(ps, "Name", None) == LIBRARY_PSET for ps in (getattr(t, "HasPropertySets", None) or ())):
            continue
        rep_map = _plan_symbol_map(t)
        if rep_map is None:
            continue
        for e in ifcopenshell.util.element.get_types(t):
            if e.ObjectPlacement is not None and plan_display(e, plan_symbols) == "symbol":
                out[e.GlobalId] = (e, rep_map)
    return out


def _curves(item):
    """2D curves of a symbol item: ("poly", [(x, y)...]) or ("circle", cx, cy, r), map coordinates."""
    if item.is_a("IfcGeometricSet"):  # and IfcGeometricCurveSet
        for element in item.Elements:
            yield from _curves(element)
    elif item.is_a("IfcPolyline"):
        yield "poly", [tuple(float(c) for c in p.Coordinates[:2]) for p in item.Points]
    elif item.is_a("IfcIndexedPolyCurve"):
        pts = [tuple(float(c) for c in p[:2]) for p in item.Points.CoordList]
        yield "poly", pts
    elif item.is_a("IfcCircle"):
        loc = item.Position.Location.Coordinates
        yield "circle", float(loc[0]), float(loc[1]), float(item.Radius)
    elif item.is_a("IfcTrimmedCurve") and item.BasisCurve.is_a("IfcCircle"):
        trims = [next((t for t in trim if getattr(t, "is_a", None) and t.is_a("IfcCartesianPoint")), None)
                 for trim in (item.Trim1, item.Trim2)]
        if all(trims):
            yield "poly", [tuple(float(c) for c in t.Coordinates[:2]) for t in trims]


def object_symbols(storey, to_paper, include=None, plan_symbols: bool = True) -> list:
    """The plan symbols of the library objects on the story, one group per element (styled as its
    projection lines by graphics.style_svg)."""
    f = storey.file
    unit = ifcopenshell.util.unit.calculate_unit_scale(f)
    out = []
    for guid, (e, rep_map) in symbol_objects(f, plan_symbols).items():
        if ifcopenshell.util.element.get_container(e) != storey or (include is not None and guid not in include):
            continue
        m = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)
        if rep_map.MappingOrigin is not None and rep_map.MappingOrigin.is_a("IfcAxis2Placement3D"):
            m = m @ ifcopenshell.util.placement.get_axis2placement(rep_map.MappingOrigin)
        z = m[2, 3] * unit

        def paper(x, y):
            w = m @ np.array([x, y, 0.0, 1.0])
            return to_paper(w[0] * unit, w[1] * unit, z)

        parts = []
        for item in rep_map.MappedRepresentation.Items:
            for c in _curves(item):
                if c[0] == "poly" and len(c[1]) >= 2:
                    parts.append(_path([paper(x, y) for x, y in c[1]]))
                elif c[0] == "circle":
                    cx, cy = paper(c[1], c[2])
                    ex, ey = paper(c[1] + c[3], c[2])
                    parts.append(f'<circle cx="{_f(cx)}" cy="{_f(cy)}" r="{_f(math.hypot(ex - cx, ey - cy))}" fill="none"/>')
        if parts:
            out += [f'<g class="projection" data-kind="object" ifc:guid="{guid}">', *parts, "</g>"]
    return out


SHOW_ON_PSET = "KIMBIM_ShowOn"  # D91: which levels an element shows on


def element_view_depth(element):
    """D91: an element's own view depth below, or None (the view's depth applies)."""
    data = ifcopenshell.util.element.get_pset(element, SHOW_ON_PSET, should_inherit=False) or {}
    value = data.get("DepthBelow")
    try:
        depth = float(value)
    except (TypeError, ValueError):
        return None
    return depth if depth >= 0 else None


def show_on_rule(element) -> str:
    """The element's show-on rule, or "home" (only its own level)."""
    data = ifcopenshell.util.element.get_pset(element, SHOW_ON_PSET, should_inherit=False) or {}
    value = data.get("Levels")
    return value.strip() if isinstance(value, str) and value.strip() else "home"


def home_level(element):
    """The element's own level: its container, or its aggregate's (a stair's part, an opening)."""
    storey = ifcopenshell.util.element.get_container(element)
    if storey is None:
        aggregate = ifcopenshell.util.element.get_aggregate(element)
        if aggregate is not None:
            storey = ifcopenshell.util.element.get_container(aggregate)
    return storey if storey is not None and storey.is_a("IfcBuildingStorey") else None


def _show_on_matches(rule: str, d: int) -> bool:
    rule = (rule or "home").strip().lower()
    if rule in ("", "home", "0"):
        return d == 0
    if rule == "all":
        return True
    if rule.startswith("up"):
        return 0 <= d <= int(rule[2:].lstrip(":") or 1)
    if rule.startswith("down"):
        return -int(rule[4:].lstrip(":") or 1) <= d <= 0
    if rule.startswith("range"):
        parts = rule[5:].lstrip(":").split("..")
        return int(parts[0]) <= d <= int(parts[1]) if len(parts) == 2 else d == 0
    try:  # an expression over d (and abs)
        return bool(eval(rule, {"__builtins__": {}}, {"d": d, "abs": abs}))
    except Exception:
        return d == 0


def shows_on(element, storey, storeys) -> bool:
    """D91: whether `element` shows on `storey`; `storeys` are the building's levels, lowest first."""
    home = home_level(element)
    if home is None or home.GlobalId == storey.GlobalId:
        return True
    order = [s.GlobalId for s in storeys]
    if home.GlobalId not in order or storey.GlobalId not in order:
        return home.GlobalId == storey.GlobalId
    return _show_on_matches(show_on_rule(element), order.index(storey.GlobalId) - order.index(home.GlobalId))


def shows_in_view(element, storey, storeys, view_depth=PLAN_DEPTH) -> bool:
    """D91: a plan shows an element by its level rule, or below the level within the element's own
    view depth (KIMBIM_ShowOn.DepthBelow), which overrides the view's depth for that element."""
    if shows_on(element, storey, storeys):
        return True
    own = element_view_depth(element)
    home = home_level(element)
    if own is None or home is None:
        return False
    below = storey_elevation(storey) - storey_elevation(home)
    return 0 <= below <= own


def _tagged(kind: str, parts: list) -> list:
    """Overlay parts grouped by what they are, so graphics.style_svg can style them (D73)."""
    return [f'<g data-kind="{kind}">', *parts, "</g>"] if parts else []


def room_fills(storey, to_paper) -> list:
    """SVG polygons filling each room with its scheme colour (W12.1), drawn behind the model."""
    from . import settings as St

    scheme = St.current().get("room_colors") or {}
    entries = scheme.get("entries") or {}
    default = scheme.get("default") or ""
    if not entries and not default:
        return []
    field = scheme.get("field") or "name"
    out = []
    for space in storey.file.by_type("IfcSpace"):
        if ifcopenshell.util.element.get_aggregate(space) != storey or space.ObjectPlacement is None:
            continue
        pts = _space_outline(space)
        if len(pts) < 3:
            continue
        value = (space.Name if field == "number" else space.LongName) or ""
        colour = entries.get(value) or default
        if not colour:
            continue
        pairs = []
        for x, y, z in pts:
            px, py = to_paper(x, y, z)
            pairs.append(f"{px:.3f},{py:.3f}")
        out.append(f'<polygon points="{" ".join(pairs)}" fill="{colour}" stroke="none" fill-opacity="0.45"/>')
    return out


def _scheme_legend(svg: str, scheme: dict, default_title: str, marker: str,
                   title_case: bool = False) -> str:
    """A colour-scheme legend box at the plan's top-right, when the scheme's `legend` is on."""
    from xml.sax.saxutils import escape

    if not scheme.get("legend"):
        return ""
    entries = scheme.get("entries") or {}
    default = scheme.get("default") or ""
    rows = [(str(value), str(colour)) for value, colour in sorted(entries.items())]
    if title_case:
        rows = [(label[:1].upper() + label[1:], colour) for label, colour in rows]
    if default:
        rows.append(("Other", str(default)))
    if not rows:
        return ""
    m = re.search(r'<svg[^>]*viewBox="([^"]+)"', svg)
    if m is None:
        return ""
    try:
        x, y, width, height = (float(v) for v in m.group(1).replace(",", " ").split())
    except ValueError:
        return ""
    title = str(scheme.get("legend_title") or default_title)
    row_height = 6.0
    box_width = max(40.0, 20.0 + max(len(label) for label, _colour in rows) * 2.2)
    box_height = row_height * (len(rows) + 1) + 3.0
    left = x + width - box_width - 5.0
    top = y + 5.0
    parts = [f'<g data-kimbim="{marker}" font-family="sans-serif" font-size="3.2" '
             'fill="#000000" stroke="none">',
             f'<rect x="{left:.3f}" y="{top:.3f}" width="{box_width:.3f}" height="{box_height:.3f}" '
             'fill="#ffffff" fill-opacity="0.9" stroke="#000000" stroke-width="0.25"/>',
             f'<text x="{left + 3:.3f}" y="{top + 4.6:.3f}" font-weight="bold" data-font="heading">'
             f'{escape(title)}</text>']
    for i, (label, colour) in enumerate(rows):
        row_top = top + 3.0 + row_height * (i + 1)
        parts.append(f'<rect x="{left + 3:.3f}" y="{row_top + 0.8:.3f}" width="8.0" height="3.6" '
                     f'fill="{escape(colour)}" stroke="#000000" stroke-width="0.2"/>')
        parts.append(f'<text x="{left + 14:.3f}" y="{row_top + 3.6:.3f}">{escape(label)}</text>')
    parts.append("</g>")
    return "\n".join(parts)


def room_legend(svg: str) -> str:
    """A room colour-scheme legend (W12.1), when `legend` is on."""
    from . import settings as St

    return _scheme_legend(svg, St.current().get("room_colors") or {}, "Rooms", "room-legend")


def area_legend(svg: str) -> str:
    """An area colour-scheme legend (W12.2), when `legend` is on."""
    from . import settings as St

    return _scheme_legend(svg, St.current().get("area_colors") or {}, "Areas", "area-legend",
                          title_case=True)


def area_fills(storey, to_paper) -> list:
    """SVG polygons filling each area boundary with its scheme colour (W12.2), behind the model."""
    from . import annotations as N
    from . import settings as St

    scheme = St.current().get("area_colors") or {}
    entries = scheme.get("entries") or {}
    default = scheme.get("default") or ""
    if not entries and not default:
        return []
    by_name = (scheme.get("by") or "scheme") == "name"
    out = []
    for annotation in storey.file.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, "KIMBIM_Area") or {}
        if not data.get("IsAreaBoundary") or ifcopenshell.util.element.get_container(annotation) != storey:
            continue
        points = N.world_points(annotation)
        if len(points) < 3:
            continue
        value = (data.get("Name") or "") if by_name else (data.get("Scheme") or "rentable")
        colour = entries.get(value) or default
        if not colour:
            continue
        pairs = []
        for x, y in points:
            px, py = to_paper(x, y)
            pairs.append(f"{px:.3f},{py:.3f}")
        out.append(f'<polygon points="{" ".join(pairs)}" fill="{colour}" stroke="none" fill-opacity="0.45"/>')
    return out


def _under(svg: str, content: str) -> str:
    """Insert `content` just after the SVG's opening tag, so it draws behind everything else."""
    end = svg.find(">")
    return svg[:end + 1] + "\n" + content + svg[end + 1:] if end >= 0 else svg


def overlay(f, drawing, s, svg: str, include=None, plan_symbols: bool = True) -> str:
    to_paper = paper_mapping(svg)
    if to_paper is None:
        return svg
    parts = []
    if s["kind"] in ("plan", "detail"):
        storey = _storey(drawing, s)
        if storey is not None:
            for e in f.by_type("IfcDoor"):
                if ifcopenshell.util.element.get_container(e) == storey and e.ObjectPlacement is not None:
                    parts += _tagged("swing", door_swings(e, to_paper))
            for e in f.by_type("IfcWindow"):
                if ifcopenshell.util.element.get_container(e) == storey and e.ObjectPlacement is not None:
                    parts += _tagged("window", window_symbol(e, to_paper))
            parts += object_symbols(storey, to_paper, include, plan_symbols)  # D86, tagged per element
            # Room stamps are drawn with the tags on every request (tags.add_to_drawing, D87): their text
            # is the room stamp tag style's, a project setting this process does not see.
            parts += _tagged("stair", stair_symbols_svg(storey, to_paper, s.get("cut", PLAN_CUT)))  # D88
            parts += plan_annotations(storey, to_paper,  # tags each annotation (guid, pen) itself
                                      drawing_guid=drawing.GlobalId if s["kind"] == "detail" else None)
            parts += symbolic_lines(storey, to_paper, include)  # W12.4: view-only host lines
            if s["kind"] == "plan" and not _is_worksheet(storey):  # D98: a worksheet shows no markers
                parts += _tagged("marker", markers(f, to_paper, storey_elevation(storey))
                                 + detail_markers(storey, to_paper))
    if not parts:
        return svg
    group = ('<g class="kimbim-overlay" fill="none" stroke="#000000" stroke-width="0.18" '
             'font-family="sans-serif">\n' + "\n".join(parts) + "\n</g>\n")
    group = group.replace("<text ", '<text fill="#000000" stroke="none" ')
    crop = s.get("annotation_crop")
    if crop:
        x0, y0, x1, y1 = (float(v) for v in crop)
        # In <defs>: Qt's SVG renderer draws a bare clipPath's rect (a black box on the sheet). Named per
        # drawing: a sheet inlines several drawings, and the first id would clip them all.
        clip_id = "kimbim-annotation-crop-" + re.sub(r"[^A-Za-z0-9]", "-", drawing.GlobalId)
        clip = (f'<defs><clipPath id="{clip_id}"><rect x="{x0:.3f}" y="{y0:.3f}" '
                f'width="{x1 - x0:.3f}" height="{y1 - y0:.3f}"/></clipPath></defs>\n')
        group = group.replace('<g class="kimbim-overlay"',
                              f'<g clip-path="url(#{clip_id})" class="kimbim-overlay"', 1)
        group = clip + group
    return svg.replace("</svg>", group + "</svg>", 1)


_NUMBER_PAIR = re.compile(r"(-?\d+(?:\.\d+)?(?:e-?\d+)?),(-?\d+(?:\.\d+)?(?:e-?\d+)?)")


def crop(svg: str, margin: float = 5.0) -> str:
    """Tighten the SVG's viewBox (paper mm) to what was drawn: infinite ranges reach past the model."""
    xs, ys = [], []
    for d in re.findall(r'\sd="([^"]*)"', svg):
        for a, b in _NUMBER_PAIR.findall(d):
            xs.append(float(a))
            ys.append(float(b))
    # Overlay text and circles count too (their extent estimated from the font size or radius).
    for x, y, size, body in re.findall(r'<text [^>]*?x="([-\d.]+)" y="([-\d.]+)" font-size="([\d.]+)"[^>]*>([^<]*)<', svg):
        half = 0.3 * float(size) * max(len(body), 1)
        xs += [float(x) - half, float(x) + half]
        ys += [float(y) - float(size), float(y) + float(size)]
    for cx, cy, r in re.findall(r'<circle cx="([-\d.]+)" cy="([-\d.]+)" r="([\d.]+)"', svg):
        xs += [float(cx) - float(r), float(cx) + float(r)]
        ys += [float(cy) - float(r), float(cy) + float(r)]
    if not xs:
        return svg
    x0, y0, x1, y1 = min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin
    w, h = x1 - x0, y1 - y0
    return re.sub(r'<svg([^>]*?) width="[^"]*" height="[^"]*" viewBox="[^"]*"',
                  f'<svg\\1 width="{w:.2f}mm" height="{h:.2f}mm" viewBox="{x0:.3f} {y0:.3f} {w:.3f} {h:.3f}"',
                  svg, count=1)


def crop_to(svg: str, rect) -> str:
    """Override the SVG's viewBox with a hand-drawn rectangle (paper mm, x0, y0, x1, y1)."""
    try:
        x0, y0, x1, y1 = (float(v) for v in rect)
    except (TypeError, ValueError):
        return svg
    x0, x1 = sorted((x0, x1))
    y0, y1 = sorted((y0, y1))
    w, h = x1 - x0, y1 - y0
    if w <= 1e-9 or h <= 1e-9:
        return svg
    return re.sub(r'<svg([^>]*?) width="[^"]*" height="[^"]*" viewBox="[^"]*"',
                  f'<svg\\1 width="{w:.2f}mm" height="{h:.2f}mm" viewBox="{x0:.3f} {y0:.3f} {w:.3f} {h:.3f}"',
                  svg, count=1)


def detail_frame(f, drawing, s, svg: str) -> str:
    """Frame a detail: its plan's content in world metres (x, -y: SVG's y grows downward), the viewBox
    the region's bounding box in metres and the width/height the region at the detail's scale in mm,
    clipped to the region's polygon. The camera and the content are already at that scale, so text,
    pens and symbols keep their paper size."""
    region = s.get("region") or []
    storey = _storey(drawing, s)
    to_paper = paper_mapping(svg)
    if to_paper is None or storey is None or len(region) < 3:
        return svg
    scale = max(1, int(s.get("scale") or DETAIL_SCALE))
    k = scale / 1000.0  # paper mm at 1:scale -> the content's unit (metres)
    z = storey_elevation(storey)
    p00 = to_paper(0.0, 0.0, z)
    ox, oy = k * p00[0], k * p00[1]  # where the world's origin lands in the content's units
    xs = [k * to_paper(x, y, z)[0] for x, y in region]
    ys = [k * to_paper(x, y, z)[1] for x, y in region]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    if w < 1e-9 or h < 1e-9:
        return svg
    body = re.sub(r"^.*?<svg[^>]*>", "", svg, count=1, flags=re.DOTALL)
    body = body.rsplit("</svg>", 1)[0]
    # The region in world metres, y negated (the content's frame once the plan's offset is removed).
    poly = " ".join(f"{x:.4f},{-y:.4f}" for x, y in region)
    clip_id = f"kimbim-detail-{drawing.GlobalId}"
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:ifc="http://www.ifcopenshell.org/ns" '
            f'width="{w * 1000 / scale:.2f}mm" height="{h * 1000 / scale:.2f}mm" '
            f'viewBox="{min(x for x, _ in region):.4f} {-max(y for _, y in region):.4f} {w:.4f} {h:.4f}">\n'
            f'<defs><clipPath id="{clip_id}" clipPathUnits="userSpaceOnUse">'
            f'<polygon points="{poly}"/></clipPath></defs>\n'
            f'<g transform="translate({-ox:.6f} {-oy:.6f}) scale({k:.10g})">'
            f'<g clip-path="url(#{clip_id})">\n'
            + body + '\n</g></g>\n</svg>\n')


def generate(f, drawing, include=None, bounds=None, plan_symbols: bool = True,
             view_depth: float = PLAN_DEPTH, scope=None) -> tuple[str, dict]:
    """SVG of `drawing`: paper millimetres for plans, sections and elevations; for a detail, its
    content in metres framed by the region (see detail_frame). `f` may be changed (a snapshot):
    infinite ranges and template elevations are re-fitted to the model first. `include`: GlobalIds of
    the elements to draw (the visible ones); default all drawn elements. `bounds`: the model's
    (lo, hi) in metres, already computed by the caller; when None it is worked out here (the child
    sizes a subset file, where the full model is not present, so the caller passes the bounds)."""
    t0 = time.perf_counter()
    s = settings_of(drawing)
    detail = s is not None and s["kind"] == "detail"
    scale = max(1, int(s.get("scale") or (DETAIL_SCALE if detail else SCALE))) if s is not None else SCALE
    products = drawn_products(f)
    if s is not None and s["kind"] in ("plan", "detail"):
        # D91: an object's own depth below may reach further than the view's: open the camera for it.
        view_depth = max([view_depth, *(d for d in (element_view_depth(p) for p in products) if d is not None)])
    if s is not None:
        if s["auto"] or s["depth"] is None:
            place(f, drawing, s, bounds if bounds is not None else model_bounds(f), view_depth)
    if s is not None and s["kind"] in ("plan", "detail"):
        storey = _storey(drawing, s)
        symbols = symbol_objects(f, plan_symbols)  # D86: drawn from their plan symbol (overlay), not cut
        # D91: an element shows on its own level by default; a rule widens that (one up, all, a range).
        storeys = sorted(f.by_type("IfcBuildingStorey"), key=storey_elevation) if storey is not None else []
        products = [p for p in products if (storey is not None and shows_in_view(p, storey, storeys, view_depth))
                    and p.GlobalId not in symbols]
    if include is not None:
        wanted = set(include)
        products = [p for p in products if p.GlobalId in wanted]
    if scope is not None:  # W5.5: keep only the elements that intersect the scope box
        x0, y0, _z0, x1, y1, _z1 = (float(v) for v in scope)
        kept = []
        for product in products:
            b = _element_bounds(product)
            if b is not None and b[0] <= x1 and b[3] >= x0 and b[1] <= y1 and b[4] >= y0:
                kept.append(product)
        products = kept
    viewed = {}
    if s is not None and s["kind"] in ("section", "elevation"):
        # D426: objects with hand-drawn views are drawn from them (overlay), not by the hidden-line pass
        viewed = view_objects(f, products)
        products = [p for p in products if p.GlobalId not in viewed]
    gs = ifcopenshell.geom.settings(ELEMENT_HIERARCHY=True)
    # A detail or a drawing at another scale is drawn at that scale, so the page grows in mm.
    page = (f"{round(1189 * SCALE / scale)}x{round(841 * SCALE / scale)}"
            if scale != SCALE else "1189x841")
    opts = {
        "dimensionality": W.CURVES_SURFACES_AND_SOLIDS, "iterator-output": W.NATIVE,
        "apply-default-materials": True, "elevation-ref-guid": drawing.GlobalId,
        "svg-without-storeys": True, "svg-write-poly": True, "svg-xmlns": True,
        "svg-project": True, "bounds": page, "scale": str(1 / scale),
        "door-arcs": True, "svg-poly": False, "svg-prefilter": True, "svg-unify-inputs": False,
        # D73: projection lines grouped per element (styled by graphics.style_svg), no CSS
        "svg-segment-projection": True, "svg-no-css": True,
    }
    opts.update(_svg_overrides())  # KIMBIM_SVG_OPTS (JSON) for tuning the serializer's hidden-line pass
    for key, value in opts.items():
        gs.set(key, value)
    buffer = W.buffer()
    serializer = ifcopenshell.geom.serializers.svg(buffer, gs)
    serializer.setFile(f)
    t1 = time.perf_counter()
    it = ifcopenshell.geom.iterator(gs, f, multiprocessing.cpu_count(), include=products + [drawing])
    count = 0
    if it.initialize():
        while True:
            serializer.write(it.get())
            count += 1
            if not it.next():
                break
    t2 = time.perf_counter()
    serializer.finalize()
    t3 = time.perf_counter()
    svg = buffer.get_value()
    if s is not None:
        svg = overlay(f, drawing, s, svg, set(include) if include is not None else None, plan_symbols)
        if viewed:
            to_paper = paper_mapping(svg)
            parts = object_views(f, s, viewed, to_paper) if to_paper is not None else []
            if parts:
                group = ('<g class="kimbim-overlay" fill="none" stroke="#000000" stroke-width="0.18">\n'
                         + "\n".join(parts) + "\n</g>\n")
                svg = svg.replace("</svg>", group + "</svg>", 1)
    svg = detail_frame(f, drawing, s, svg) if detail else crop(svg)
    if not detail and s is not None and s.get("crop"):
        svg = crop_to(svg, s["crop"])
    return svg, {"elements": count, "prepare_s": round(t1 - t0, 3), "geometry_s": round(t2 - t1, 3),
                 "hlr_s": round(t3 - t2, 3), "total_s": round(time.perf_counter() - t0, 3)}


def _element_bounds(element) -> list | None:
    """World bounding box [x0, y0, z0, x1, y1, z1] of an element, or None."""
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


def _bounds_of(job) -> tuple | None:
    b = job.get("bounds") if isinstance(job, dict) else None
    return None if b is None else (np.array(b[0], dtype=float), np.array(b[1], dtype=float))


def _job(data) -> dict:
    """A generate request: {"drawing", "include", "bounds"}; a bare list is an older include-only job."""
    return data if isinstance(data, dict) else {"include": data}


def _one(f, job) -> dict:
    """Generate one drawing on the already-open model `f`; {ok, svg, timing} or {ok: false, error}."""
    try:
        drawing = f.by_guid(job["drawing"])
        svg, timing = _with_big_stack(lambda: generate(f, drawing, job.get("include"), _bounds_of(job),
                                                       bool(job.get("plan_symbols", True)),
                                                       float(job.get("view_depth", PLAN_DEPTH)),
                                                       job.get("scope")))
        return {"ok": True, "svg": svg, "timing": timing}
    except Exception as ex:  # report, never a traceback on the app's console
        return {"ok": False, "error": f"{type(ex).__name__}: {ex}"}


# The SVG serializer recurses through the hidden-line pass; on a large storey it overflows the ~1 MB
# stack of the main thread (0xC00000FD: the child dies with no output). A thread with a large stack
# fixes it; the C++ geometry threads are unaffected (only Python threads take threading.stack_size).
_STACK = 64 * 1024 * 1024


def _with_big_stack(fn):
    try:
        threading.stack_size(_STACK)
    except (ValueError, RuntimeError):
        return fn()  # the platform refuses: run inline and hope the drawing is small
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except BaseException as ex:  # noqa: BLE001 - re-raised on the caller's thread
            box["e"] = ex

    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    if "e" in box:
        raise box["e"]
    return box["v"]


def main(argv) -> int:
    if len(argv) > 1 and argv[1] == "--worker":  # one process, one open model, a request per line
        return worker(argv[2])
    try:
        f = ifcopenshell.open(argv[1])
        job = {"drawing": argv[2]}
        if len(argv) > 3:
            with open(argv[3], encoding="utf-8") as fh:
                job.update(_job(json.load(fh)))
        out = _one(f, job)
    except Exception as ex:  # report, never a traceback on the app's console
        out = {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    sys.stdout.write(json.dumps(out))
    return 0


def worker(path: str) -> int:
    """Long-lived generator (D60): open the snapshot once, then one drawing request per input line.
    Re-opening the model for every drawing cost seconds on real files; the process and the model stay."""
    try:
        f = ifcopenshell.open(path)
    except Exception as ex:
        sys.stdout.write(json.dumps({"ok": False, "error": f"{type(ex).__name__}: {ex}"}) + "\n")
        sys.stdout.flush()
        return 1
    sys.stdout.write(json.dumps({"ok": True, "ready": True}) + "\n")  # ack: the model is open
    sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            job = json.loads(line)
        except ValueError:
            continue
        if job.get("op") == "stop":
            break
        sys.stdout.write(json.dumps(_one(f, job)) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
