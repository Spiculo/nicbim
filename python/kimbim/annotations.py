# SPDX-License-Identifier: GPL-3.0-or-later
"""Plan annotations (owner feedback, Slice 13): text labels, linear dimensions and marks.

Each is an IfcAnnotation on a level with a 2D representation in the Plan/Annotation/PLAN_VIEW
context (text literals, polylines, a circle), so other IFC tools see them. NicBim also keeps what
it needs to draw and edit them in a property set (kind, text, points relative to the annotation's
placement), so moving the annotation is the generic placement move. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import drafting as D
from . import drawgen as G
from . import layers
from . import settings
from . import symbols as S

PSET = "KIMBIM_Annotation"
SKETCH_PSET = "KIMBIM_Sketch"
# Kind -> (fewest points, most points); None = no limit. A dimension is a chain: the measured points,
# then a point the dimension line passes through. A leader: arrow tip, bends, then where the text sits.
KINDS = {"text": (1, 1), "dimension": (3, None), "mark": (1, 1), "leader": (2, None),
         # a detail marker (drawings.create_detail): its bubble and the region point its leader reaches
         "detail": (2, 2),
         # 2D drafting (D84, module drafting): a line, a polyline, an arc (start, a point on it, end), a
         # circle (centre, a point on it), a fill (its outline)
         "line": (2, 2), "polyline": (2, None), "arc": (3, 3), "circle": (2, 2), "fill": (3, None),
         "spline": (2, None),  # D98: a smooth curve through its points
         # the annotation pack (D87, module symbols): tags, north arrows, scale bars, revision clouds,
         # angle, radius, diameter, level and spot-elevation dimensions
         **S.POINTS}
EXTRA = D.EXTRA + S.EXTRA + ("Drawing", "AreaBoundary", "OnlyInDrawing", "InView")  # pset keys beside Kind/Text/Points/Size/Pen
TEXT_SIZE = 2.5  # millimetres on paper (Slice 15: text size in paper units, doc 13)
DRAWING_SCALE = 100  # 1:100 until drawings get a scale setting
MARK_RADIUS = 0.4  # metres


def _context():
    f = B._model
    context = ifcopenshell.util.representation.get_context(f, "Plan", "Annotation", "PLAN_VIEW")
    if context is None:
        plan = ifcopenshell.util.representation.get_context(f, "Plan") or \
            ifcopenshell.api.context.add_context(f, context_type="Plan")
        context = ifcopenshell.api.context.add_context(f, context_type="Plan", context_identifier="Annotation",
                                                       target_view="PLAN_VIEW", parent=plan)
    return context


def _projected(points):
    """A dimension chain's measured points projected on its dimension line (parallel to first-last,
    through the last point given), local metres."""
    *measured, (ox, oy) = points
    (ax, ay), (bx, by) = measured[0], measured[-1]
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    off = (ox - ax) * nx + (oy - ay) * ny
    return measured, [(px + nx * (off - ((px - ax) * nx + (py - ay) * ny)), py + ny * (off - ((px - ax) * nx + (py - ay) * ny)))
                      for px, py in measured]


def _measure(points) -> str:
    """Each segment of the chain, as measured along the dimension line, in the project's length unit."""
    from .settings import format_length

    _, on_line = _projected(points)
    return " ".join(format_length(math.dist(p, q), unit=False) for p, q in zip(on_line, on_line[1:]))


def _dimension_lines(points):
    """Local metres: the extension lines, the dimension line, and the middle of each segment."""
    measured, on_line = _projected(points)
    lines = [[p, q] for p, q in zip(measured, on_line)] + [[on_line[0], on_line[-1]]]
    middles = [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(on_line, on_line[1:])]
    return lines, middles


def _representation(kind, text, points, size=TEXT_SIZE, data=None):
    """The IFC 2D representation (project units), points in local metres. Text boxes are as high as
    the text prints at the drawing scale (size mm on paper). `data`: a drafting shape's pset values."""
    f = B._model
    s = A._scale()
    height = size * DRAWING_SCALE / 1000.0  # metres in the model

    def pt(p):
        return f.createIfcCartesianPoint((float(p[0] / s), float(p[1] / s)))

    def literal(at, value):
        placement = f.createIfcAxis2Placement2D(pt(at), None)
        extent = f.createIfcPlanarExtent(height * max(len(value), 1) * 0.6 / s, height / s)
        return f.createIfcTextLiteralWithExtent(value, placement, "RIGHT", extent, "bottom-left")

    items = []
    if kind in S.KINDS:
        if kind == "tag":
            from . import tags

            data = tags.effective(data or {})
        geom = S.geometry(kind, points, text or S.measured_text(kind, points), size, data or {},
                          DRAWING_SCALE / 1000.0, S.true_north())
        items += S.ifc_items(f, geom, pt, literal)
    elif kind in D.KINDS:
        items += D.ifc_items(f, kind, points, data or {}, pt, s, DRAWING_SCALE / 1000.0, D.current_pens())
        if kind == "fill" and (data or {}).get("ShowArea"):
            items.append(literal(D.centroid(points), D.area_text(D.area(points))))
    elif kind == "text":
        items.append(literal(points[0], text))
    elif kind == "dimension":
        lines, middles = _dimension_lines(points)
        items += [f.createIfcPolyline([pt(a), pt(b)]) for a, b in lines]
        for middle, label in zip(middles, G.segment_labels(text, len(middles))):
            items.append(literal(middle, label))
    elif kind == "leader":
        items.append(f.createIfcPolyline([pt(p) for p in points]))
        items.append(literal(points[-1], text))
    elif kind == "detail":  # a detail marker: the bubble, the leader to its region and the number
        items.append(f.createIfcCircle(f.createIfcAxis2Placement2D(pt(points[0]), None), MARK_RADIUS / s))
        if len(points) >= 2:
            items.append(f.createIfcPolyline([pt(p) for p in points]))
        items.append(literal(points[0], text))
    else:  # mark
        items.append(f.createIfcCircle(f.createIfcAxis2Placement2D(pt(points[0]), None), MARK_RADIUS / s))
        items.append(literal(points[0], text))
    return f.createIfcShapeRepresentation(_context(), "Annotation", "Annotation2D", items)


def _set(annotation, kind, text, local, size=None, pen=None, extra=None):
    """`pen`: the annotation's pen (D73); None keeps the one it has (if any). `extra`: drafting
    values (drafting.EXTRA) to change; the others are kept."""
    f = B._model
    old_data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
    if size is None:
        size = float(old_data.get("Size") or TEXT_SIZE)
    if pen is None:
        pen = _pen(old_data)
    extra = {**{k: old_data[k] for k in EXTRA if k in old_data}, **(extra or {})}
    old = list(annotation.Representation.Representations) if annotation.Representation else []
    new = _representation(kind, text, local, size, {**extra, "Pen": pen})
    for rep in old:
        layers.carry_layers(rep, new)
        ifcopenshell.api.geometry.unassign_representation(f, product=annotation, representation=rep)
        ifcopenshell.api.geometry.remove_representation(f, representation=rep)
    ifcopenshell.api.geometry.assign_representation(f, product=annotation, representation=new)
    pset = ifcopenshell.util.element.get_pset(annotation, PSET)
    pset = f.by_id(pset["id"]) if pset else ifcopenshell.api.pset.add_pset(f, product=annotation, name=PSET)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
        "Kind": kind, "Text": text, "Points": json.dumps([[round(x, 6), round(y, 6)] for x, y in local]),
        "Size": float(size), **({"Pen": int(pen)} if pen is not None else {}), **extra})


def _pen(data: dict):
    pen = data.get("Pen")
    return pen if isinstance(pen, int) and not isinstance(pen, bool) and 1 <= pen <= 255 else None


def _read(annotation):
    data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
    if data.get("Kind") not in KINDS:
        return None
    try:
        local = json.loads(data.get("Points") or "[]")
    except ValueError:
        return None
    return data["Kind"], data.get("Text") or "", local, float(data.get("Size") or TEXT_SIZE), _pen(data)


def add_annotation(storey_guid: str, kind: str, points_json: str, text: str) -> str:
    """Add a text label (1 point), a dimension chain (the points to measure, then a point the
    dimension line passes through; it measures itself), a mark (centre + tag) or a leader (arrow tip,
    bends, text position) on a level. Points in world metres."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    if kind not in KINDS or kind in D.KINDS or kind in S.KINDS or kind == "detail":
        # detail markers are drawings.create_detail's (they link a drawing)
        return A._fail(f"unknown annotation kind {kind}")
    try:
        points = [(float(x), float(y)) for x, y in json.loads(points_json)]
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad points: {ex}")
    fewest, most = KINDS[kind]
    if len(points) < fewest or (most is not None and len(points) > most):
        return A._fail(f"a {kind} needs {fewest} point(s)" if fewest == most else f"a {kind} needs at least {fewest} points")
    text = (text or "").strip()
    if kind == "dimension":
        if math.dist(points[0], points[-2]) < 1e-6:
            return A._fail("a dimension needs two different points")
        text = text or None
    elif not text:
        return A._fail("type the text")
    origin = points[0]
    local = [(x - origin[0], y - origin[1]) for x, y in points]
    if kind == "dimension" and text is None:
        text = _measure(local)
    made = {}

    def action():
        annotation = _new(storey, kind, text, origin, local)
        made["guid"] = annotation.GlobalId
        return 1, [annotation.GlobalId], []

    r = B._run(action)
    return B._dump({**r, "guid": made["guid"]})


def _new(storey, kind: str, text: str, origin, local):
    """Inside an action: an annotation on a level at `origin` (world metres), its points relative to it."""
    f = B._model
    annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=text[:60])
    annotation.ObjectType = kind.upper()
    ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=storey)
    matrix = np.eye(4)
    matrix[0][3], matrix[1][3], matrix[2][3] = origin[0], origin[1], A._elevation(storey)
    ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=matrix, is_si=True)
    _set(annotation, kind, text, local, pen=settings.current().get("current_pen"))
    layers.assign_active(annotation)
    return annotation


def auto_dimension(guids_json: str, offset=0.8) -> str:
    """Archicad's Automatic Dimensioning (D98): a dimension chain along each selected straight wall's
    first-layer face (its outside, by the composites' convention), through its ends and its doors' and
    windows' edges, the dimension line `offset` metres out from that face (one undo step)."""
    from . import curved_walls, materials

    if B._model is None:
        return A._fail("no model open")
    try:
        offset = float(offset)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    walls = [w for w in B._elements(guids_json) if w.is_a("IfcWall") and A._axis_world(w) is not None
             and not curved_walls.is_curved(w)]
    if not walls:
        return A._fail("select straight walls to dimension")
    chains = []
    for w in walls:
        a, b = (np.array(p, dtype=float) for p in A._axis_world(w))
        u = (b - a) / np.linalg.norm(b - a)
        left = np.array([-u[1], u[0]])
        bands = materials.layer_bands(w)
        if bands is not None:
            sides = bands["bounds"]
            outside, inside = sides[0], sides[-1]
        else:
            centre, t = A._body_centre(w), A._thickness(A._layer_set(w)) if A._layer_set(w) else 0.0
            outside, inside = centre - t / 2, centre + t / 2
        out = 1.0 if outside >= inside else -1.0  # which way is out, across the axis
        stops = [0.0, float(np.linalg.norm(b - a))]
        for fill, _opening, along, width in _fills(w):
            stops += [along - width / 2, along + width / 2]
        stops = sorted({round(x, 6) for x in stops})
        face = [tuple(a + u * x + left * outside) for x in stops]
        through = tuple(a + u * stops[0] + left * (outside + out * offset))
        storey = ifcopenshell.util.element.get_container(w)
        chains.append((storey, face + [through]))
    made = []

    def action():
        for storey, points in chains:
            origin = points[0]
            local = [(x - origin[0], y - origin[1]) for x, y in points]
            made.append(_new(storey, "dimension", _measure(local), origin, local).GlobalId)
        return len(made), list(made), []

    r = B._run(action)
    return B._dump({**r, "guids": made})


def overall_dimension(guids_json: str, offset=0.8, axis: str = "auto") -> str:
    """One overall dimension across the selection's combined plan bounds (D158): along `x`, `y` or
    `auto` (the longer side), the dimension line `offset` metres outside the bounds. One undo step."""
    from . import editing

    if B._model is None:
        return A._fail("no model open")
    try:
        offset = float(offset)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    if axis not in ("auto", "x", "y"):
        return A._fail("axis must be x, y or auto")
    elements = [e for e in B._elements(guids_json) if e.is_a("IfcProduct")]
    if not elements:
        return A._fail("select elements to dimension")
    lo = hi = None
    for e in elements:
        bounds = editing._element_bounds(e)
        if bounds is None:
            continue
        mn, mx = bounds
        lo = mn if lo is None else np.minimum(lo, mn)
        hi = mx if hi is None else np.maximum(hi, mx)
    if lo is None:
        return A._fail("the selection has no shape")
    if axis == "auto":
        axis = "x" if hi[0] - lo[0] >= hi[1] - lo[1] else "y"
    if axis == "x":
        p0, p1 = (float(lo[0]), float(hi[1])), (float(hi[0]), float(hi[1]))
        through = (p0[0], p0[1] + offset)
    else:
        p0, p1 = (float(hi[0]), float(lo[1])), (float(hi[0]), float(hi[1]))
        through = (p0[0] + offset, p0[1])
    storey = ifcopenshell.util.element.get_container(elements[0])
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("the selection is not on a level")
    points = [p0, p1, through]
    made = {}

    def action():
        origin = points[0]
        local = [(x - origin[0], y - origin[1]) for x, y in points]
        made["annotation"] = _new(storey, "dimension", _measure(local), origin, local)
        return 1, [made["annotation"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["annotation"].GlobalId, "axis": axis})


def grid_dimension(storey_guid: str, offset=0.8, axis: str = "auto") -> str:
    """A dimension chain between the level's grid axes (D166): along X (vertical axes), Y (horizontal
    axes) or auto (the direction with more axes), the line `offset` metres outside the grid. One undo
    step."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    try:
        offset = float(offset)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    if axis not in ("auto", "x", "y"):
        return A._fail("axis must be x, y or auto")
    grid = A._grid_lines(storey)
    if len(grid) < 2:
        return A._fail("the level has no grid to dimension")
    vertical = sorted({round((g["x1"] + g["x2"]) / 2, 6) for g in grid if abs(g["x2"] - g["x1"]) < 1e-6})
    horizontal = sorted({round((g["y1"] + g["y2"]) / 2, 6) for g in grid if abs(g["y2"] - g["y1"]) < 1e-6})
    if axis == "auto":
        axis = "x" if len(vertical) >= len(horizontal) else "y"
    stops = vertical if axis == "x" else horizontal
    if len(stops) < 2:
        return A._fail(f"the level has no grid axes across {axis.upper()}")
    rise = max(max(g["y1"], g["y2"]) for g in grid)
    reach = max(max(g["x1"], g["x2"]) for g in grid)
    if axis == "x":
        points = [(x, rise) for x in stops] + [(stops[0], rise + offset)]
    else:
        points = [(reach, y) for y in stops] + [(reach + offset, stops[0])]
    origin = points[0]
    local = [(x - origin[0], y - origin[1]) for x, y in points]
    made = {}

    def action():
        made["annotation"] = _new(storey, "dimension", _measure(local), origin, local)
        return 1, [made["annotation"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["annotation"].GlobalId, "axis": axis, "labels": len(stops) - 1})


def _fills(wall):
    """(door/window, opening, along, width) in a wall."""
    out = []
    for rel in getattr(wall, "HasOpenings", ()) or ():
        opening = rel.RelatedOpeningElement
        for fill in getattr(opening, "HasFillings", ()) or ():
            info = A._opening_info(fill.RelatedBuildingElement)
            if info is not None:
                out.append((fill.RelatedBuildingElement, opening, info[2], info[3]))
    return out


def annotations(storey_guid: str) -> str:
    """The annotations on a level, in world metres (or in the plane's coordinates on a tilted sketch)."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    out = []
    plane = _sketch_plane(storey) if storey is not None else None
    if storey is not None:
        s = A._scale()
        north = S.true_north()
        for a in B._model.by_type("IfcAnnotation"):  # few; a level can hold 100k elements
            if a.ObjectPlacement is None or ifcopenshell.util.element.get_container(a) != storey:
                continue
            data = _read(a)
            if data is None:
                continue
            kind, text, local, size, pen = data
            if plane is not None:
                points = [[round(float(x), 6), round(float(y), 6)] for x, y in local]
            else:
                m = ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement)
                points = []
                for x, y in local:
                    w = m @ np.array([x / s, y / s, 0.0, 1.0])
                    points.append([round(float(w[0] * s), 6), round(float(w[1] * s), 6)])
            if kind in ("level", "spot", "coordinate") and extra_of(a).get("Auto") and points:
                # D92: an automatic elevation follows the project's reference without a model edit.
                text = (S.coordinate_text(points[0][0], points[0][1]) if kind == "coordinate"
                        else S.elevation_text(S.elevation_at(storey, points[0]), storey))
            boundary_guid = extra_of(a).get("AreaBoundary")
            if boundary_guid and kind == "text":  # W12.2: an area tag follows its boundary
                boundary = A._by_guid(boundary_guid)
                if boundary is not None:
                    from . import areas

                    if len(world_points(boundary)) >= 3:
                        text = areas.tag_text(boundary)
            item = {"guid": a.GlobalId, "kind": kind, "text": text, "points": points, "size": size, "pen": pen}
            if kind == "detail":  # the drawing its marker calls out (drawings.create_detail)
                item["drawing"] = extra_of(a).get("Drawing") or ""
            if kind in D.KINDS:
                item.update(D.shape_data(kind, points, extra_of(a), DRAWING_SCALE / 1000.0))
                item["rect"] = bool(extra_of(a).get("Rect"))  # D92: a rectangle stays a rectangle
                item["closed"] = kind == "fill" or bool(extra_of(a).get("Closed"))  # D98: its last edge too
                item["bulges"] = D._bulges(extra_of(a))  # D218: curved edges for the grips
            elif kind in S.KINDS:  # D87: what to draw, from the same description as the drawings
                item.update(S.round_geometry(S.geometry(kind, points, text or S.measured_text(kind, points), size,
                                                        extra_of(a, effective=True), DRAWING_SCALE / 1000.0, north)))
                item["symbol"] = True
            out.append(item)
    return B._dump({"annotations": out, **({"plane": plane} if plane is not None else {})})


def set_annotation_text(guid: str, text: str) -> str:
    a = A._by_guid(guid) if B._model is not None else None
    data = _read(a) if a is not None and a.is_a("IfcAnnotation") else None
    if data is None:
        return A._fail("not an annotation")
    kind, _, local, _size, _pen_no = data
    text = (text or "").strip()
    if kind == "dimension" and not text:
        text = _measure(local)  # an emptied dimension text measures again
    extra = None
    if kind in ("level", "spot", "coordinate"):  # D87: emptied, it measures (and keeps measuring) again
        extra = {"Auto": not text}
        if not text:
            storey = ifcopenshell.util.element.get_container(a)
            point = world_points(a)[0]
            text = (S.coordinate_text(point[0], point[1]) if kind == "coordinate"
                    else S.elevation_text(S.elevation_at(storey, point), storey))
    if not text and kind not in ("angle", "radius", "diameter", "cloud", "tag"):
        return A._fail("type the text")
    if kind == "tag":
        return A._fail("a tag shows its element's values: change its template")

    def action():
        _set(a, kind, text, local, extra=extra)
        a.Name = (text or S.NAMES.get(kind, kind))[:60]
        return 1, [a.GlobalId], []

    return B._dump(B._run(action, affects_drawings=not extra_of(a).get("InView")))


def set_annotation_size(guid: str, size) -> str:
    """Text size in millimetres on paper (the printed height at the drawing scale)."""
    a = A._by_guid(guid) if B._model is not None else None
    data = _read(a) if a is not None and a.is_a("IfcAnnotation") else None
    if data is None:
        return A._fail("not an annotation")
    try:
        size = float(size)
    except (TypeError, ValueError):
        return A._fail("bad size")
    if not 0.5 <= size <= 50:
        return A._fail("the size must be between 0.5 and 50 mm")
    kind, text, local, _, _pen_no = data

    def action():
        _set(a, kind, text, local, size)
        return 1, [a.GlobalId], []

    return B._dump(B._run(action, affects_drawings=not extra_of(a).get("InView")))


def set_annotation_pen(guid: str, pen) -> str:
    """The annotation's pen (D73): its lines and text take that pen's colour and weight."""
    a = A._by_guid(guid) if B._model is not None else None
    data = _read(a) if a is not None and a.is_a("IfcAnnotation") else None
    if data is None:
        return A._fail("not an annotation")
    try:
        pen = int(pen)
    except (TypeError, ValueError):
        return A._fail("pens are 1-255")
    if not 1 <= pen <= 255:
        return A._fail("pens are 1-255")
    kind, text, local, size, _ = data

    def action():
        _set(a, kind, text, local, size, pen)
        return 1, [a.GlobalId], []

    return B._dump(B._run(action, affects_drawings=not extra_of(a).get("InView")))


def set_annotation_font(guid: str, font: str) -> str:
    """The annotation's font (D419): a font role of the project ("body", "heading", its own) or a family
    name. Empty returns it to the body font."""
    a = A._by_guid(guid) if B._model is not None else None
    data = _read(a) if a is not None and a.is_a("IfcAnnotation") else None
    if data is None:
        return A._fail("not an annotation")
    from . import fonts

    value = str(font or "").strip()
    if value and (len(value) > 100 or fonts._BAD_FAMILY.search(value)):
        return A._fail("a font is one role or family name, without quotes or commas")

    def action():
        pset = ifcopenshell.util.element.get_pset(a, PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=B._model.by_id(pset["id"]), properties={"Font": value or None})
        return 1, [a.GlobalId], []

    return B._dump(B._run(action))


# ---------------------------------------------------------------- shared with drafting (D84) and editing

def extra_of(annotation, effective: bool = False) -> dict:
    """A drafting shape's or symbol's own values (drafting.EXTRA, symbols.EXTRA) from its property set.
    `effective`: a tag's template and shape filled in from its style (D87)."""
    data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
    out = {k: data[k] for k in EXTRA if k in data}
    if effective and data.get("Kind") == "tag":
        from . import tags

        out = tags.effective(out)
    return out


def on_level(storey_guid: str) -> list:
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None:
        return []
    return [a for a in B._model.by_type("IfcAnnotation")
            if a.ObjectPlacement is not None and ifcopenshell.util.element.get_container(a) == storey]


def world_points(annotation) -> list:
    """The annotation's points in world metres."""
    data = _read(annotation)
    if data is None:
        return []
    s = A._scale()
    m = ifcopenshell.util.placement.get_local_placement(annotation.ObjectPlacement)
    out = []
    for x, y in data[2]:
        w = m @ np.array([x / s, y / s, 0.0, 1.0])
        out.append([float(w[0] * s), float(w[1] * s)])
    return out


def _place_at(annotation, origin):
    """Inside an action: an unrotated placement at `origin` (world metres), at its level's height."""
    m = ifcopenshell.util.placement.get_local_placement(annotation.ObjectPlacement)
    matrix = np.eye(4)
    matrix[0][3], matrix[1][3] = origin[0], origin[1]
    matrix[2][3] = float(m[2][3]) * A._scale()
    ifcopenshell.api.geometry.edit_object_placement(B._model, product=annotation, matrix=matrix, is_si=True)


def replace_points(annotation, points, extra=None):
    """Inside an action: new world points (metres) for an annotation, keeping its kind, text and
    style; it is placed (unrotated) at the first point. `extra`: drafting values to change."""
    kind, text, _local, size, pen = _read(annotation)
    origin = points[0]
    _place_at(annotation, origin)
    _set(annotation, kind, text, [(x - origin[0], y - origin[1]) for x, y in points], size, pen, extra)


def rebuild(annotation):
    """Inside an action: the representation again from the property set (a copy has none: copy_class
    copies the property sets, not the shapes)."""
    data = _read(annotation)
    if data is not None:
        kind, text, local, size, pen = data
        _set(annotation, kind, text, local, size, pen)


def mirror(annotation, point) -> bool:
    """Inside an action: reflect an annotation's points with `point` (a function on world metres);
    False if it is not one of NicBim's annotations."""
    if _read(annotation) is None:
        return False
    replace_points(annotation, [tuple(float(v) for v in point(p)) for p in world_points(annotation)])
    return True


def shape_in_action(storey, kind: str, points, extra: dict, pen=None, name: str = "", text: str = "",
                    size=None):
    """Inside an action: create a drafting shape/free text on `storey` (world metres), no new undo
    step. Returns the annotation."""
    f = B._model
    origin = points[0]
    local = [(x - origin[0], y - origin[1]) for x, y in points]
    annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation",
                                                     name=(name or kind.capitalize())[:60])
    annotation.ObjectType = kind.upper()
    ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=storey)
    matrix = np.eye(4)
    matrix[0][3], matrix[1][3], matrix[2][3] = origin[0], origin[1], A._elevation(storey)
    ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=matrix, is_si=True)
    _set(annotation, kind, text, local, size=size,
         pen=pen if pen is not None else settings.current().get("current_pen"), extra=extra)
    from . import layers

    layers.assign_active(annotation)
    return annotation


def _sketch_plane(storey):
    """A sketch's plane, or None for a level or a horizontal sketch."""
    data = ifcopenshell.util.element.get_psets(storey).get(SKETCH_PSET, {})
    if not data.get("IsSketch"):
        return None
    try:
        plane = json.loads(data.get("Plane") or "{}")
    except ValueError:
        return None
    normal = plane.get("normal") or [0.0, 0.0, 1.0]
    return plane if len(normal) == 3 and abs(float(normal[2])) < 0.99 else None


def _plane_matrix(plane) -> np.ndarray:
    matrix = np.eye(4)
    matrix[:3, 0] = plane.get("x") or [1.0, 0.0, 0.0]
    matrix[:3, 1] = plane.get("y") or [0.0, 1.0, 0.0]
    matrix[:3, 2] = plane.get("normal") or [0.0, 0.0, 1.0]
    matrix[:3, 3] = plane.get("origin") or [0.0, 0.0, 0.0]
    return matrix


def add_shape(storey, kind: str, points, extra: dict, pen=None, text: str = "", name: str = "") -> str:
    """A drafting shape (drafting.add_drafting has checked it) or a symbol (symbols.add_symbol) on a
    level; world metres. On a tilted/vertical sketch the points are plane coordinates and the annotation
    is placed with the plane's matrix."""
    plane = _sketch_plane(storey)
    if plane is not None:
        local = [(x, y) for x, y in points]
        matrix = _plane_matrix(plane)
    else:
        origin = points[0]
        local = [(x - origin[0], y - origin[1]) for x, y in points]
        matrix = np.eye(4)
        matrix[0][3], matrix[1][3], matrix[2][3] = origin[0], origin[1], A._elevation(storey)
    made = {}

    def action():
        f = B._model
        annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation",
                                                         name=(name or kind.capitalize())[:60])
        annotation.ObjectType = kind.upper()
        ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=matrix, is_si=True)
        _set(annotation, kind, text, local, pen=pen if pen is not None else settings.current().get("current_pen"),
             extra=extra)
        layers.assign_active(annotation)
        made["guid"] = annotation.GlobalId
        return 1, [annotation.GlobalId], []

    r = B._run(action)
    return B._dump({**r, "guid": made["guid"]})
