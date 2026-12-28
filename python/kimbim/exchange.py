# SPDX-License-Identifier: GPL-3.0-or-later
"""The IFC round trip (D414): a file that went to Revit, Archicad or another program comes back, and its changes are
reviewed and merged into the open model.

The returned file never replaces the model: another program drops what it does not know (drawings, sheets, NicBim's own
data) and writes the rest in its own way. So each element of the returned file is matched to one of ours, and only what is
different for the building is a change: its place, its shape, its properties, new and missing elements. With the file that
was sent, a change is what the other program changed in it, and what was changed here meanwhile is a conflict.

    review_file(path, sent)      the changes, each with an id
    apply_changes(ids_json)      the chosen ones, as one undo step
"""
from __future__ import annotations

import json
import math
import re

import ifcopenshell
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import numpy as np

from . import app_bridge as B
from .links import to_units_of

TOLERANCE = 0.002  # m: the other program's rounding
SAME_PLACE = 0.005  # m: two shapes without a common id are the same element
KINDS = ("moved", "shape", "level", "properties", "renamed", "new_properties", "added", "deleted")
_SKIP = ("IfcFeatureElement", "IfcAnnotation", "IfcGrid", "IfcVirtualElement", "IfcPort", "IfcStructuralItem",
         "IfcStructuralActivity", "IfcSpatialStructureElement", "IfcSpatialElement", "IfcProxy", "IfcReferent")
_SCALAR = ("Description", "ObjectType", "Tag", "LongName", "OverallHeight", "OverallWidth", "PredefinedType")
_REVIT_NAME = re.compile(r"^[^:]+:.+:\d+$")  # "Basic Wall:Generic 200:345678": Revit's name, not the user's
_MEASURES = {"IfcLengthMeasure": "LENGTHUNIT", "IfcPositiveLengthMeasure": "LENGTHUNIT",
             "IfcNonNegativeLengthMeasure": "LENGTHUNIT", "IfcAreaMeasure": "AREAUNIT", "IfcVolumeMeasure": "VOLUMEUNIT",
             "IfcPlaneAngleMeasure": "PLANEANGLEUNIT", "IfcPositivePlaneAngleMeasure": "PLANEANGLEUNIT"}
MAX_LINES = 5000

_review: dict = {}


# ---------------------------------------------------------------- a file's elements

class _Shape:
    __slots__ = ("area", "centre", "high", "low", "points", "volume")

    def __init__(self, triangles):
        self.points = triangles.reshape(-1, 3)
        self.low, self.high = self.points.min(axis=0), self.points.max(axis=0)
        a, b, c = triangles[:, 0], triangles[:, 1], triangles[:, 2]
        cross = np.cross(b - a, c - a)
        origin = self.low  # near the shape: big coordinates lose digits
        self.volume = abs(float(np.einsum("ij,ij->", a - origin, np.cross(b - origin, c - origin)))) / 6.0
        areas = np.linalg.norm(cross, axis=1)
        total = float(areas.sum())
        self.area = total / 2
        self.centre = (areas[:, None] * (a + b + c) / 3.0).sum(axis=0) / total if total > 0 else (self.low + self.high) / 2

    @property
    def size(self):
        return self.high - self.low

    def moved(self, matrix) -> _Shape:
        points = self.points @ matrix[:3, :3].T + matrix[:3, 3]
        return _Shape(points.reshape(-1, 3, 3))


def _family(e) -> str:
    name = e.is_a()
    for end in ("StandardCase", "ElementedCase"):
        name = name.removesuffix(end)
    return "IfcBuildingElementProxy" if name == "IfcBuiltElement" else name


def _parts(e) -> list:
    out, todo = [], [e]
    while todo:
        x = todo.pop()
        out.append(x)
        for rel in getattr(x, "IsDecomposedBy", ()) or ():
            todo += [p for p in rel.RelatedObjects if p.is_a("IfcProduct")]
    return out


def _level(e):
    x = e
    for _ in range(20):
        up = ifcopenshell.util.element.get_container(x)
        if up is None:
            up = ifcopenshell.util.element.get_aggregate(x)
        if up is None or up.is_a("IfcBuildingStorey"):
            return up
        x = up
    return None


def _host(e):
    fills = getattr(e, "FillsVoids", ()) or ()
    voids = fills[0].RelatingOpeningElement.VoidsElements if fills else ()
    return voids[0].RelatingBuildingElement if voids else None


def _world(e, scale: float):
    if getattr(e, "ObjectPlacement", None) is None:
        return np.eye(4)
    m = np.array(ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement), dtype=float)
    m[:3, 3] *= scale
    return m


class _Model:
    """What a comparison reads of a file. Shapes are in metres, without the holes of their openings: a new window is a
    change of the window, not of its wall."""

    def __init__(self, f):
        self.f = f
        self.scale = ifcopenshell.util.unit.calculate_unit_scale(f)
        self.units = {"LENGTHUNIT": self.scale}
        self.elements: dict[str, object] = {}
        self.spaces: dict[str, object] = {}
        from . import authoring as A

        for e in f.by_type("IfcProduct"):
            if e.is_a("IfcSpace"):
                self.spaces[e.GlobalId] = e
                continue
            if any(_is(e, c) for c in _SKIP):
                continue
            if (whole := ifcopenshell.util.element.get_aggregate(e)) is not None and whole.is_a("IfcElement"):
                continue  # a part goes with its whole
            level = _level(e)
            if level is not None and A._is_model(level):
                continue  # a model drawn once: its copies are the elements
            self.elements[e.GlobalId] = e
        self.styles: dict = {}  # copied to our model in this step
        self.shapes = self._shapes(holes=False)
        self._net: dict[str, _Shape | None] = {}

    def _shapes(self, holes: bool, guids=None) -> dict:
        import multiprocessing

        import ifcopenshell.geom

        owner = {p.id(): g for g, e in self.elements.items() if guids is None or g in guids
                 for p in _parts(e) if getattr(p, "Representation", None)}
        if not owner:
            return {}
        st = ifcopenshell.geom.settings()
        st.set("use-world-coords", True)
        st.set("disable-opening-subtractions", not holes)
        found: dict[str, list] = {}
        it = ifcopenshell.geom.iterator(st, self.f, max(1, min(8, multiprocessing.cpu_count())),
                                        include=[self.f.by_id(i) for i in owner])
        if it.initialize():
            while True:
                shape = it.get()
                v = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3)
                t = np.array(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
                if len(t):
                    found.setdefault(owner[shape.id], []).append(v[t])
                if not it.next():
                    break
        return {g: _Shape(np.concatenate(ts)) for g, ts in found.items()}

    def net(self, guid: str):
        """The shape with its holes."""
        if guid not in self._net:
            self._net[guid] = self._shapes(holes=True, guids={guid}).get(guid)
        return self._net[guid]

    def unit(self, kind: str) -> float:
        if kind not in self.units:
            self.units[kind] = ifcopenshell.util.unit.calculate_unit_scale(self.f, kind)
        return self.units[kind]

    def properties(self, e) -> dict:
        """{(pset, name): value} of the element over its type's, in SI."""
        out = {}
        kind = ifcopenshell.util.element.get_type(e)
        sets = list(getattr(kind, "HasPropertySets", None) or ()) if kind is not None else []
        sets += [r.RelatingPropertyDefinition for r in getattr(e, "IsDefinedBy", ()) or ()
                 if r.is_a("IfcRelDefinesByProperties")]
        for ps in sets:
            if not ps.is_a("IfcPropertySet") or (ps.Name or "").startswith("KIMBIM_"):
                continue
            for p in ps.HasProperties or ():
                if not p.is_a("IfcPropertySingleValue") or p.NominalValue is None:
                    continue
                value, unit = p.NominalValue.wrappedValue, _MEASURES.get(p.NominalValue.is_a())
                if unit and isinstance(value, (int, float)) and p.Unit is None:
                    value = float(value) * self.unit(unit)
                out[ps.Name or "", p.Name] = (value, p.NominalValue.is_a())
        return out


def _is(e, cls: str) -> bool:
    try:
        return e.is_a(cls)
    except RuntimeError:  # not a class of this schema
        return False


# ---------------------------------------------------------------- the same element

def _same_box(a: _Shape, b: _Shape, tolerance: float = TOLERANCE) -> bool:
    return bool(np.abs(a.low - b.low).max() <= tolerance and np.abs(a.high - b.high).max() <= tolerance)


def _same_volume(a: _Shape, b: _Shape) -> bool:
    return abs(a.volume - b.volume) <= max(0.005 * max(a.volume, b.volume), 1e-5)


def _same_shape(a: _Shape, b: _Shape, tolerance: float = TOLERANCE) -> bool:
    return _same_box(a, b, tolerance) and _same_volume(a, b) and float(np.abs(a.centre - b.centre).max()) <= 5 * tolerance


def _offset(points: list) -> np.ndarray | None:
    """The one movement (about the vertical) that most elements share: another program's origin. `points`: for elements of
    the returned file, their centre and the centres that can be the same element in the reference. None when the files
    already agree, or when no movement fits enough of them."""
    if len(points) < 3:
        return None
    a = np.array([p for p, _qs in points])
    width = max(len(qs) for _p, qs in points)
    b = np.full((len(points), width, 3), np.inf)
    for i, (_p, qs) in enumerate(points):
        b[i, :len(qs)] = qs

    def fit(m):
        """(how many it takes to one of their centres, which, to where)."""
        far = np.abs(b - (a @ m[:3, :3].T + m[:3, 3])[:, None, :]).max(axis=2)
        nearest = far.argmin(axis=1)
        ok = far[np.arange(len(a)), nearest] <= 0.01
        return int(ok.sum()), ok, b[np.arange(len(a)), nearest]

    enough = max(3, math.ceil(0.4 * len(points)))
    if fit(np.eye(4))[0] >= enough:
        return None
    best, fits = None, 0
    rng = np.random.default_rng(0)
    sure = [i for i, (_p, qs) in enumerate(points) if len(qs) == min(len(q) for _x, q in points)]
    for k in range(600):
        i = int(rng.choice(sure if k % 2 else len(a)))
        j = int(rng.integers(len(a)))
        q = points[i][1][int(rng.integers(len(points[i][1])))]
        angle = 0.0
        if k % 3 and i != j:
            u, v = a[j][:2] - a[i][:2], points[j][1][int(rng.integers(len(points[j][1])))][:2] - q[:2]
            if np.linalg.norm(u) < 0.5 or abs(np.linalg.norm(u) - np.linalg.norm(v)) > 0.02:
                continue
            angle = math.atan2(u[0] * v[1] - u[1] * v[0], float(u @ v))
            if abs(angle) < 1e-5:
                angle = 0.0
        m = np.eye(4)
        m[:2, :2] = [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
        m[:3, 3] = q - m[:3, :3] @ a[i]
        n, ok, _to = fit(m)
        if n > fits:
            best, fits = (m, ok), n
            if fits >= 0.9 * len(points):
                break
    if best is None or fits < enough:
        return None
    m = best[0]
    for _ in range(3):  # the best angle and place for all that fit
        _n, ok, to = fit(m)
        p, q = a[ok], to[ok]
        u, v = p[:, :2] - p[:, :2].mean(axis=0), q[:, :2] - q[:, :2].mean(axis=0)
        angle = math.atan2(float((u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()), float((u * v).sum()))
        if abs(angle) < 1e-7:
            angle = 0.0
        m = np.eye(4)
        m[:2, :2] = [[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]]
        m[:3, 3] = (q - p @ m[:3, :3].T).mean(axis=0)
    return m


def _plain_name(e) -> str:
    """The name to compare: Revit writes "Basic Wall:Generic 200:345678" for a wall of the type Generic 200."""
    name = (e.Name or "").strip()
    return (name.split(":", 1)[1].rsplit(":", 1)[0] if _REVIT_NAME.match(name) else name).lower()


def _overlap(a: _Shape, b: _Shape) -> float:
    """How much of their boxes is common, 0 to 1."""
    sides = np.minimum(a.high, b.high) - np.maximum(a.low, b.low)
    if sides.min() <= 0:
        return 0.0
    common = float(sides.prod())
    return common / max(float(a.size.prod()) + float(b.size.prod()) - common, 1e-12)


def _match(ref: _Model, new: _Model) -> tuple[dict[str, str], dict, np.ndarray | None]:
    """({guid in the returned file: guid in the reference}, how many by each way, the offset). Moves `new`'s shapes to
    the reference's origin."""
    pairs = {g: g for g in new.elements if g in ref.elements and _family(new.elements[g]) == _family(ref.elements[g])}
    counts = {"id": len(pairs), "shape": 0, "tag": 0, "near": 0, "name": 0}
    points = [(new.shapes[g].centre, [ref.shapes[g].centre]) for g in pairs if g in new.shapes and g in ref.shapes]
    if len(points) < 3:  # new ids: the elements that look the same, wherever they are
        def by_look(m: _Model) -> dict:
            out: dict = {}
            for g, s in m.shapes.items():
                key = _family(m.elements[g]), round(float(s.size[2]), 2), round(s.volume, 2), round(s.area, 1)
                out.setdefault(key, []).append(s.centre)
            return out

        ours, theirs = by_look(ref), by_look(new)
        for few in (5, 40):  # many of the same are of little help
            points = [(p, ours[k]) for k, ps in theirs.items() if len(ps) <= few and len(ours.get(k, ())) in range(1, few + 1)
                      for p in ps]
            if len(points) >= 8:
                break
        points = points[:2000]
    offset = _offset(points)
    if offset is not None:
        new.shapes = {g: s.moved(offset) for g, s in new.shapes.items()}

    known = set(pairs.values())
    free = dict.fromkeys(g for g in ref.elements if g not in known)  # in file order: the same files give the same ids
    left = [g for g in new.elements if g not in pairs]

    def take(n: str, r: str, how: str) -> None:
        pairs[n] = r
        free.pop(r, None)
        counts[how] += 1

    cell = 0.5
    grid: dict = {}
    for g in free:
        if (s := ref.shapes.get(g)) is not None:
            grid.setdefault(tuple(np.floor(s.low / cell).astype(int)), []).append(g)
    for n in left:  # the same shape in the same place
        s = new.shapes.get(n)
        if s is None:
            continue
        at = np.floor(s.low / cell).astype(int)
        near = [g for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
                for g in grid.get((at[0] + dx, at[1] + dy, at[2] + dz), ()) if g in free]
        near = [g for g in near if _same_box(s, ref.shapes[g], SAME_PLACE) and _same_volume(s, ref.shapes[g])]
        near.sort(key=lambda g: (_family(ref.elements[g]) != _family(new.elements[n]),
                                 _plain_name(ref.elements[g]) != _plain_name(new.elements[n])))
        if near:
            take(n, near[0], "shape")
    left = [g for g in left if g not in pairs]

    def index(key) -> dict:
        out: dict = {}
        for g in free:
            if (k := key(ref.elements[g])) is not None:
                out.setdefault(k, []).append(g)
        return out

    def by_tag(e):
        tag = (getattr(e, "Tag", None) or "").strip()
        return (_family(e), tag) if tag else None

    table = index(by_tag)
    for n in left:
        options = [g for g in table.get(by_tag(new.elements[n]), ()) if g in free]
        s = new.shapes.get(n)
        if s is not None:  # the nearest one
            options = sorted((g for g in options if g in ref.shapes),
                             key=lambda g: float(np.linalg.norm(s.centre - ref.shapes[g].centre)))
        if options:
            take(n, options[0], "tag")
    left = [g for g in left if g not in pairs]

    def name(m: _Model, g: str) -> set:
        e = m.elements[g]
        kind = ifcopenshell.util.element.get_type(e)
        return {_plain_name(e), _plain_name(kind) if kind is not None else ""} - {""}

    # Changed or moved a little: near, and of the same size, name or place.
    couples = []
    by_family: dict = {}
    for g in free:
        if g in ref.shapes:
            by_family.setdefault(_family(ref.elements[g]), []).append(g)
    for n in left:
        near = by_family.get(_family(new.elements[n]), [])
        if n not in new.shapes or not near:
            continue
        s = new.shapes[n]
        far = np.linalg.norm(np.array([ref.shapes[g].centre for g in near]) - s.centre, axis=1)
        for i in np.flatnonzero(far <= 2.0):
            t = ref.shapes[near[i]]
            sizes, same_name = float(np.abs(s.size - t.size).max()), bool(name(new, n) & name(ref, near[i]))
            if sizes <= TOLERANCE or same_name or _overlap(s, t) > 0.5:
                couples.append((float(far[i]) + sizes + (0 if same_name else 0.5), n, near[i]))
    for _cost, n, g in sorted(couples):
        if n not in pairs and g in free:
            take(n, g, "near")
    left = [g for g in left if g not in pairs]

    # Moved far: the only one with its name and size in both files.
    def by_kind(m: _Model, guids) -> dict:
        out: dict = {}
        for g in guids:
            if g in m.shapes:
                for word in name(m, g):
                    out.setdefault((_family(m.elements[g]), word, *np.round(m.shapes[g].size, 2).tolist()), []).append(g)
        return {k: v[0] for k, v in out.items() if len(v) == 1}

    here = by_kind(ref, free)
    for k, n in by_kind(new, left).items():
        if n not in pairs and here.get(k) in free:
            take(n, here[k], "name")
    return pairs, counts, offset


# ---------------------------------------------------------------- the changes

def _movement(ref: _Model, a: str, new: _Model, b: str, offset) -> np.ndarray | None:
    """The movement that takes element `a` to element `b`; None when their shapes are not the same."""
    s, t = ref.shapes[a], new.shapes[b]
    if _same_volume(s, t) or (ref.elements[a].HasOpenings if hasattr(ref.elements[a], "HasOpenings") else ()):
        d = t.low - s.low
        m = np.eye(4)
        m[:3, 3] = d
        if _same_shape(s.moved(m), t) or (np.abs(s.high + d - t.high).max() <= TOLERANCE and _same_with_holes(ref, a, new, b)):
            return m
        turn = (offset if offset is not None else np.eye(4)) @ _world(new.elements[b], new.scale) \
            @ np.linalg.inv(_world(ref.elements[a], ref.scale))
        if _same_shape(s.moved(turn), t, 2 * TOLERANCE):
            return turn
    return None


def _same_with_holes(ref: _Model, a: str, new: _Model, b: str) -> bool:
    """Another program can write a wall with its holes already cut."""
    if not getattr(ref.elements[a], "HasOpenings", ()):
        return False
    net = ref.net(a)
    return net is not None and _same_volume(net, new.shapes[b])


def _still(m) -> bool:
    return bool(np.abs(m - np.eye(4))[:3, :3].max() < 1e-4 and np.abs(m[:3, 3]).max() <= TOLERANCE)


def _wall_line(e):
    """(start, direction, normal, thickness) in metres of a straight wall that NicBim can redraw, or None."""
    from . import authoring as A
    from . import curved_walls, modify

    if not e.is_a("IfcWall") or A._layer_set(e) is None or (axis := A._axis_world(e)) is None:
        return None
    if curved_walls.is_curved(e) or modify._foreign_bodies(e) or _parts(e)[1:]:
        return None
    p, q = np.array(axis[0]), np.array(axis[1])
    length = float(np.linalg.norm(q - p))
    if length < 1e-6:
        return None
    d = (q - p) / length
    return p, q, d, np.array([-d[1], d[0]]), A._thickness(A._layer_set(e))


def _along(points, d) -> tuple[float, float]:
    x = points[:, :2] @ d
    return float(x.min()), float(x.max())


def _redrawn_wall(ours: _Model, a: str, t: _Shape):
    """How our wall becomes the returned one by its ends, side and height: {start, end, height, joins}; None when that
    is not enough. `joins`: only the corners are cut in another way."""
    from . import authoring as A

    e, s = ours.elements[a], ours.shapes[a]
    if (line := _wall_line(e)) is None:
        return None
    p, q, d, n, thickness = line
    a0, a1 = _along(s.points, d)
    b0, b1 = _along(t.points, d)
    n0, n1 = _along(s.points, n)
    m0, m1 = _along(t.points, n)
    if abs((m1 - m0) - (n1 - n0)) > TOLERANCE:
        return None  # another thickness or direction
    gross = (b1 - b0) * (m1 - m0) * (t.high[2] - t.low[2])
    if t.volume < 0.35 * gross or abs(t.low[2] - s.low[2]) > TOLERANCE:
        return None  # not a plain wall, or its base moved
    side = n * (m0 - n0)
    ends = [b0 - a0, b1 - a1]
    joined = {r.RelatingConnectionType if r.RelatingElement == e else r.RelatedConnectionType for r in A._path_joins(e)}
    widest = max([thickness, *(A._thickness(A._layer_set(w)) for w in A._connected_walls(e) if A._layer_set(w))])
    for k, end in enumerate(("ATSTART", "ATEND")):
        if end in joined and abs(ends[k]) <= widest + TOLERANCE:
            ends[k] = 0.0  # a corner that the other program cuts in its own way
        elif abs(ends[k]) <= TOLERANCE:
            ends[k] = 0.0
    if np.linalg.norm(side) <= TOLERANCE:
        side = np.zeros(2)
    height = float(t.high[2] - t.low[2])
    same_height = abs(height - float(s.high[2] - s.low[2])) <= TOLERANCE
    out = {"start": (p + d * ends[0] + side).tolist(), "end": (q + d * ends[1] + side).tolist(),
           "height": None if same_height else height}
    out["joins"] = same_height and not any(ends) and not side.any()
    return out


def _shifted_wall(e, m) -> dict | None:
    """The new line of a wall of ours that moved in plan without turning."""
    if abs(m[2, 3]) > TOLERANCE or abs(m[0, 1]) > 1e-9 or (line := _wall_line(e)) is None:
        return None
    p, q = line[:2]
    return {"start": (p + m[:2, 3]).tolist(), "end": (q + m[:2, 3]).tolist(), "height": None, "joins": False}


def _length(value: float) -> str:
    return f"{round(value, 3) + 0.0:.3f}".rstrip("0").rstrip(".") + " m"  # + 0.0: no "-0"


def _describe_move(m) -> str:
    angle = math.degrees(math.atan2(m[1, 0], m[0, 0]))
    if abs(angle) > 0.01:
        return f"turned {angle:.2f}°"
    d = m[:3, 3]
    flat = float(np.linalg.norm(d[:2]))
    parts = ([_length(flat)] if flat > TOLERANCE else []) + ([f"{'up' if d[2] > 0 else 'down'} {_length(abs(d[2]))}"]
                                                              if abs(d[2]) > TOLERANCE else [])
    return "moved " + " and ".join(parts)


def _describe_shape(s: _Shape, t: _Shape, wall) -> str:
    if wall is not None:
        length = float(np.linalg.norm(np.array(wall["end"]) - np.array(wall["start"])))
        return f"length {_length(length)}" + (f", height {_length(wall['height'])}" if wall["height"] else "")
    a, b = s.size, t.size
    return " x ".join(_length(x) for x in a) + " -> " + " x ".join(_length(x) for x in b)


def _equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return str(a).strip() == str(b).strip()
    return math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)


def _label(e) -> str:
    return f"{e.is_a()} {e.Name or ''}".strip()


def _name_of_level(e) -> str:
    level = _level(e)
    return (level.Name or "") if level is not None else ""


def _program(f) -> str:
    try:
        for owner in f.by_type("IfcApplication"):
            return f"{owner.ApplicationFullName or ''} {owner.Version or ''}".strip()
    except (AttributeError, RuntimeError):
        pass
    return ""


def review_file(path: str, sent: str = "") -> str:
    """Compare a returned IFC file with the open model. `sent`: the file that was given to the other program.
    {program, matched, offset, changes: [{id, kind, guid, label, level, detail, conflict, blocked, on}], counts, notes}.
    `on`: worth accepting without looking twice. `blocked`: why it can't be applied here."""
    if B._model is None:
        return B._dump({"ok": False, "error": "no model open"})
    _review.clear()
    try:
        theirs = ifcopenshell.open(path)
        base = ifcopenshell.open(sent) if sent else None
    except Exception as ex:  # noqa: BLE001 - not an IFC file
        return B._dump({"ok": False, "error": f"cannot read the file: {ex}"})
    ours, new = _Model(B._model), _Model(theirs)
    ref = _Model(base) if base is not None else ours
    if not new.elements:
        return B._dump({"ok": False, "error": "the file has no building elements"})
    if base is not None and not set(ref.elements) & set(ours.elements):
        return B._dump({"ok": False, "error": "the sent file is not of this project"})
    pairs, counts, offset = _match(ref, new)
    rows, quiet, notes = [], 0, []
    movements: dict[str, np.ndarray] = {}

    def row(kind, e, detail, *, guid="", theirs="", conflict=False, blocked="", on=True, **apply):
        rows.append({"id": len(rows), "kind": kind, "guid": guid, "label": _label(e), "level": _name_of_level(e),
                     "detail": detail, "conflict": conflict, "blocked": blocked, "on": on and not conflict and not blocked,
                     "theirs": theirs, "apply": apply})

    def hosts_first(item):
        return _host(new.elements[item[0]]) is not None

    for n, r in sorted(pairs.items(), key=hosts_first):
        if r not in ours.elements:
            if n in new.shapes and r in ref.shapes:  # deleted here since; it matters only if they worked on it
                m = _movement(ref, r, new, n, offset)
                if m is None or not _still(m):
                    row("added", new.elements[n], "deleted here, changed in the file", theirs=n, conflict=True)
            continue
        e, x = ours.elements[r], new.elements[n]
        if n in new.shapes and r in ref.shapes and r in ours.shapes:
            t = new.shapes[n]
            changed = _movement(ref, r, new, n, offset)
            if changed is None or not _still(changed):
                mine = changed if ref is ours else _movement(ours, r, new, n, offset)
                here = ref is not ours and not _same_shape(ref.shapes[r], ours.shapes[r])  # changed here too
                wall = _redrawn_wall(ours, r, t) if mine is None else _shifted_wall(e, mine)
                corners = wall is not None and wall["joins"]
                if ref is not ours and changed is None and not corners:  # only the corners are different from the sent wall
                    corners = _only_corners(ours, r, ref.shapes[r], t)
                host = _host(e)
                if mine is not None and _still(mine):
                    pass  # already so here
                elif corners:
                    quiet += 1
                elif mine is not None:
                    movements[r] = mine
                    if host is not None and host.GlobalId in movements and np.allclose(movements[host.GlobalId], mine, atol=2e-3):
                        next(c for c in rows if c["guid"] == host.GlobalId and c["kind"] == "moved")["apply"]["also"].append(r)
                    else:
                        row("moved", e, _describe_move(mine), guid=r, theirs=n, conflict=here, matrix=mine, wall=wall, also=[])
                else:
                    blocked = "it is made of parts: change it by hand" if len(_parts(e)) > 1 or len(_parts(x)) > 1 else ""
                    row("shape", e, _describe_shape(ours.shapes[r], t, wall), guid=r, theirs=n, conflict=here,
                        blocked="" if wall else blocked, wall=wall)
        _describe_data(row, ours, ref, new, e, ref.elements[r], x)
    for g, x in new.spaces.items():
        if g in ours.spaces and (ref is ours or g in ref.spaces):
            _describe_data(row, ours, ref, new, ours.spaces[g], ref.spaces[g], x)
    for n, x in new.elements.items():
        if n in pairs or n not in new.shapes:
            continue
        s = new.shapes[n]
        if ref is not ours and any(_same_box(s, t, SAME_PLACE) and _same_volume(s, t) for t in ours.shapes.values()):
            continue  # here already: this file was merged before
        row("added", x, " x ".join(_length(v) for v in s.size), theirs=n,
            blocked="it is made of parts: link the file to see it" if len(_parts(x)) > 1 else "")
    back = set(pairs.values())
    gone = [r for r in ref.elements if r not in back and r in ours.elements and r in ref.shapes]
    partial = len(gone) > max(5, len(ref.elements) // 3)
    for r in gone:
        here = ref is not ours and r in ours.shapes and not _same_shape(ref.shapes[r], ours.shapes[r])
        row("deleted", ours.elements[r], "not in the file", guid=r, conflict=here, on=base is not None and not partial)
    if partial:
        notes.append("many elements are missing in the file: it can be a part of the model")
    if offset is not None:
        d = np.linalg.inv(offset)[:3, 3]
        angle = math.degrees(math.atan2(offset[0, 1], offset[0, 0]))
        notes.append(f"the file has another origin ({', '.join(_length(v) for v in d)}"
                     + (f", turned {angle:.2f}°" if abs(angle) > 0.01 else "") + "): its elements are compared in ours")
    if quiet:
        notes.append(f"{quiet} wall(s) only have their corners cut in another way: not a change")
    _review.update(model=B._model, theirs=new, offset=offset, rows=rows, pairs=pairs)
    shown = [{k: v for k, v in c.items() if k not in ("apply", "theirs")} for c in rows]
    totals = {k: sum(1 for c in rows if c["kind"] == k) for k in KINDS}
    return B._dump({"ok": True, "program": _program(theirs), "schema": theirs.schema_identifier, "elements": len(new.elements),
                    "matched": counts, "identity": round(len(pairs) / len(new.elements), 4), "changes": shown[:MAX_LINES],
                    "counts": totals, "total": len(rows), "notes": notes, "sent": bool(sent)})


def _only_corners(ours: _Model, r: str, before: _Shape, after: _Shape) -> bool:
    """Whether the returned wall is the sent one with its joined ends cut in another way."""
    from . import authoring as A

    e = ours.elements[r]
    if (line := _wall_line(e)) is None or not A._path_joins(e):
        return False
    _p, _q, d, n, thickness = line
    if np.abs(np.array(_along(before.points, n)) - np.array(_along(after.points, n))).max() > TOLERANCE:
        return False
    if abs(before.low[2] - after.low[2]) > TOLERANCE or abs(before.high[2] - after.high[2]) > TOLERANCE:
        return False
    joined = {x.RelatingConnectionType if x.RelatingElement == e else x.RelatedConnectionType for x in A._path_joins(e)}
    widest = max([thickness, *(A._thickness(A._layer_set(w)) for w in A._connected_walls(e) if A._layer_set(w))])
    ends = np.array(_along(after.points, d)) - np.array(_along(before.points, d))
    return all(abs(x) <= (widest if end in joined else 0.0) + TOLERANCE for x, end in zip(ends, ("ATSTART", "ATEND")))


def _describe_data(row, ours: _Model, ref: _Model, new: _Model, e, r, x) -> None:
    """The changes of an element that are not of its shape: level, properties and name."""
    guid, theirs = e.GlobalId, x.GlobalId
    if not e.is_a("IfcSpace"):
        there, was, here = (_name_of_level(y) for y in (x, r, e))
        if there and there != was and there != here:
            target = _level_map(B._model).get(there)
            row("level", e, f"{here} -> {there}", guid=guid, theirs=theirs, conflict=ref is not ours and was != here,
                blocked="" if target is not None else "there is no level with this name", level=there)
    theirs_p, was_p = new.properties(x), ref.properties(r)
    ours_p = was_p if ref is ours else ours.properties(e)
    changed, fresh, clash = {}, {}, False
    for key, (value, measure) in theirs_p.items():
        if key in ours_p and _equal(ours_p[key][0], value):
            continue
        if key in was_p:
            if not _equal(was_p[key][0], value):
                changed[key] = (value, measure)
                clash = clash or (ref is not ours and (key not in ours_p or not _equal(ours_p[key][0], was_p[key][0])))
        elif key not in ours_p:
            fresh[key] = (value, measure)
    if changed:
        text = "; ".join(f"{p}.{n}: {ours_p.get((p, n), ('none',))[0]} -> {v}" for (p, n), (v, _m) in changed.items())
        row("properties", e, text, guid=guid, theirs=theirs, conflict=clash, values=changed)
    if fresh:
        sets = sorted({p for p, _n in fresh})
        row("new_properties", e, f"{len(fresh)} in {', '.join(sets)}", guid=guid, theirs=theirs, on=False, values=fresh)
    name, was_name = (x.Name or "").strip(), (r.Name or "").strip()
    if name and name != was_name and name != (e.Name or "").strip() and not _REVIT_NAME.match(name):
        row("renamed", e, f"{e.Name or ''} -> {name}", guid=guid, theirs=theirs, on=ref is not ours,
            conflict=ref is not ours and (e.Name or "").strip() != was_name, name=name)


def _level_map(f) -> dict:
    from . import authoring as A

    return {(s.Name or ""): s for s in f.by_type("IfcBuildingStorey") if not A._is_model(s)}


# ---------------------------------------------------------------- applying

class _Failed(Exception):
    pass


def _ok(answer: str) -> dict:
    r = json.loads(answer)
    if not r.get("ok"):
        raise _Failed(r.get("error") or "it could not be done")
    return r


def _place(e, matrix, children: bool) -> None:
    import ifcopenshell.api.geometry

    ifcopenshell.api.geometry.edit_object_placement(B._model, product=e, matrix=matrix, is_si=True,
                                                    should_transform_children=children)


def _move(e, matrix, start: dict) -> list[str]:
    """Put an element where `matrix` takes its first place (`start`), wherever its host has taken it since."""
    fills = getattr(e, "FillsVoids", ()) or ()
    host = _host(e)
    if fills:
        opening = fills[0].RelatingOpeningElement
        _place(opening, matrix @ start[opening.id()], False)
    _place(e, matrix @ start[e.id()], not fills)
    return [e.GlobalId, *([host.GlobalId] if host is not None else [])]


def _copy_body(e, x, theirs: _Model, offset) -> None:
    """The returned element's shape and place, for ours."""
    import ifcopenshell.api.geometry
    import ifcopenshell.util.representation

    f = B._model
    reps = [r for r in (x.Representation.Representations if x.Representation else ()) if r.RepresentationIdentifier == "Body"] \
        or [r for r in (x.Representation.Representations if x.Representation else ())
            if r.RepresentationIdentifier not in ("Axis", "FootPrint", "Annotation", "Box")]
    context = ifcopenshell.util.representation.get_context(f, "Model", "Body", "MODEL_VIEW") \
        or ifcopenshell.util.representation.get_context(f, "Model")
    if not reps or context is None:
        raise _Failed("the file has no shape for it")
    done = {c.id(): context for c in theirs.f.by_type("IfcGeometricRepresentationContext")}
    copies = []
    try:
        for r in reps:
            copies.append(ifcopenshell.util.element.copy_deep(f, r, copied_entities=done))
    except (RuntimeError, ValueError, TypeError) as ex:
        raise _Failed(f"its shape can't be written in {f.schema}: {ex}") from None
    to_units_of(f, copies, theirs.f)
    _copy_colours(theirs, done)
    for c in copies:
        c.RepresentationIdentifier = "Body"
        c.ContextOfItems = context
    if len(copies) > 1:  # one body, as the schema asks
        copies[0].Items = [i for c in copies for i in c.Items]
        for c in copies[1:]:
            f.remove(c)
    for old in list(e.Representation.Representations if e.Representation else ()):
        if old.RepresentationIdentifier in ("Body", "Axis", "FootPrint", "Box"):
            ifcopenshell.api.geometry.unassign_representation(f, product=e, representation=old)
            if not f.get_total_inverses(old):
                ifcopenshell.api.geometry.remove_representation(f, representation=old)
    ifcopenshell.api.geometry.assign_representation(f, product=e, representation=copies[0])
    world = _world(x, theirs.scale)
    _place(e, offset @ world if offset is not None else world, False)


def _copy_colours(theirs: _Model, copied: dict) -> None:
    """The styles of the shapes that were copied: {id in the file: ours}."""
    f = B._model
    for i, ours in list(copied.items()):
        for styled in getattr(theirs.f.by_id(i), "StyledByItem", ()) or ():
            if not ours.is_a("IfcRepresentationItem"):
                continue
            found = [s for x in styled.Styles or () for s in (x.Styles if x.is_a("IfcPresentationStyleAssignment") else (x,))]
            try:
                own = [ifcopenshell.util.element.copy_deep(f, s, copied_entities=theirs.styles) for s in found if s.is_a("IfcSurfaceStyle")]
                if own and f.schema == "IFC2X3":
                    own = [f.create_entity("IfcPresentationStyleAssignment", own)]
                if own:
                    f.create_entity("IfcStyledItem", ours, own, styled.Name)
            except (RuntimeError, ValueError, TypeError):  # a style of another schema: the shape is what matters
                continue


def _set_values(e, values: dict, ours_scale) -> None:
    import ifcopenshell.api.pset

    f = B._model
    sets: dict[str, dict] = {}
    for (pset, name), (value, measure) in values.items():
        if "Positive" in measure and isinstance(value, (int, float)) and value <= 0:
            continue  # not a valid value: other programs write 0 for "unknown"
        if (unit := _MEASURES.get(measure)) and isinstance(value, (int, float)):
            value = value / ours_scale(unit)
        try:
            sets.setdefault(pset, {})[name] = f.create_entity(measure, value)
        except (RuntimeError, TypeError, ValueError):  # a measure of another schema
            sets.setdefault(pset, {})[name] = value
    for pset, props in sets.items():
        own = B._own_pset(e, pset)
        if own is not None and len(B._pset_users(own)) > 1:
            own = ifcopenshell.api.pset.unshare_pset(f, products=[e], pset=own)[0]
        if own is None:
            own = ifcopenshell.api.pset.add_pset(f, product=e, name=pset)
        ifcopenshell.api.pset.edit_pset(f, pset=own, properties=props)


def _add(x, theirs: _Model, offset, made: dict, pairs: dict) -> list[str]:
    """A returned element that is not here: its class, name, properties, type and material by name, shape and level; and
    its opening when it fills one."""
    import ifcopenshell.api.feature
    import ifcopenshell.api.material
    import ifcopenshell.api.root
    import ifcopenshell.api.spatial
    import ifcopenshell.api.type

    from . import authoring as A

    f = B._model
    try:
        e = ifcopenshell.api.root.create_entity(f, ifc_class=_family(x), name=x.Name)
    except RuntimeError:
        e = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy", name=x.Name)
    if _guid_is_free(x.GlobalId):
        e.GlobalId = x.GlobalId  # the next round trip finds it
    for name in _SCALAR:
        value = getattr(x, name, None)
        if value is None:
            continue
        if name.startswith("Overall"):
            value = float(value) * theirs.scale / A._scale()
        try:
            setattr(e, name, value)
        except (AttributeError, RuntimeError, TypeError, ValueError):  # not an attribute, or not a value, of this schema
            pass
    _copy_body(e, x, theirs, offset)
    values = {k: v for k, v in theirs.properties(x).items() if k[0]}
    if values:
        _set_values(e, values, lambda unit: ifcopenshell.util.unit.calculate_unit_scale(f, unit))
    material = ifcopenshell.util.element.get_material(x, should_skip_usage=True)
    names = [m.Name for m in ifcopenshell.util.element.get_materials(x) if m.Name]
    if material is not None and names:
        mine = next((m for m in f.by_type("IfcMaterial") if m.Name == names[0]), None) \
            or ifcopenshell.api.material.add_material(f, name=names[0])
        ifcopenshell.api.material.assign_material(f, products=[e], type="IfcMaterial", material=mine)
    changed = [e.GlobalId]
    fills = getattr(x, "FillsVoids", ()) or ()
    host = _host(x)
    ours = None
    if host is not None:
        ours = made.get(host.GlobalId) or _by_guid(pairs.get(host.GlobalId, ""))
    if fills and ours is not None:
        hole = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement")
        _copy_body(hole, fills[0].RelatingOpeningElement, theirs, offset)
        for item in hole.Representation.Representations:
            item.RepresentationIdentifier = "Body"
        ifcopenshell.api.feature.add_feature(f, feature=hole, element=ours)
        ifcopenshell.api.feature.add_filling(f, opening=hole, element=e)
        if f.schema == "IFC2X3" and (rel := e.FillsVoids[0]).OwnerHistory is None:
            rel.OwnerHistory = e.OwnerHistory
        changed.append(ours.GlobalId)
    levels = _level_map(f)
    level = levels.get(_name_of_level(x))
    if level is None and levels:  # no level of that name: the one under it
        z = float(theirs.shapes[x.GlobalId].low[2])
        under = [s for s in levels.values() if A._elevation(s) <= z + 0.05]
        level = max(under, key=A._elevation) if under else min(levels.values(), key=A._elevation)
    if level is not None:
        ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=level)
    kind = ifcopenshell.util.element.get_type(x)
    if kind is not None and kind.Name:
        mine = next((t for t in f.by_type("IfcTypeObject") if t.Name == kind.Name and t.is_a() == kind.is_a()
                     and not getattr(t, "RepresentationMaps", None) and A._layer_set(t) is None), None)
        if mine is not None:  # its shape came with it: only a type without one of its own can take it
            ifcopenshell.api.type.assign_type(f, related_objects=[e], relating_type=mine, should_map_representations=False)
    for rel in getattr(x, "HasOpenings", ()) or ():
        opening = rel.RelatedOpeningElement
        if not opening.HasFillings and opening.Representation is not None:  # with a door, the door brings it
            hole = ifcopenshell.api.root.create_entity(f, ifc_class="IfcOpeningElement")
            _copy_body(hole, opening, theirs, offset)
            ifcopenshell.api.feature.add_feature(f, feature=hole, element=e)
    made[x.GlobalId] = e
    return changed


def _guid_is_free(guid: str) -> bool:
    return _by_guid(guid) is None


def _by_guid(guid: str):
    try:
        return B._model.by_guid(guid) if guid else None
    except RuntimeError:
        return None


def _rejoin(joins: list, walls: list) -> list:
    """After walls moved: join again those whose ends still meet, and part those that do not."""
    import ifcopenshell.api.geometry

    from . import authoring as A

    f, touched = B._model, list(walls)
    for one, two in joins:
        if one not in walls:
            one, two = two, one
        reach = max(A._thickness(A._layer_set(w)) if A._layer_set(w) else 0.0 for w in (one, two)) + 0.01
        lines = A._axis_world(one), A._axis_world(two)
        meet = None not in lines and min(_distance(p, *lines[k]) for k, line in ((1, lines[0]), (0, lines[1])) for p in line) <= reach
        joined = two in A._connected_walls(one)
        if meet and not joined:
            end = min(lines[0], key=lambda p: _distance(p, *lines[1]))
            ifcopenshell.api.geometry.connect_wall(f, wall1=one, wall2=two, is_atpath=not A._is_at_end(end, two))
        elif joined and not meet:
            for rel in A._path_joins(one):
                if two in (rel.RelatingElement, rel.RelatedElement):
                    f.remove(rel)
        touched += [one, two]
    touched = [w for w in dict.fromkeys(touched) if A._layer_set(w) is not None and A._axis_world(w) is not None]
    for w in touched:
        A._regenerate(f, w)
    return touched


def _distance(p, a, b) -> float:
    """From a point to a line piece."""
    p, a, b = (np.asarray(x, dtype=float) for x in (p, a, b))
    t = float(np.clip((p - a) @ (b - a) / max(float((b - a) @ (b - a)), 1e-12), 0.0, 1.0))
    return float(np.linalg.norm(p - a - t * (b - a)))


def _apply(rows: list, theirs: _Model, offset, pairs: dict) -> None:
    """Inside one step (B._step)."""
    import ifcopenshell.api.spatial

    from . import authoring as A

    f = B._model
    theirs.styles = {}
    scale = ifcopenshell.util.unit.calculate_unit_scale(f)
    start = {p.id(): _world(p, scale) for p in f.by_type("IfcProduct") if getattr(p, "ObjectPlacement", None)}
    order = {"shape": 0, "moved": 0, "added": 1, "level": 2, "properties": 3, "new_properties": 3, "renamed": 3, "deleted": 4}
    walls, joins = [], []
    for c in rows:
        if c["kind"] in ("moved", "shape") and (e := _by_guid(c["guid"])) is not None and _wall_line(e) is not None:
            joins += [(e, w) for w in A._connected_walls(e)]
            walls.append(e)
    made: dict = {}

    def key(c):
        x = theirs.f.by_guid(c["theirs"]) if c["theirs"] else None
        return order[c["kind"]], x is not None and _host(x) is not None  # hosts first

    changed: list[str] = []
    for c in sorted(rows, key=key):
        try:
            kind, what = c["kind"], c["apply"]
            if kind == "added":
                changed += _add(theirs.f.by_guid(c["theirs"]), theirs, offset, made, pairs)
                continue
            e = _by_guid(c["guid"])
            if e is None:
                raise _Failed("it is not in the model any more")
            if kind == "deleted":
                _ok(A.delete_elements(json.dumps([c["guid"]])))
            elif what.get("wall") and kind in ("moved", "shape"):
                w = what["wall"]
                axis = np.array(A._axis_world(e))
                if np.abs(axis - np.array([w["start"], w["end"]])).max() > 1e-6:
                    _ok(A.set_wall_axis(c["guid"], *w["start"], *w["end"]))
                if w["height"]:
                    _ok(A.set_wall_height(json.dumps([c["guid"]]), w["height"]))
                for guid in what.get("also", ()):
                    changed += _move(_by_guid(guid), what["matrix"], start)
            elif kind == "moved":
                changed += _move(e, what["matrix"], start)
                for guid in what["also"]:
                    changed += _move(_by_guid(guid), what["matrix"], start)
            elif kind == "shape":
                _copy_body(e, theirs.f.by_guid(c["theirs"]), theirs, offset)
                changed.append(c["guid"])
            elif kind == "level":
                ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=_level_map(f)[what["level"]])
            elif kind in ("properties", "new_properties"):
                _set_values(e, what["values"], lambda unit: ifcopenshell.util.unit.calculate_unit_scale(f, unit))
            elif kind == "renamed":
                e.Name = what["name"]
        except Exception as ex:
            c["failed"] = str(ex) if isinstance(ex, _Failed) else f"{type(ex).__name__}: {ex}"
            raise
    changed += [w.GlobalId for w in _rejoin(joins, [w for w in walls if _wall_line(w) is not None])]
    alive = [g for g in dict.fromkeys(changed) if _by_guid(g) is not None]
    B._step[0].extend(alive)


def apply_changes(ids_json: str) -> str:
    """Put the chosen changes of the last review in the model, as one undo step. A change that can't be made is left out
    and reported; the others stay. {applied, failed: [{id, label, error}], geometry}."""
    if B._model is None or _review.get("model") is not B._model:
        return B._dump({"ok": False, "error": "review the returned file first"})
    wanted = set(json.loads(ids_json))
    rows = [c for c in _review["rows"] if c["id"] in wanted and not c["blocked"]]
    failed: list[dict] = []
    while rows:
        for c in rows:
            c.pop("failed", None)
        try:
            step = _one_step(rows)
            break
        except Exception as ex:  # noqa: BLE001
            bad = next((c for c in rows if "failed" in c), None)
            if bad is None or len(failed) >= 50:
                return B._dump({"ok": False, "error": f"{type(ex).__name__}: {ex}"})
            failed.append({"id": bad["id"], "label": bad["label"], "error": bad["failed"]})
            rows = [c for c in rows if c is not bad]
    if not rows:
        return B._dump({"ok": False, "error": failed[0]["error"] if failed else "choose at least one change", "failed": failed})
    _review.clear()
    return B._dump({"ok": True, "applied": len(rows), "failed": failed, "changed": len(rows),
                    "geometry": step["geometry"]})


def _one_step(rows: list) -> dict:
    """The rows as one undo step, or nothing of them."""
    B._begin()
    B._step = ([], [])  # the commands called inside join it
    try:
        _apply(rows, _review["theirs"], _review["offset"], _review["pairs"])
        removed = list(dict.fromkeys(B._step[1]))
        changed = [g for g in dict.fromkeys(B._step[0]) if g not in removed]
        B._step = None
        result = B._follow_ups(len(rows), changed, removed)
    except BaseException as failure:
        B._step = None
        B._abort(failure)
        raise
    return B._commit(*result)
