# SPDX-License-Identifier: GPL-3.0-or-later
"""2D drawing on sections, elevations and 3D documents (D393): lines, polylines, rectangles, arcs, circles,
fills, text, dimensions and leaders drawn on the view itself, as a facade is finished by hand.

Each is an IfcAnnotation like the ones of a plan (annotations, drafting), placed on the drawing's plane
instead of on a level, so an IFC viewer shows it standing in front of the facade. It belongs to one drawing
(KIMBIM_Annotation.OnlyInDrawing) and to the building, not to a level: plans never show it.

View coordinates are metres on the drawing's plane: `u` to the right and `v` up, both measured from the
world's origin (for an upright section or elevation `v` is the elevation above the project's zero). They do not depend
on the marker's ends, so a template elevation that follows the model keeps its 2D elements in place.

An edit here does not change what the model's hidden-line pass draws, so the drawing is not generated again:
`redraw_view_drawing` puts the 2D elements on the linework it already has.
"""
from __future__ import annotations

import hashlib
import json
import math
import re

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import drafting as D
from . import drawgen as G

VIEW_KINDS = ("section", "elevation", "3d")
NOTES = ("text", "dimension", "leader")
TAG = "VIEW_TAG"  # ObjectType of a text or leader that shows an element's data (D401)
OWNER = "OnlyInDrawing"


# ---------------------------------------------------------------- the drawing's plane

def _view(drawing_guid: str):
    """(drawing, settings) of a section, elevation or 3D document, or an error string."""
    drawing = A._by_guid(drawing_guid) if B._model is not None else None
    s = G.settings_of(drawing) if drawing is not None and G.is_drawing(drawing) else None
    if s is None:
        return "not a drawing"
    if s["kind"] not in VIEW_KINDS:
        return "draw on a floor plan or a detail in the plan view of its level"
    return drawing, s


def axes(s: dict) -> np.ndarray:
    """The drawing plane as a 4x4 matrix (world metres): right, up, towards the viewer, a point on it."""
    m = np.eye(4)
    if s["kind"] == "3d":
        return G.axonometric_camera(s.get("direction"), s.get("up"), (np.zeros(3), np.zeros(3)))[0]
    m, _size = G.camera(s["points"], s["look"], (np.zeros(3), np.zeros(3)), 0.0, s.get("tilt", 0.0))
    m[2][3] = 0.0
    return m


def _placement(m: np.ndarray, u: float, v: float) -> np.ndarray:
    """Where the view point (u, v) is in the world, on the plane `m`, with the plane's axes."""
    out = m.copy()
    x, y, z = m[:3, 0], m[:3, 1], m[:3, 2]
    out[:3, 3] = x * u + y * v + z * float(z @ m[:3, 3])
    return out


def to_view(m: np.ndarray, p) -> list:
    """A world point (three numbers) in view coordinates; two numbers are view coordinates already."""
    if len(p) == 2:
        return [float(p[0]), float(p[1])]
    w = np.array([float(v) for v in p])
    return [float(m[:3, 0] @ w), float(m[:3, 1] @ w)]


def _view_points(annotation, local) -> list:
    """View coordinates of an annotation's points, from its own placement (right and up are its axes)."""
    s = A._scale()
    m = ifcopenshell.util.placement.get_local_placement(annotation.ObjectPlacement)
    o = m[:3, 3] * s
    u, v = float(m[:3, 0] @ o), float(m[:3, 1] @ o)
    return [[u + float(x), v + float(y)] for x, y in local]


def _paper(svg: str):
    """View coordinates -> paper millimetres of the drawing in `svg`, or None when nothing was drawn."""
    found = re.search(r'class="section"[^>]*?ifc:plane="([^"]+)"[^>]*?ifc:matrix3="([^"]+)"', svg)
    if found is None:
        return None
    plane = np.array(json.loads(found.group(1)), dtype=float)
    m3 = np.array(json.loads(found.group(2)), dtype=float)
    u0, v0 = float(plane[:3, 0] @ plane[:3, 3]), float(plane[:3, 1] @ plane[:3, 3])

    def paper(p):
        q = m3 @ np.array([p[0] - u0, -(p[1] - v0), 1.0])
        return float(q[0]), float(q[1])

    return paper


# ---------------------------------------------------------------- the elements

def in_view(annotation) -> bool:
    """Whether a 2D element is drawn on a view's plane (its edits leave every generated drawing valid)."""
    data = ifcopenshell.util.element.get_pset(annotation, "KIMBIM_Annotation") or {}
    return bool(data.get("InView"))


def _all() -> list:
    out = []
    for pset in B._model.by_type("IfcPropertySet"):  # few have it; a model can hold 100k elements
        if pset.Name == "KIMBIM_Annotation" and any(p.Name == "InView" for p in pset.HasProperties or ()):
            out += [e for e in B._pset_users(pset) if e.is_a("IfcAnnotation")]
    return out


def owned(drawing) -> list:
    """The 2D elements drawn on a drawing; a dependent view (W5.6) shows its parent's too."""
    owners = {drawing.GlobalId}
    parent = (ifcopenshell.util.element.get_pset(drawing, G.PSET) or {}).get("Parent")
    if parent:
        owners.add(str(parent))
    return sorted((a for a in _all() if D.owner_drawing(a) in owners), key=lambda a: a.id())


def drawn_on(drawing_guid: str) -> list:
    """The 2D elements that belong to this drawing itself."""
    return [a for a in _all() if D.owner_drawing(a) == drawing_guid]


def digests() -> dict:
    """{drawing GlobalId: a text that changes when its 2D elements do}: the app redraws the open ones."""
    from . import annotations as N

    out: dict = {}
    for a in sorted(_all(), key=lambda a: a.id()):
        data = ifcopenshell.util.element.get_pset(a, N.PSET) or {}
        m = ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement)
        row = json.dumps([a.GlobalId, sorted((k, str(v)) for k, v in data.items()), m[:3, 3].round(6).tolist()])
        out.setdefault(data.get(OWNER), hashlib.sha1()).update(row.encode())
    return {k: h.hexdigest() for k, h in out.items()}


def add_view_annotation(drawing_guid: str, kind: str, points_json: str, text: str = "", options_json: str = "",
                        tag: dict | None = None) -> str:
    """Draw on a section, elevation or 3D document: `kind` is line, polyline, rectangle, arc, circle, fill or
    spline (the points and options of add_drafting), text (one point), dimension (the points to measure, then
    one the dimension line passes through) or leader (arrow tip, bends, text position). Points are view
    coordinates [u, v] in metres, or world points [x, y, z], which are projected on the drawing. `tag`: what tag_on_view stores ({extra, size}). One undo step."""
    from . import annotations as N
    from . import layers, settings

    tag = tag or {}
    found = _view(drawing_guid)
    if isinstance(found, str):
        return A._fail(found)
    drawing, s = found
    o = D._options(options_json)
    if o is None:
        return A._fail("bad options")
    if (err := D._style_error(o)) is not None:
        return A._fail(err)
    plane = axes(s)
    try:
        points = [tuple(to_view(plane, p)) for p in json.loads(points_json)]
        if not all(math.isfinite(c) for p in points for c in p):
            raise ValueError("points are finite numbers")
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad points: {ex}")
    text = (text or "").strip()
    extra: dict = {}
    if kind in NOTES:
        fewest, most = N.KINDS[kind]
        if len(points) < fewest or (most is not None and len(points) > most):
            return A._fail(f"a {kind} needs {fewest} point(s)" if fewest == most else f"a {kind} needs at least {fewest} points")
        if kind == "dimension":
            if math.dist(points[0], points[-2]) < 1e-6:
                return A._fail("a dimension needs two different points")
        elif not text:
            return A._fail("type the text")
    else:
        shape = D._shape(kind, points, o)
        if isinstance(shape, str):
            return A._fail(shape)
        kind, points, extra = shape
        if kind == "fill" and o.get("holes"):
            u, v = points[0]
            extra["Holes"] = json.dumps([[[round(float(x) - u, 6), round(float(y) - v, 6)] for x, y in ring]
                                         for ring in o["holes"]], separators=(",", ":"))
        if kind == "fill":
            extra = {"Pattern": "Solid", "BackgroundPen": 0, "ShowArea": False, **extra}
        extra.setdefault("LineType", "Solid")
    u, v = points[0]
    local = [(x - u, y - v) for x, y in points]
    if kind == "dimension" and not text:
        text = N._measure(local)
    made = {}

    def action():
        f = B._model
        a = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=(text or kind.capitalize())[:60])
        a.ObjectType = TAG if tag else kind.upper()
        home = next(iter(f.by_type("IfcBuilding") or f.by_type("IfcSite")), None)
        if home is not None:
            ifcopenshell.api.spatial.assign_container(f, products=[a], relating_structure=home)
        ifcopenshell.api.geometry.edit_object_placement(f, product=a, matrix=_placement(plane, u, v), is_si=True)
        N._set(a, kind, text, local, tag.get("size"), pen=o.get("pen") or settings.current().get("current_pen"),
               extra={**extra, **tag.get("extra", {}), OWNER: drawing.GlobalId, "InView": True})
        layers.assign_active(a)
        made["guid"] = a.GlobalId
        return 1

    return B._dump({**B._run(action, affects_drawings=False), "guid": made["guid"]})


def view_annotations(drawing_guid: str) -> str:
    """The 2D elements on a drawing: [{guid, kind, text, points, curves}] in view coordinates (metres).
    `curves` is what a click hits: the drawn lines, or a box around a text."""
    from . import annotations as N

    found = _view(drawing_guid)
    if isinstance(found, str):
        return A._fail(found)
    drawing, s = found
    k = _scale(s) / 1000.0
    out = []
    for a in owned(drawing):
        data = N._read(a)
        if data is None:
            continue
        kind, text, local, size, _pen = data
        points = _view_points(a, local)
        extra = N.extra_of(a)
        if kind in D.KINDS:
            curves = D.outline(kind, points, bool(extra.get("Closed")), D._bulges(extra))
            if kind == "fill":
                u, v = points[0]
                curves += [[[u + x, v + y] for x, y in [*ring, ring[0]]] for ring in D.holes_of(extra)]
        elif kind == "dimension":
            curves = [list(map(list, line)) for line in N._dimension_lines([tuple(p) for p in points])[0]]
        else:
            curves = [_text_box(points[-1], text, size * k)] + ([points] if kind == "leader" else [])
        out.append({"guid": a.GlobalId, "kind": kind, "text": text,
                    "points": [[round(x, 6), round(y, 6)] for x, y in points],
                    "closed": kind == "fill" or bool(extra.get("Closed")), "bulges": D._bulges(extra),
                    **({"element": extra["Element"]} if a.ObjectType == TAG and extra.get("Element") else {}),
                    "curves": [[[round(x, 6), round(y, 6)] for x, y in c] for c in curves]})
    return B._dump({"ok": True, "annotations": out})


def _text_box(at, text: str, height: float) -> list:
    w = max(len(text), 1) * height * 0.6
    x, y = at
    return [[x, y - height * 0.3], [x + w, y - height * 0.3], [x + w, y + height], [x, y + height], [x, y - height * 0.3]]


# ---------------------------------------------------------------- editing (D401)

def _editable(guid: str):
    """(annotation, kind, view points, extra) of a 2D element of a drawing, or an error string."""
    from . import annotations as N

    a = A._by_guid(guid) if B._model is not None else None
    data = N._read(a) if a is not None and a.is_a("IfcAnnotation") and in_view(a) else None
    if data is None:
        return "select a 2D element of a section or an elevation"
    if A.locked([a]):
        return "it is locked"
    return a, data[0], [tuple(p) for p in _view_points(a, data[2])], N.extra_of(a)


def _number(*values) -> list:
    out = [float(v) for v in values]
    if not all(math.isfinite(v) for v in out):
        raise ValueError("the numbers must be finite")
    return out


def _put(a, points, extra: dict | None = None) -> None:
    """Inside an action: new view points for a 2D element; the rest of it stays as it is."""
    from . import annotations as N

    kind, text, old, size, pen = N._read(a)
    measured = kind == "dimension" and text == N._measure([tuple(p) for p in old])
    s = A._scale()
    m = np.array(ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement), dtype=float)
    m[:3, 3] *= s
    before = float(m[:3, 0] @ m[:3, 3]), float(m[:3, 1] @ m[:3, 3])
    u, v = points[0]
    du, dv = u - before[0], v - before[1]
    m[:3, 3] += m[:3, 0] * du + m[:3, 1] * dv
    ifcopenshell.api.geometry.edit_object_placement(B._model, product=a, matrix=m, is_si=True)
    local = [(x - u, y - v) for x, y in points]
    extra = dict(extra or {})
    holes = D.holes_of(N.extra_of(a))
    if holes and "Holes" not in extra:  # they are measured from the first point: they stay where they are
        x0, y0 = old[0]
        extra["Holes"] = json.dumps([[[round(x + x0 - du, 6), round(y + y0 - dv, 6)] for x, y in ring] for ring in holes],
                                    separators=(",", ":"))
    N._set(a, kind, N._measure(local) if measured else text, local, size, pen, extra)


def set_view_points(guid: str, points_json: str, bulges_json: str = "") -> str:
    """New points for a 2D element of a drawing (a point moved, added or removed), in view coordinates.
    `bulges_json`: one tan(sweep/4) per edge of a polyline or fill, 0 for a straight one. One undo step."""
    from . import annotations as N

    found = _editable(guid)
    if isinstance(found, str):
        return A._fail(found)
    a, kind, _old, extra = found
    try:
        points = [tuple(_number(*p)) for p in json.loads(points_json)]
        bulges = json.loads(bulges_json) if bulges_json else None
        if any(len(p) != 2 for p in points):
            raise ValueError("a point is [right, up]")
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad points: {ex}")
    new_extra = {}
    if kind in NOTES:
        fewest, most = N.KINDS[kind]
        if len(points) < fewest or (most is not None and len(points) > most):
            return A._fail(f"a {kind} needs {fewest} point(s)" if fewest == most else f"a {kind} needs at least {fewest} points")
        if kind == "dimension" and math.dist(points[0], points[-2]) < 1e-6:
            return A._fail("a dimension needs two different points")
    else:
        options = {"closed": bool(extra.get("Closed"))}
        if bulges is None and len(D._bulges(extra)) == (len(points) if kind == "fill" or options["closed"] else len(points) - 1):
            bulges = D._bulges(extra)
        if bulges is not None and kind in ("polyline", "fill"):
            options["bulges"] = bulges
        shape = D._shape(kind, points, options)
        if isinstance(shape, str):
            return A._fail(shape)
        kind, points, new_extra = shape
        if kind in ("polyline", "fill") and "Bulges" in extra and "Bulges" not in new_extra:
            new_extra["Bulges"] = "[]"
        if extra.get("Rect") and not _is_rectangle(points):
            new_extra["Rect"] = False

    def action():
        _put(a, points, new_extra)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _is_rectangle(points) -> bool:
    if len(points) != 4:
        return False
    xs, ys = {round(p[0], 6) for p in points}, {round(p[1], 6) for p in points}
    return len(xs) == 2 and len(ys) == 2


def trim_view_annotation(guid: str, u, v, u1, v1, u2, v2) -> str:
    """Trim or extend a line or an open polyline to the line through (u1, v1) and (u2, v2). When that line
    crosses it, the side clicked at (u, v) stays; else the end nearest the click reaches it. One undo step."""
    found = _editable(guid)
    if isinstance(found, str):
        return A._fail(found)
    a, kind, points, extra = found
    if kind not in ("line", "polyline") or extra.get("Closed") or D._has_bulges(D._bulges(extra)):
        return A._fail("trim a line or an open polyline with straight edges")
    try:
        u, v, u1, v1, u2, v2 = _number(u, v, u1, v1, u2, v2)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    pts = [np.array(p) for p in points]
    origin, along = np.array([u1, v1]), np.array([u2 - u1, v2 - v1])
    if float(np.linalg.norm(along)) < 1e-9:
        return A._fail("the boundary has no length")
    normal = np.array([-along[1], along[0]]) / np.linalg.norm(along)
    side = [float((p - origin) @ normal) for p in pts]
    # where the click is along it: its edge and the part of that edge
    at, best = 0.0, math.inf
    for i in range(len(pts) - 1):
        d = pts[i + 1] - pts[i]
        t = float(np.clip((np.array([u, v]) - pts[i]) @ d / max(float(d @ d), 1e-18), 0.0, 1.0))
        away = float(np.linalg.norm(pts[i] + d * t - np.array([u, v])))
        if away < best:
            at, best = i + t, away
    cuts = [i + side[i] / (side[i] - side[i + 1]) for i in range(len(pts) - 1)
            if side[i] * side[i + 1] < 0 and min(abs(side[i]), abs(side[i + 1])) > 1e-9]
    if cuts:
        before, after = max((c for c in cuts if c <= at), default=None), min((c for c in cuts if c > at), default=None)
        point = lambda c: pts[int(c)] + (pts[int(c) + 1] - pts[int(c)]) * (c - int(c))  # noqa: E731
        lo, hi = 0 if before is None else int(before) + 1, len(pts) if after is None else int(after) + 1
        new = ([] if before is None else [point(before)]) + pts[lo:hi] + ([] if after is None else [point(after)])
    else:
        start = at < (len(pts) - 1) / 2
        end, inner = (0, 1) if start else (len(pts) - 1, len(pts) - 2)
        d = pts[end] - pts[inner]
        speed = float(d @ normal)
        if abs(speed) < 1e-9 * max(float(np.linalg.norm(d)), 1.0):
            return A._fail("it is parallel to the boundary")
        t = -side[inner] / speed
        if t <= 1e-9:
            return A._fail("that end moves away from the boundary: click near the other end")
        new = list(pts)
        new[end] = pts[inner] + d * t
    new = [tuple(float(c) for c in p) for i, p in enumerate(new) if i == 0 or float(np.linalg.norm(p - new[i - 1])) > 1e-6]
    if len(new) < 2:
        return A._fail("nothing would be left of it")

    def action():
        _put(a, new)
        return 1

    return B._dump(B._run(action, affects_drawings=False))


def _offset_points(kind: str, points, closed: bool, bulges, u: float, v: float):
    """The points of a parallel copy that goes through (u, v), or an error string."""
    from .editing import _offset_polygon

    pts = [np.array(p, dtype=float) for p in points]
    p = np.array([u, v])
    if kind in ("circle", "arc"):
        centre = pts[0] if kind == "circle" else None
        if centre is None:
            cc = D.circumcircle(*points)
            if cc is None:
                return "the arc is not valid"
            centre = np.array(cc[0])
        radius, new = float(np.linalg.norm(pts[1] - centre)), float(np.linalg.norm(p - centre))
        if new < 1e-6:
            return "the copy would have no size"
        grown = [tuple(centre + (q - centre) * new / radius) for q in pts]
        return [tuple(centre), grown[1]] if kind == "circle" else grown
    if kind == "spline" or D._has_bulges(bulges):
        return "it has curved edges: copy it instead"
    ring = closed or kind == "fill"
    best = None
    for i in range(len(pts) if ring else len(pts) - 1):
        q, d = pts[i], pts[(i + 1) % len(pts)] - pts[i]
        t = float(np.clip((p - q) @ d / float(d @ d), 0.0, 1.0))
        away = float(np.linalg.norm(q + d * t - p))
        if best is None or away < best[0] - 1e-9:
            n = np.array([d[1], -d[0]]) / np.linalg.norm(d)
            best = (away, float((p - q) @ n))  # the distance to the edge's line, positive to its right
    distance = best[1]
    if abs(distance) < 1e-6:
        return "click beside it, where the copy goes"
    if ring:
        turn = 1.0 if D.area(points) > 0 else -1.0
        if min(max(q[0] for q in points) - min(q[0] for q in points), max(q[1] for q in points) - min(q[1] for q in points)) \
                <= -2 * distance * turn:
            return "the copy would have no size"
        out = _offset_polygon(points, distance * turn)
        return out if D.is_simple(out) else "the copy would cross itself"
    lines = []
    for q, r in zip(pts, pts[1:]):
        d = (r - q) / np.linalg.norm(r - q)
        lines.append((q + np.array([d[1], -d[0]]) * distance, d))
    out = [lines[0][0]]
    for (q, d), (r, e), corner in zip(lines, lines[1:], pts[1:]):
        den = d[0] * e[1] - d[1] * e[0]
        out.append(corner + np.array([d[1], -d[0]]) * distance if abs(den) < 1e-9
                   else q + d * float((r - q)[0] * e[1] - (r - q)[1] * e[0]) / den)
    q, d = lines[-1]
    out.append(q + d * float(np.linalg.norm(pts[-1] - pts[-2])))
    return [tuple(float(c) for c in q) for q in out]


def offset_view_annotation(guid: str, u, v) -> str:
    """A parallel copy of a line, polyline, rectangle, fill, circle or arc, through the point (u, v).
    Returns {guid} of the copy. One undo step."""
    from . import annotations as N
    from . import layers

    found = _editable(guid)
    if isinstance(found, str):
        return A._fail(found)
    a, kind, points, extra = found
    if kind not in D.KINDS:
        return A._fail("select a line, a shape or a fill")
    try:
        u, v = _number(u, v)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    new = _offset_points(kind, points, bool(extra.get("Closed")), D._bulges(extra), u, v)
    if isinstance(new, str):
        return A._fail(new)
    made = {}

    def action():
        f = B._model
        _kind, text, _local, size, pen = N._read(a)
        copy = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=a.Name)
        copy.ObjectType = a.ObjectType
        if (home := ifcopenshell.util.element.get_container(a)) is not None:
            ifcopenshell.api.spatial.assign_container(f, products=[copy], relating_structure=home)
        m = np.array(ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement), dtype=float)
        m[:3, 3] = m[:3, 3] * A._scale() + m[:3, 0] * (new[0][0] - points[0][0]) + m[:3, 1] * (new[0][1] - points[0][1])
        ifcopenshell.api.geometry.edit_object_placement(f, product=copy, matrix=m, is_si=True)
        N._set(copy, kind, text, [(x - new[0][0], y - new[0][1]) for x, y in new], size, pen,
               {k: w for k, w in extra.items() if k != "Holes"})
        layers.assign_active(copy)
        made["guid"] = copy.GlobalId
        return 1

    return B._dump({**B._run(action, affects_drawings=False), "guid": made["guid"]})


# ---------------------------------------------------------------- what the drawing shows (D401)

_NUMBER = re.compile(r"([MLZz])\s*(?:(-?[\d.]+)[ ,](-?[\d.]+))?")


def _linework(drawing) -> str | None:
    """The drawing's generated SVG for the model as it is now, generated when there is none."""
    from . import drawings

    state = drawings._state_key()
    for again in (False, True):
        entries = {k: svg for k, svg in drawings._cache.get(drawing.GlobalId, {}).items() if k[:2] == state}
        svg = entries.get((*state, "mesh-drawing")) or (list(entries.values())[-1] if entries else None)
        if svg is not None or again or not json.loads(drawings.generate_drawing(drawing.GlobalId)).get("ok"):
            return svg
    return None


def _segments(svg: str) -> list:
    """The straight pieces of an SVG's paths, in view coordinates: [((u, v), (u, v))]."""
    found = re.search(r'class="section"[^>]*?ifc:plane="([^"]+)"[^>]*?ifc:matrix3="([^"]+)"', svg)
    if found is None:
        return []
    plane, m3 = (np.array(json.loads(g), dtype=float) for g in found.groups())
    u0, v0 = float(plane[:3, 0] @ plane[:3, 3]), float(plane[:3, 1] @ plane[:3, 3])
    back = np.linalg.inv(m3)
    out = []
    for path in re.finditer(r'<path(?![^>]*class="hatch")[^>]*?\sd="([^"]+)"', svg):
        first = last = None
        for c, x, y in _NUMBER.findall(path.group(1)):
            if c in "Zz":
                p = first
            else:
                q = back @ np.array([float(x), float(y), 1.0])
                p = (float(q[0]) + u0, v0 - float(q[1]))
            if c == "M":
                first = p
            elif last is not None and p is not None:
                out.append((last, p))
            last = p
    return out


def fill_view_at(drawing_guid: str, u, v, options_json: str = "") -> str:
    """A fill of the space around (u, v) that the drawing's lines enclose: a wall's face without its
    windows, or a shape drawn on the view. One undo step."""
    from shapely.geometry import LineString, Point
    from shapely.ops import polygonize, unary_union

    found = _view(drawing_guid)
    if isinstance(found, str):
        return A._fail(found)
    drawing, s = found
    options = D._options(options_json)
    if options is None:
        return A._fail("bad options")
    try:
        u, v = _number(u, v)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    lines = _segments(_linework(drawing) or "")
    from . import annotations as N

    for a in owned(drawing):
        data, extra = N._read(a), N.extra_of(a)
        if data is not None and data[0] in D.KINDS and data[0] != "fill":
            for curve in D.outline(data[0], _view_points(a, data[2]), bool(extra.get("Closed")), D._bulges(extra)):
                lines += list(zip(map(tuple, curve), map(tuple, curve[1:])))
    grid = 1e-4  # the paper's rounding: ends this close are one point
    lines = [LineString([(round(x / grid) * grid, round(y / grid) * grid) for x, y in line]) for line in lines]
    at = Point(u, v)
    region = next((p for p in polygonize(unary_union([line for line in lines if line.length > 0])) if p.contains(at)), None)
    if region is None:
        return A._fail("click inside an area that the lines enclose")
    region = region.simplify(grid)
    ring = [list(p) for p in region.exterior.coords[:-1]]
    options["holes"] = [[list(p) for p in hole.coords[:-1]] for hole in region.interiors]
    options.pop("bulges", None)
    return add_view_annotation(drawing_guid, "fill", json.dumps(ring), "", json.dumps(options))


def _mesh(element):
    """World triangles (n, 3, 3) of an element in metres, or None."""
    import ifcopenshell.geom

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    try:
        shape = ifcopenshell.geom.create_shape(settings, element)
    except RuntimeError:
        return None
    verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    faces = np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
    return verts[faces] if len(faces) else None


def _shown(svg: str) -> dict:
    """{element GlobalId: (u0, v0, u1, v1)} of the elements whose lines a drawing shows, with their extent."""
    head = svg[:svg.find(">", svg.find('class="section"')) + 1]
    out = {}
    for m in re.finditer(r'<g[^>]*?ifc:guid="([^"]+)"[^>]*>(.*?)</g>', svg, re.S):
        points = [p for line in _segments(head + m.group(2)) for p in line]
        if points:
            box = out.get(m.group(1))
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            new = (min(xs), min(ys), max(xs), max(ys))
            out[m.group(1)] = new if box is None else (min(box[0], new[0]), min(box[1], new[1]), max(box[2], new[2]), max(box[3], new[3]))
    return out


def element_at(drawing_guid: str, u, v) -> str:
    """The element a section or an elevation shows at (u, v): {guid, class, name, point, normal} (world)."""
    found = _view(drawing_guid)
    if isinstance(found, str):
        return A._fail(found)
    drawing, s = found
    try:
        u, v = _number(u, v)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    m = axes(s)
    right, up, back = m[:3, 0], m[:3, 1], m[:3, 2]
    front = float(back @ m[:3, 3]) if s["kind"] == "section" else math.inf  # what a section cuts away
    best = None
    for guid, (u0, v0, u1, v1) in _shown(_linework(drawing) or "").items():
        if not (u0 - 0.01 <= u <= u1 + 0.01 and v0 - 0.01 <= v <= v1 + 0.01):
            continue
        element = A._by_guid(guid)
        tris = _mesh(element) if element is not None and element.is_a("IfcElement") else None
        if tris is None:
            continue
        flat = np.stack([tris @ right, tris @ up], axis=2) - np.array([u, v])  # (n, 3, 2) around the point
        a, b, c = flat[:, 0], flat[:, 1], flat[:, 2]
        area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
        with np.errstate(divide="ignore", invalid="ignore"):
            wa = (b[:, 0] * c[:, 1] - b[:, 1] * c[:, 0]) / area
            wb = (c[:, 0] * a[:, 1] - c[:, 1] * a[:, 0]) / area
            wc = 1.0 - wa - wb
            hit = (np.abs(area) > 1e-12) & (np.minimum(np.minimum(wa, wb), wc) >= -1e-9)
        if not hit.any():
            continue
        depth = tris[hit] @ back
        at = wa[hit] * depth[:, 0] + wb[hit] * depth[:, 1] + wc[hit] * depth[:, 2]
        at = np.where(at <= front + 1e-6, at, -math.inf)
        i = int(np.argmax(at))
        if math.isfinite(at[i]) and (best is None or at[i] > best[0]):
            tri = tris[hit][i]
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            n = n / np.linalg.norm(n)
            best = (float(at[i]), element, right * u + up * v + back * float(at[i]), n if n @ back >= 0 else -n)
    if best is None:
        return A._fail("there is no element there")
    _depth, e, point, normal = best
    return B._dump({"ok": True, "guid": e.GlobalId, "class": e.is_a(), "name": e.Name or "",
                    "point": point.round(6).tolist(), "normal": normal.round(6).tolist()})


# ---------------------------------------------------------------- tags (D401)

def _tag_text(element, extra: dict) -> str:
    from . import tags

    text = tags.text_of(element, tags.effective(extra)["Template"])
    return text if text != "?" else tags.text_of(element, "$type|name$")


def _anchor(m: np.ndarray, element) -> list:
    """Where an element is on the view: its placement's origin (the tag moves as much as this does)."""
    w = np.array(ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement), dtype=float)[:3, 3] * A._scale()
    return to_view(m, w)


def tag_on_view(drawing_guid: str, u, v, options_json: str = "") -> str:
    """Tag the element a section or an elevation shows at (u, v) with its data: a text there, or a leader to
    `at` [u, v]. Options: element (GlobalId, instead of the one at the point), style, template, at, pen. The
    text follows the element's data and place. One undo step."""
    from . import annotations as N
    from . import tags

    found = _view(drawing_guid)
    if isinstance(found, str):
        return A._fail(found)
    _drawing, s = found
    o = D._options(options_json)
    if o is None:
        return A._fail("bad options")
    try:
        u, v = _number(u, v)
        at = _number(*o["at"]) if o.get("at") else None
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    guid = o.get("element")
    if not guid:
        hit = json.loads(element_at(drawing_guid, u, v))
        if not hit["ok"]:
            return B._dump(hit)
        guid = hit["guid"]
    element = A._by_guid(guid)
    if element is None or getattr(element, "ObjectPlacement", None) is None:
        return A._fail("unknown element")
    style = str(o.get("style") or "") or tags.style_for(element)
    if style not in tags.styles():
        return A._fail(f"unknown tag style {style}")
    extra = {"Style": style, "Element": element.GlobalId, "Anchor": json.dumps([round(c, 6) for c in _anchor(axes(s), element)])}
    if o.get("template"):
        extra["Template"] = str(o["template"])
    text = _tag_text(element, extra)
    r = json.loads(add_view_annotation(
        drawing_guid, "leader" if at else "text", json.dumps([[u, v]] + ([at] if at else [])), text,
        json.dumps({"pen": o["pen"]} if o.get("pen") else {}),
        {"extra": extra, "size": tags.styles()[style].get("size")}))
    return B._dump({**r, "element": element.GlobalId, "text": text} if r.get("ok") else r)


def sync_tags() -> list:
    """Inside an action: the tags of the views show their elements' data as it is now, move with them, and go
    with them. Returns the GlobalIds that changed."""
    from . import annotations as N
    from . import settings

    changed = []
    for tag in [a for a in B._model.by_type("IfcAnnotation") if a.ObjectType == TAG]:
        data, extra = N._read(tag), N.extra_of(tag)
        if data is None or not extra.get("Element"):
            continue
        kind, text, local, size, pen = data
        element = A._by_guid(extra["Element"])
        if element is None:
            changed.append(tag.GlobalId)
            if settings.current().get("orphan_tags", "delete") == "keep":
                if text != "?":
                    N._set(tag, kind, "?", local, size, pen, {"Element": ""})
            else:
                ifcopenshell.api.root.remove_product(B._model, product=tag)
            continue
        m = np.array(ifcopenshell.util.placement.get_local_placement(tag.ObjectPlacement), dtype=float)
        anchor, new = json.loads(extra.get("Anchor") or "null"), _tag_text(element, extra)
        here = _anchor(m, element)
        moved = anchor is not None and math.dist(anchor, here) > 1e-5
        if not moved and new == text:
            continue
        if moved:
            m[:3, 3] = m[:3, 3] * A._scale() + m[:3, 0] * (here[0] - anchor[0]) + m[:3, 1] * (here[1] - anchor[1])
            ifcopenshell.api.geometry.edit_object_placement(B._model, product=tag, matrix=m, is_si=True)
        N._set(tag, kind, new, local, size, pen, {"Anchor": json.dumps([round(c, 6) for c in here])})
        tag.Name = new[:60]
        changed.append(tag.GlobalId)
    return changed


# ---------------------------------------------------------------- a fill as a finish of the wall (D401)

FINISHED = ("IfcWall", "IfcColumn", "IfcBeam", "IfcSlab", "IfcMember", "IfcFooting")
FACING = 0.999  # cosine: a face this close to the drawing's plane takes the fill


def apply_fill(guid: str, material: str, thickness=0.004) -> str:
    """Put a building material on the part of the model's faces that a fill of a section or an elevation
    covers: a thin finish (IfcCovering, CLADDING) on each wall, column, beam or slab behind it, without the
    windows. Doing it again replaces the finishes made from the same fill. One undo step.
    Returns {guids, area} (m2)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from . import annotations as N
    from . import console, materials, paint

    found = _editable(guid)
    if isinstance(found, str):
        return A._fail(found)
    fill, kind, points, extra = found
    if kind != "fill":
        return A._fail("select a fill")
    drawing = A._by_guid(D.owner_drawing(fill))
    view = _view(drawing.GlobalId) if drawing is not None else "not a drawing"
    if isinstance(view, str):
        return A._fail(view)
    s = view[1]
    if s["kind"] == "3d":
        return A._fail("apply a fill of a section or an elevation")
    material = str(material or "").strip()
    if not material or materials._material_by_name(B._model, material) is None:
        return A._fail(f"unknown building material {material}")
    try:
        (thickness,) = _number(thickness)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    if not 0.0005 <= thickness <= 0.5:
        return A._fail("the thickness is between 0.5 mm and 500 mm")
    x0, y0 = points[0]
    region = Polygon(D.closed_polygon("fill", points, True, D._bulges(extra)),
                     [[(x0 + x, y0 + y) for x, y in ring] for ring in D.holes_of(extra)]).buffer(0)
    m = axes(s)
    right, up, back = m[:3, 0], m[:3, 1], m[:3, 2]
    front = float(back @ m[:3, 3]) if s["kind"] == "section" else math.inf
    old = [e for e in B._model.by_type("IfcCovering")
           if (ifcopenshell.util.element.get_pset(e, paint.PSET) or {}).get("Fill") == guid]
    finishes = {p["guid"] for p in json.loads(paint.painted_faces())["painted"]}
    lo_u, lo_v, hi_u, hi_v = region.bounds
    faces = []  # (depth, element or None, polygon): what the viewer sees, None for what only hides
    for shown, (a, b, c, d) in _shown(_linework(drawing) or "").items():
        if c < lo_u or a > hi_u or d < lo_v or b > hi_v or shown in finishes:
            continue
        element = A._by_guid(shown)
        tris = _mesh(element) if element is not None and element.is_a("IfcElement") else None
        if tris is None:
            continue
        host = any(element.is_a(k) for k in FINISHED)
        normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        length = np.linalg.norm(normals, axis=1)
        facing = (length > 1e-12) & (normals @ back > FACING * length)
        planes: dict = {}
        for tri in tris[facing]:
            depth = float((tri @ back).mean())
            if depth <= front + 1e-6:
                planes.setdefault(round(depth, 3), []).append(Polygon(np.stack([tri @ right, tri @ up], axis=1)))
        faces += [(depth, element if host else None, unary_union(polygons)) for depth, polygons in planes.items()]
    faces.sort(key=lambda f: -f[0])
    seen, parts = None, []
    for depth, element, polygon in faces:
        visible = polygon if seen is None else polygon.difference(seen)
        seen = polygon if seen is None else seen.union(polygon)
        if element is not None:
            part = visible.intersection(region).buffer(0)
            parts += [(depth, element, p) for p in getattr(part, "geoms", [part]) if p.geom_type == "Polygon" and p.area > 1e-3]
    if not parts:
        return A._fail("no wall faces the drawing behind this fill")
    if A.locked([e for _d, e, _p in parts]):
        return A._fail("a wall behind the fill is locked")
    made: list = []

    def action():
        f = B._model
        if old:
            A._remove_products(old)
        scale = A._scale()
        for depth, element, part in parts:
            finish = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCovering", name=material)
            finish.PredefinedType = "CLADDING"
            u, v = part.exterior.coords[0]

            def ring(coords):
                pts = [f.createIfcCartesianPoint(((x - u) / scale, (y - v) / scale)) for x, y in list(coords)[:-1]]
                return f.createIfcPolyline([*pts, pts[0]])

            holes = [ring(h.coords) for h in part.interiors]
            profile = (f.createIfcArbitraryProfileDefWithVoids("AREA", None, ring(part.exterior.coords), holes) if holes
                       else f.createIfcArbitraryClosedProfileDef("AREA", None, ring(part.exterior.coords)))
            solid = f.createIfcExtrudedAreaSolid(profile, f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
                                                 f.createIfcDirection((0.0, 0.0, 1.0)), thickness / scale)
            body = f.createIfcShapeRepresentation(A._body_context(), "Body", "SweptSolid", [solid])
            ifcopenshell.api.geometry.assign_representation(f, product=finish, representation=body)
            place = m.copy()
            place[:3, 3] = right * u + up * v + back * (depth + paint.OFFSET)
            ifcopenshell.api.geometry.edit_object_placement(f, product=finish, matrix=place, is_si=True)
            home = paint._storey(element) or ifcopenshell.util.element.get_container(element)
            if home is not None:
                ifcopenshell.api.spatial.assign_container(f, products=[finish], relating_structure=home)
            pset = ifcopenshell.api.pset.add_pset(f, product=finish, name=paint.PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Host": element.GlobalId, "Material": material, "Fill": guid})
            qto = ifcopenshell.api.pset.add_qto(f, product=finish, name="Qto_CoveringBaseQuantities")
            unit = 1.0 / scale
            ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={"NetArea": part.area, "GrossArea": Polygon(part.exterior).area,
                                                                   "Width": thickness * unit})
            made.append(finish.GlobalId)
        return len(made), list(made), [e_guid for e_guid in old_guids]

    old_guids = [e.GlobalId for e in old]
    try:
        with console.edit():
            r = B._run(action)
            assigned = json.loads(materials.assign_material(json.dumps(made), "material", material))
            if not assigned.get("ok"):
                raise ValueError(assigned.get("error") or "could not assign the material")
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guids": made, "material": material, "area": round(sum(p.area for _d, _e, p in parts), 3)})


def _targets(guids_json: str) -> list:
    return [a for a in B._elements(guids_json) if a.is_a("IfcAnnotation") and in_view(a)]


def move_view_annotations(guids_json: str, du, dv) -> str:
    """Move 2D elements of a drawing on its plane, `du` metres right and `dv` up. One undo step."""
    if B._model is None:
        return A._fail("no model open")
    try:
        du, dv = float(du), float(dv)
    except (TypeError, ValueError):
        return A._fail("bad distance")
    targets = _targets(guids_json)
    if not targets:
        return A._fail("select 2D elements of a section or an elevation")

    def action():
        s = A._scale()
        for a in targets:
            m = np.array(ifcopenshell.util.placement.get_local_placement(a.ObjectPlacement), dtype=float)
            m[:3, 3] = m[:3, 3] * s + m[:3, 0] * du + m[:3, 1] * dv
            ifcopenshell.api.geometry.edit_object_placement(B._model, product=a, matrix=m, is_si=True)
        return len(targets)

    return B._dump(B._run(action, affects_drawings=False))


def delete_view_annotations(guids_json: str) -> str:
    """Remove 2D elements of a drawing. One undo step."""
    if B._model is None:
        return A._fail("no model open")
    targets = _targets(guids_json)
    if not targets:
        return A._fail("select 2D elements of a section or an elevation")

    def action():
        remove(targets)
        return len(targets)

    return B._dump(B._run(action, affects_drawings=False))


def remove(annotations) -> None:
    """Inside an action."""
    for a in annotations:
        ifcopenshell.api.root.remove_product(B._model, product=a)


# ---------------------------------------------------------------- the drawing's SVG

def _scale(s: dict) -> int:
    return max(1, int(s.get("scale") or G.SCALE))


def add_to_view(svg: str, drawing, s: dict, settings: dict | None = None) -> str:
    """The SVG with the drawing's 2D elements: fills under the model's lines, everything else over them."""
    from . import annotations as N

    elements = owned(drawing)
    paper = _paper(svg) if elements else None
    if paper is None:
        return svg
    # A drawing from the serializer is at 1:100 whatever its scale (the sheet scales it); one from the app's
    # meshes is at its own scale. Text, dashes and patterns are millimetres on that paper.
    (x0, y0), (x1, y1) = paper((0.0, 0.0)), paper((1.0, 0.0))
    metres_per_mm = 1.0 / math.hypot(x1 - x0, y1 - y0)
    under, over = [], []
    for a in elements:
        data = N._read(a)
        if data is None:
            continue
        kind, text, local, size, pen = data
        points = _view_points(a, local)
        if kind in D.KINDS:
            part = D.shape_svg(a.GlobalId, kind, D.shape_data(kind, points, N.extra_of(a), metres_per_mm, settings),
                               size, pen, paper)
            (under if kind == "fill" else over).extend(part)
        else:
            over += G.note_svg(a.GlobalId, kind, text, [paper(p) for p in points], size, pen,
                               ifcopenshell.util.element.get_pset(a, N.PSET, "Font"))
    for parts, where in ((under, "under"), (over, "over")):
        if not parts:
            continue
        group = (f'<g class="kimbim-drafting" fill="none" stroke="#000000" stroke-width="0.18" '
                 f'font-family="sans-serif">\n' + "\n".join(parts) + "\n</g>\n")
        group = group.replace("<text ", '<text fill="#000000" stroke="none" ')
        section = re.search(r'<g\b[^>]*class="section"', svg)  # _paper found it
        at = section.start() if where == "under" else svg.rfind("</svg>")
        svg = svg[:at] + group + svg[at:]
    return G.crop(svg)


def redraw_view_drawing(guid: str) -> str:
    """{ok, svg}: a section's or elevation's SVG with its 2D elements as they are now, on the linework that
    was generated for this state of the model; refused when there is none (generate the drawing then)."""
    from . import drawings, graphics

    found = _view(guid)
    if isinstance(found, str):
        return A._fail(found)
    drawing, s = found
    state = drawings._state_key()
    entries = {k: svg for k, svg in drawings._cache.get(guid, {}).items() if k[:2] == state}
    svg = entries.get((*state, "mesh-drawing")) or (list(entries.values())[-1] if entries else None)
    if svg is None:
        return A._fail("generate the drawing first")
    svg = G.crop(drawings._drafted(svg, drawing))
    if s.get("crop"):
        svg = G.crop_to(svg, s["crop"])
    return B._dump({"ok": True, "svg": graphics.style_svg(svg, graphics.resolve(), 1.0)})
