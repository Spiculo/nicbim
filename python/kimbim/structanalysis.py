# SPDX-License-Identifier: GPL-3.0-or-later
"""Structural integrity (D247): loads, supports, a frame analysis and member checks.

From the physical model:

* **Members**: columns, beams and structural members become frame members along their section's
  centroid axis (the D224 analytical axis corrected for the profile offset). Ends within
  ``merge_tolerance`` share a node; a beam end inside a column's section snaps to the column's
  axis (and to its top when it sits on it), and members are split where another member's node lies
  on them. Beams are subdivided about every metre so slab loads follow their real distribution.
* **Supports**: the bottom of a column with nothing under it is fixed or pinned
  (``base_support``); a beam end on a load-bearing wall is pinned. Pinned supports get a token
  rotational spring so a member cannot spin about its own axis.
* **Loads** (EN 1991 defaults): G = self-weight of members (density x area) and slabs (density x
  thickness) plus the superimposed dead load, Q = imposed load by use category (per level,
  ``level_use``), S = snow on roofs. A slab's area load goes to its nearest support — a beam under
  or along it, a bearing wall, or a column under it — which is the 45° envelope for a slab on
  beams all round (one-way action for long panels follows from it). What reaches walls is reported
  as wall line loads.
  Wind along X and Y when a basic wind speed is set (windload, D396).
* **Horizontal forces**: wind (windload) and earthquake (seismic) act on a second model with the walls that
  brace the building (lateral, D402). Its results are added to those of the gravity loads, which stay on the
  frame above. When the building is flexible, that model has second-order effects (``second_order``, D403).
* **Combinations** come from the settings, with the defaults of the project's design code (``design_code``), plus
  the project's own.
* **Checks**: steel (EN 1993 cross-section N/A + My/Wy + Mz/Wz with the flexural buckling
  reduction χ from curve b for compression, and shear), timber (the same with its bending
  strength), concrete (the bars it needs, concrete.py, D404; a section that is not a rectangle or a circle: only
  its compressive stress), and deflection against L/250 (L/125 cantilevers) in the SLS combination.
* **Foundations** (soil, D405): pressure on the soil, sliding and lifting of the footings, or the size they need.

Results go to ``KIMBIM_StructuralResult`` on each physical member, and in IFC4 to the analysis
model: supports (IfcStructuralPointConnection + IfcBoundaryNodeCondition), load cases and
combinations (IfcStructuralLoadGroup), member line loads (IfcStructuralCurveAction) and the
support reactions (IfcStructuralPointReaction in an IfcStructuralResultGroup per combination).

This is a design aid for early checks, not a certified calculation.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import ifcopenshell
import ifcopenshell.api.pset
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import concrete, designcodes, engsettings, frame, lateral, sections, seismic, soil, windload

RESULT_PSET = "KIMBIM_StructuralResult"
TAG = "KIMBIM analysis"
RESULT_CLASSES = ("IfcColumn", "IfcBeam", "IfcMember", "IfcWall", "IfcSlab", "IfcRoof", "IfcFooting")
CASES = ("G", "Q", "S")
METHOD = ("Elastic 3D frame (direct stiffness); slab loads to the nearest support; steel after EN 1993-1-1 cross-section "
          "and flexural buckling (curve b); loads, combinations and concrete after the design code of the settings")
PINNED = (True, True, True, False, False, False)  # translations held; spin about members held separately
COLOURS = {"pass": "#2e9e44", "warn": "#e0a100", "fail": "#d0312d", "none": "#9a9a9a"}


@dataclass
class Member:
    element: object
    kind: str  # column | beam | member
    a: np.ndarray
    b: np.ndarray
    zref: np.ndarray
    section: dict
    material: dict
    material_name: str
    category: str
    subs: list = field(default_factory=list)  # [(frame member index, t0, t1)]

    @property
    def length(self) -> float:
        return float(np.linalg.norm(self.b - self.a))


@dataclass
class Analysis:
    nodes: list
    members: list  # physical Member
    frame_members: list  # dicts for frame.solve
    supports: dict
    cases: dict  # case -> {"node": {i: 6 values}, "member": [{member, w}]}
    wall_loads: dict  # wall guid -> {case: kN}
    slab_loads: dict  # slab guid -> {case: kN, "area": m2, "dropped": bool}
    warnings: list
    excluded: list  # physical members left out (unsupported parts)
    support_kind: dict  # node -> "fixed" | "pinned" | "wall"
    wind: dict | None = None  # what windload applied (D396)
    suction: dict | None = None  # on roofs (D402)
    wall_nodes: dict = field(default_factory=dict)  # support node on a wall -> the wall's guid
    lateral: object = None  # lateral.Lateral (D402)
    quake: dict | None = None
    slab_columns: dict = field(default_factory=dict)  # slab guid -> [(ultimate kN is found later) node, tributary m2]


# ---------------------------------------------------------------- geometry

def _scale() -> float:
    return A._scale()


def _body(element):
    rep = getattr(element, "Representation", None)
    for shape in (rep.Representations if rep else ()):
        if shape.RepresentationIdentifier not in (None, "Body", "Facetation"):
            continue
        for item in shape.Items or ():
            if item.is_a("IfcMappedItem"):
                continue
            if item.is_a("IfcExtrudedAreaSolid"):
                return item
    return None


def member_axis(element):
    """(start, end, zref, profile) in metres: the section centroid's line along the extrusion, and the
    profile's Y direction (the section depth) as the member's local z reference."""
    item = _body(element)
    if item is None:
        return None
    s = _scale()
    M = np.array(ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement), float)
    P = np.array(ifcopenshell.util.placement.get_axis2placement(item.Position), float) if item.Position else np.eye(4)
    W = M @ P
    profile = item.SweptArea
    centre = np.zeros(2)
    if getattr(profile, "Position", None) is not None:
        centre = np.array(ifcopenshell.util.placement.get_axis2placement(profile.Position), float)[:2, 3]
    # outlines (arbitrary, L, T, U, C, Z) are not centred on their origin: use their centroid
    pts = sections._curve_points(getattr(profile, "OuterCurve", None), 1.0)
    if not pts:
        pts, _kind = sections._shape_points(profile, 1.0)
    if pts:
        centre = centre + _centroid(np.array(pts, float))
    d = np.array(item.ExtrudedDirection.DirectionRatios, float)
    d = d / np.linalg.norm(d)
    start = W @ np.array([centre[0], centre[1], 0.0, 1.0])
    end = W @ np.array([*(np.array([centre[0], centre[1], 0.0]) + d * float(item.Depth)), 1.0])
    zref = W[:3, :3] @ np.array([0.0, 1.0, 0.0])
    return start[:3] * s, end[:3] * s, zref / np.linalg.norm(zref), profile


def mesh(element):
    """(world points (n, 3) in metres, triangles (m, 3) indices) of a tessellated or faceted body."""
    rep = getattr(element, "Representation", None)
    if rep is None:
        return None
    s = _scale()
    M = np.array(ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement), float)
    points, tris = [], []

    def add(item, T):
        if item.is_a("IfcMappedItem"):
            src = item.MappingSource
            origin = np.eye(4)
            if src.MappingOrigin is not None and src.MappingOrigin.is_a("IfcAxis2Placement3D"):
                origin = np.array(ifcopenshell.util.placement.get_axis2placement(src.MappingOrigin), float)
            target = np.eye(4)
            tgt = item.MappingTarget
            if tgt is not None and tgt.is_a("IfcCartesianTransformationOperator3D"):
                target[:3, 3] = tgt.LocalOrigin.Coordinates[:3]
                target[:3, :3] *= float(tgt.Scale or 1.0)
            for sub in src.MappedRepresentation.Items or ():
                add(sub, T @ target @ origin)
            return
        if item.is_a("IfcTriangulatedFaceSet") or item.is_a("IfcPolygonalFaceSet"):
            base = len(points)
            coords = np.array(item.Coordinates.CoordList, float)
            world = (T @ np.c_[coords, np.ones(len(coords))].T).T[:, :3] * s
            points.extend(world)
            if item.is_a("IfcTriangulatedFaceSet"):
                for t in item.CoordIndex:
                    tris.append([base + int(i) - 1 for i in t])
            else:
                for face in item.Faces:
                    idx = [base + int(i) - 1 for i in face.CoordIndex]
                    tris.extend([idx[0], idx[k], idx[k + 1]] for k in range(1, len(idx) - 1))
            return
        if item.is_a("IfcFacetedBrep"):
            for face in item.Outer.CfsFaces:
                for bound in face.Bounds:
                    loop = bound.Bound
                    if not loop.is_a("IfcPolyLoop"):
                        continue
                    base = len(points)
                    for pt in loop.Polygon:
                        c = list(pt.Coordinates) + [0.0] * (3 - len(pt.Coordinates))
                        points.append((T @ np.array([*c, 1.0]))[:3] * s)
                    n = len(loop.Polygon)
                    if bound.Orientation:
                        tris.extend([base, base + k, base + k + 1] for k in range(1, n - 1))
                    else:
                        tris.extend([base, base + k + 1, base + k] for k in range(1, n - 1))

    for shape in rep.Representations or ():
        if shape.RepresentationIdentifier not in (None, "Body", "Facetation"):
            continue
        for item in shape.Items or ():
            add(item, M)
    if len(points) < 4:
        return None
    return np.array(points), np.array(tris, int).reshape(-1, 3)


def mesh_member(element):
    """(start, end, zref, section) of a linear member from its mesh: the principal direction is the
    axis and the extents across it a solid rectangle (an estimate: an I section is overrated)."""
    got = mesh(element)
    if got is None:
        return None
    pts, _tris = got
    centre = pts.mean(axis=0)
    _u, _s, vt = np.linalg.svd(pts - centre, full_matrices=False)
    axis, v2, v3 = vt[0], vt[1], vt[2]
    along = (pts - centre) @ axis
    e2 = (pts - centre) @ v2
    e3 = (pts - centre) @ v3
    length = float(along.max() - along.min())
    d2, d3 = float(e2.max() - e2.min()), float(e3.max() - e3.min())
    if min(d2, d3) <= 0 or length < 2 * max(d2, d3):
        return None  # not a linear member
    mid = centre + v2 * (e2.max() + e2.min()) / 2 + v3 * (e3.max() + e3.min()) / 2
    start = mid + axis * along.min()
    end = mid + axis * along.max()
    if start[2] > end[2] + 1e-6:
        start, end = end, start
    if abs(v3[2]) > abs(v2[2]):  # the depth is the cross direction nearer vertical
        zref, b, h = v3, d2, d3
    else:
        zref, b, h = v2, d3, d2
    sec = {"kind": "estimated", "A": b * h, "Iy": b * h ** 3 / 12, "Iz": h * b ** 3 / 12,
           "J": sections._rect_j(b, h), "Wy": b * h * h / 6, "Wz": h * b * b / 6, "h": h, "b": b}
    return start, end, zref, sec


def mesh_slab(element):
    """(convex outline, z bottom, z top, thickness = volume / plan area) of a tessellated slab."""
    got = mesh(element)
    if got is None:
        return None
    pts, tris = got
    hull = _convex_hull(pts[:, :2])
    if len(hull) < 3:
        return None
    area = _polygon_area(hull)
    if area < 1e-6:
        return None
    volume = 0.0
    for a, b, c in tris:
        volume += float(np.dot(pts[a], np.cross(pts[b], pts[c]))) / 6
    thickness = abs(volume) / area if abs(volume) > 1e-9 else float(pts[:, 2].max() - pts[:, 2].min())
    return hull, float(pts[:, 2].min()), float(pts[:, 2].max()), thickness


def _convex_hull(p: np.ndarray) -> np.ndarray:
    pts = sorted(set(map(tuple, np.round(p, 6))))
    if len(pts) < 3:
        return np.array(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for q in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 0:
            lower.pop()
        lower.append(q)
    for q in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 0:
            upper.pop()
        upper.append(q)
    return np.array(lower[:-1] + upper[:-1])


def _centroid(pts: np.ndarray) -> np.ndarray:
    x, y = pts[:, 0], pts[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    a = c.sum() / 2
    if abs(a) < 1e-12:
        return pts.mean(axis=0)
    return np.array([((x + x1) * c).sum() / (6 * a), ((y + y1) * c).sum() / (6 * a)])


def _slab_outline(slab):
    """(2D outline points in metres, z bottom, z top, thickness) of a slab or roof slab."""
    item = _body(slab)
    if item is None:
        return mesh_slab(slab)
    s = _scale()
    M = np.array(ifcopenshell.util.placement.get_local_placement(slab.ObjectPlacement), float)
    P = np.array(ifcopenshell.util.placement.get_axis2placement(item.Position), float) if item.Position else np.eye(4)
    W = M @ P
    profile = item.SweptArea
    pts = sections._curve_points(getattr(profile, "OuterCurve", None), 1.0)
    if not pts and profile.is_a("IfcRectangleProfileDef"):
        x, y = float(profile.XDim) / 2, float(profile.YDim) / 2
        pts = [(-x, -y), (x, -y), (x, y), (-x, y)]
    if len(pts) < 3:
        return None
    if getattr(profile, "Position", None) is not None:
        Pp = np.array(ifcopenshell.util.placement.get_axis2placement(profile.Position), float)
        pts = [tuple((Pp @ np.array([x, y, 0, 1.0]))[:2]) for x, y in pts]
    d = np.array(item.ExtrudedDirection.DirectionRatios, float)
    depth = float(item.Depth)
    bottom = [(W @ np.array([x, y, 0.0, 1.0]))[:3] * s for x, y in pts]
    top = [(W @ np.array([x + d[0] * depth, y + d[1] * depth, d[2] * depth, 1.0]))[:3] * s for x, y in pts]
    z0 = min(min(p[2] for p in bottom), min(p[2] for p in top))
    z1 = max(max(p[2] for p in bottom), max(p[2] for p in top))
    return np.array([p[:2] for p in bottom]), z0, z1, z1 - z0


def _wall_line(wall):
    """(2D axis start, end, thickness, top z, bottom z) of a straight wall, in metres."""
    s = _scale()
    M = np.array(ifcopenshell.util.placement.get_local_placement(wall.ObjectPlacement), float)
    axis = None
    rep = getattr(wall, "Representation", None)
    for shape in (rep.Representations if rep else ()):
        if shape.RepresentationIdentifier == "Axis":
            for item in shape.Items or ():
                pts = sections._curve_points(item, 1.0)
                if len(pts) >= 2:
                    axis = (pts[0], pts[-1])
    item = _body(wall)
    if item is None:
        return _mesh_wall(wall)
    depth = float(item.Depth)
    thickness = 0.0
    profile = item.SweptArea
    ppts = sections._curve_points(getattr(profile, "OuterCurve", None), 1.0)
    if profile.is_a("IfcRectangleProfileDef"):
        thickness = float(profile.YDim)
    elif ppts:
        ys = [p[1] for p in ppts]
        thickness = max(ys) - min(ys)
        if axis is None:
            xs = [p[0] for p in ppts]
            mid = (max(ys) + min(ys)) / 2
            axis = ((min(xs), mid), (max(xs), mid))
    if axis is None:
        return None
    a = (M @ np.array([axis[0][0], axis[0][1], 0.0, 1.0]))[:3] * s
    b = (M @ np.array([axis[1][0], axis[1][1], 0.0, 1.0]))[:3] * s
    return a[:2], b[:2], thickness * s, float(a[2] + depth * s), float(a[2])


def _mesh_wall(wall):
    """A tessellated wall's axis: its longer horizontal direction through the middle of its plan."""
    got = mesh(wall)
    if got is None:
        return None
    pts, _tris = got
    xy = pts[:, :2]
    centre = xy.mean(axis=0)
    _u, _s, vt = np.linalg.svd(xy - centre, full_matrices=False)
    d, n = vt[0], vt[1]
    along = (xy - centre) @ d
    across = (xy - centre) @ n
    thickness = float(across.max() - across.min())
    if thickness <= 0 or float(along.max() - along.min()) < thickness:
        return None
    mid = centre + n * (across.max() + across.min()) / 2
    return mid + d * along.min(), mid + d * along.max(), thickness, float(pts[:, 2].max()), float(pts[:, 2].min())


def _crossing(a, b, c, d):
    """(t along ab, u along cd) where two 2D segments' lines cross, or (None, None) if parallel."""
    r, q = b - a, d - c
    den = r[0] * q[1] - r[1] * q[0]
    if abs(den) < 1e-12:
        return None, None
    w = c - a
    t = (w[0] * q[1] - w[1] * q[0]) / den
    u = (w[0] * r[1] - w[1] * r[0]) / den
    return float(t), float(u)


def _seg_distance(points: np.ndarray, a: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Distances of 2D points to segment ab and their parameter t (0..1) along it."""
    ab = b - a
    L2 = float(ab @ ab)
    if L2 < 1e-12:
        return np.linalg.norm(points - a, axis=1), np.zeros(len(points))
    t = np.clip(((points - a) @ ab) / L2, 0.0, 1.0)
    return np.linalg.norm(points - (a + np.outer(t, ab)), axis=1), t


def _inside(points: np.ndarray, poly: np.ndarray) -> np.ndarray:
    x, y = points[:, 0], points[:, 1]
    inside = np.zeros(len(points), bool)
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        cross = ((y0 > y) != (y1 > y))
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
        inside ^= cross & (x < xi)
    return inside


def _polygon_area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2)


# ---------------------------------------------------------------- materials

def _material_names(element) -> list[tuple[str, str]]:
    """[(name, category)] of the element's materials (profile/layer/constituent sets included)."""
    out = []
    mat = ifcopenshell.util.element.get_material(element, should_skip_usage=True)
    if mat is None:
        etype = ifcopenshell.util.element.get_type(element)
        mat = ifcopenshell.util.element.get_material(etype, should_skip_usage=True) if etype else None
    if mat is None:
        return out
    items = []
    if mat.is_a("IfcMaterial"):
        items = [mat]
    elif mat.is_a("IfcMaterialProfileSet"):
        items = [p.Material for p in mat.MaterialProfiles or () if p.Material]
    elif mat.is_a("IfcMaterialLayerSet"):
        items = [l.Material for l in mat.MaterialLayers or () if l.Material]
    elif mat.is_a("IfcMaterialConstituentSet"):
        items = [c.Material for c in mat.MaterialConstituents or () if c.Material]
    elif mat.is_a("IfcMaterialList"):
        items = list(mat.Materials or ())
    for m in items:
        out.append((m.Name or "", getattr(m, "Category", None) or ""))
    return out


CATEGORY_WORDS = {
    "masonry": ("masonry", "mampost", "brick", "ladrillo", "block", "bloque", "cerámic", "ceramic", "mauerwerk", "brique"),
    "steel": ("steel", "acero", "s235", "s275", "s355", "s420", "s460", "metal", "acier", "stahl"),
    "concrete": ("concrete", "hormig", "concreto", "beton", "c20", "c25", "c30", "c35", "c40", "cement"),
    "timber": ("timber", "wood", "madera", "glulam", "gl24", "gl28", "c16", "c24", "clt", "holz", "bois"),
}


def material_for(element, settings: dict, kind: str, section: dict | None) -> tuple[dict, str, str, str | None]:
    """(properties, name, category, warning) for a member, from its material name or category."""
    table = settings["materials"]
    names = _material_names(element)
    for name, category in names:
        if name in table:
            return table[name], name, _category_of(name, category) or "steel", None
    for name, category in names:
        cat = _category_of(name, category)
        if cat and cat in table:
            return table[cat], name, cat, None
    guess = "steel" if section and section.get("kind") in ("I", "L", "T", "U", "C", "Z", "rectangle_hollow",
                                                             "circle_hollow") else "concrete"
    label = names[0][0] if names else "no material"
    return table[guess], label, guess, (f"{element.Name or element.is_a()}: material '{label}' is not in the "
                                       f"structural materials table, analysed as {guess}")


def _category_of(name: str, category: str) -> str:
    text = f"{name} {category}".lower()
    for cat, words in CATEGORY_WORDS.items():
        if any(w in text for w in words):
            return cat
    return ""


# ---------------------------------------------------------------- building the model

def _physical_members(settings, warnings) -> list[Member]:
    out = []
    f = B._model
    for cls, kind in (("IfcColumn", "column"), ("IfcBeam", "beam"), ("IfcMember", "member")):
        for e in f.by_type(cls):
            axis = member_axis(e)
            if axis is None:
                estimate = mesh_member(e)
                if estimate is None:
                    warnings.append(f"{e.Name or cls}: neither an extruded profile nor a linear shape, left out")
                    continue
                a, b, zref, sec = estimate
                warnings.append(f"{e.Name or cls}: no profile, section estimated from its shape as a "
                                f"{sec['b'] * 1000:.0f} x {sec['h'] * 1000:.0f} mm solid")
            else:
                a, b, zref, profile = axis
                sec = sections.section(profile, _scale())
                if sec is None:
                    warnings.append(f"{e.Name or cls}: profile {profile.is_a()} is not supported, left out")
                    continue
            if np.linalg.norm(b - a) < 0.05:
                continue
            props, name, category, warning = material_for(e, settings, kind, sec)
            if warning:
                warnings.append(warning)
            out.append(Member(e, kind, a, b, zref, sec, props, name, category))
    return out


def _snap_to_columns(members: list[Member], tol: float) -> None:
    columns = [m for m in members if m.kind == "column"]
    if not columns:
        return
    A0 = np.array([c.a for c in columns])
    D = np.array([c.b - c.a for c in columns])
    L = np.linalg.norm(D, axis=1)
    upright = np.abs(D[:, 2]) > 0.5 * L
    reach = np.array([max(c.section["b"], c.section["h"]) / 2 for c in columns]) + tol
    for m in members:
        if m.kind == "column":
            continue
        for end in ("a", "b"):
            p = getattr(m, end)
            t = np.einsum("ij,ij->i", p - A0, D) / (L * L)
            q = A0 + D * np.clip(t, 0, 1)[:, None]
            on_axis = A0 + D * t[:, None]
            horizontal = np.where(upright, np.linalg.norm((p - on_axis)[:, :2], axis=1), np.linalg.norm(p - q, axis=1))
            ok = (horizontal <= reach) & (t >= -tol / L) & ((t - 1) * L <= m.section["h"] + tol)
            hits = np.nonzero(ok)[0]
            if len(hits):
                setattr(m, end, q[hits[0]].copy())


def _merge_nodes(points: list[np.ndarray], tol: float) -> tuple[list[np.ndarray], list[int]]:
    """Points within `tol` share a node (a spatial hash: cells of `tol`, neighbours checked)."""
    nodes: list[np.ndarray] = []
    index = []
    cells: dict[tuple, list[int]] = {}
    for p in points:
        key = tuple(int(np.floor(v / tol)) for v in p)
        found = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for i in cells.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        if np.linalg.norm(p - nodes[i]) <= tol:
                            found = i
                            break
                    if found is not None:
                        break
                if found is not None:
                    break
            if found is not None:
                break
        if found is None:
            nodes.append(p.copy())
            found = len(nodes) - 1
            cells.setdefault(key, []).append(found)
        index.append(found)
    return nodes, index


def _bearing_walls(settings) -> list:
    mode = settings["bearing_walls"]
    if mode == "none":
        return []
    out = []
    for w in B._model.by_type("IfcWall"):
        common = ifcopenshell.util.element.get_pset(w, "Pset_WallCommon") or {}
        bearing = common.get("LoadBearing")
        if (mode == "marked_only" and bearing is True) or (mode == "unless_marked" and bearing is not False):
            line = _wall_line(w)
            if line is not None:
                out.append((w, *line))
    return out


def build(settings: dict | None = None) -> Analysis:
    """The analysis model of the open model (see the module notes)."""
    settings = settings or engsettings.get("structure_settings")
    tol = float(settings["merge_tolerance"])
    warnings: list[str] = []
    members = _physical_members(settings, warnings)
    _snap_to_columns(members, tol)
    walls = _bearing_walls(settings)
    nodes, index = _merge_nodes([p for m in members for p in (m.a, m.b)], tol)
    end_nodes = [(index[2 * k], index[2 * k + 1]) for k in range(len(members))]
    # where a beam passes over a bearing wall's top away from its ends, it bears there too
    bearing_nodes: set[int] = set()
    wall_nodes: dict[int, str] = {}
    over_wall: dict[int, list] = {}
    for k, m in enumerate(members):
        if m.kind == "column":
            continue
        for _w, wa, wb, thick, top, bottom in walls:
            t, u = _crossing(m.a[:2], m.b[:2], wa, wb)
            if t is None or not (0.0 < u < 1.0):
                continue
            L = m.length
            if t * L <= thick / 2 + tol or (1 - t) * L <= thick / 2 + tol:
                continue  # at an end: the end check below handles it
            q = m.a + (m.b - m.a) * t
            if bottom - tol <= q[2] <= top + m.section["h"] + 0.3:  # on the top, or built into the wall
                nodes.append(q)
                over_wall.setdefault(k, []).append((t, len(nodes) - 1))
                bearing_nodes.add(len(nodes) - 1)
                wall_nodes[len(nodes) - 1] = _w.GlobalId
    # split members at nodes lying on them, and subdivide beams about every metre
    frame_members = []
    for k, m in enumerate(members):
        i0, j0 = end_nodes[k]
        d = m.b - m.a
        L = m.length
        cuts = list(over_wall.get(k, []))
        own = {n for _t, n in cuts} | {i0, j0}
        P = np.asarray(nodes)
        ts = (P - m.a) @ d / (L * L)
        off = np.linalg.norm(m.a + np.outer(ts, d) - P, axis=1)
        for n_i in np.nonzero((ts > tol / L) & (ts < 1 - tol / L) & (off <= tol))[0]:
            if int(n_i) not in own:
                cuts.append((float(ts[n_i]), int(n_i)))
        cuts.sort()
        chain = [(0.0, i0)] + cuts + [(1.0, j0)]
        for (t0, n0), (t1, n1) in zip(chain, chain[1:]):
            mat, sec = m.material, m.section
            frame_members.append({"i": n0, "j": n1, "E": mat["E"], "G": mat["G"], "A": sec["A"], "Iy": sec["Iy"],
                                  "Iz": sec["Iz"], "J": max(sec["J"], 1e-9), "zref": m.zref, "phys": k})
            m.subs.append((len(frame_members) - 1, t0, t1))
    # supports
    supports, support_kind = {}, {}
    pinned = settings["base_support"] == "pinned"
    on_top = {}  # nodes that are the top or an interior node of something
    for fm in frame_members:
        lo, hi = (fm["i"], fm["j"]) if nodes[fm["i"]][2] <= nodes[fm["j"]][2] else (fm["j"], fm["i"])
        on_top.setdefault(hi, 0)
        on_top[hi] += 1
    lowest_of_column = {}
    for k, m in enumerate(members):
        if m.kind != "column":
            continue
        sub = m.subs[0] if m.a[2] <= m.b[2] else m.subs[-1]
        fm = frame_members[sub[0]]
        low = fm["i"] if nodes[fm["i"]][2] <= nodes[fm["j"]][2] else fm["j"]
        lowest_of_column[low] = k
    for node in lowest_of_column:
        below = any(node in (fm["i"], fm["j"]) and max(nodes[fm["i"]][2], nodes[fm["j"]][2]) > nodes[node][2] + tol
                    and min(nodes[fm["i"]][2], nodes[fm["j"]][2]) < nodes[node][2] - tol for fm in frame_members)
        lower_member = any(node in (fm["i"], fm["j"]) and min(nodes[fm["i"]][2], nodes[fm["j"]][2]) < nodes[node][2] - tol
                           for fm in frame_members)
        if below or lower_member:
            continue
        if pinned:
            supports[node] = PINNED
            support_kind[node] = "pinned"
        else:
            supports[node] = (True,) * 6
            support_kind[node] = "fixed"
    degree = {}
    for fm in frame_members:
        for n_ in (fm["i"], fm["j"]):
            degree[n_] = degree.get(n_, 0) + 1
    for k, m in enumerate(members):  # beam ends on bearing walls
        if m.kind == "column":
            continue
        for end, p in (("a", m.a), ("b", m.b)):
            node = end_nodes[k][0 if end == "a" else 1]
            if node in supports:
                continue
            for w, wa, wb, thick, top, bottom in walls:
                dist, _t = _seg_distance(p[None, :2], wa, wb)
                if dist[0] <= thick / 2 + tol + 0.05 and bottom - tol <= p[2] <= top + m.section["h"] + 0.3:
                    supports[node] = PINNED
                    support_kind[node] = "wall"
                    wall_nodes[node] = w.GlobalId
                    break
    for node in bearing_nodes:
        supports[node] = PINNED
        support_kind[node] = "wall"
    soil.springs(supports, nodes, settings)
    analysis = Analysis(nodes=nodes, members=members, frame_members=frame_members, supports=supports,
                        cases={c: {"node": {}, "member": []} for c in CASES}, wall_loads={}, slab_loads={},
                        warnings=warnings, excluded=[], support_kind=support_kind, wall_nodes=wall_nodes)
    _self_weight(analysis)
    analysis.suction = windload.roof(analysis, settings, walls)
    if analysis.suction:
        analysis.cases["U"] = {"node": {}, "member": []}
    _slab_loads(analysis, settings, walls)
    _drop_unsupported(analysis)
    return analysis


def _self_weight(an: Analysis) -> None:
    for k, m in enumerate(an.members):
        w = m.material["density"] * m.section["A"]
        for idx, _t0, _t1 in m.subs:
            an.cases["G"]["member"].append({"member": idx, "w": (0.0, 0.0, -w)})


def _storey_name(element) -> str:
    container = ifcopenshell.util.element.get_container(element)
    if container is None:
        agg = ifcopenshell.util.element.get_aggregate(element)
        container = ifcopenshell.util.element.get_container(agg) if agg else None
    return (container.Name or "") if container is not None else ""


def _is_roof(slab) -> bool:
    if slab.is_a("IfcRoof"):
        return True
    if getattr(slab, "PredefinedType", None) == "ROOF":
        return True
    agg = ifcopenshell.util.element.get_aggregate(slab)
    return bool(agg is not None and agg.is_a("IfcRoof"))


def _slabs():
    """Slabs that carry loads, and roofs that are one element (not made of slab parts)."""
    out = []
    for s in B._model.by_type("IfcSlab"):
        if getattr(s, "PredefinedType", None) in ("LANDING", "BASESLAB"):
            continue
        out.append(s)
    for r in B._model.by_type("IfcRoof"):
        if not any(rel.RelatedObjects for rel in getattr(r, "IsDecomposedBy", ()) or ()):
            out.append(r)
    return out


def _slab_loads(an: Analysis, settings: dict, walls: list) -> None:
    concrete = settings["materials"].get("concrete", {"density": 25.0})
    use_loads = settings["use_loads"]
    level_use = settings.get("level_use") or {}
    for slab in _slabs():
        outline = _slab_outline(slab)
        if outline is None:
            continue
        poly, z0, z1, thickness = outline
        area = _polygon_area(poly)
        if area < 0.01:
            continue
        roof = _is_roof(slab)
        props, _name, _cat, _w = material_for(slab, settings, "slab", None)
        density = props.get("density", concrete["density"])
        g = density * thickness + float(settings["superimposed_dead"])
        use = level_use.get(_storey_name(slab), settings["default_use"])
        if roof:
            use = "H"
        if use not in use_loads:
            an.warnings.append(f"{slab.Name or 'Slab'}: use category '{use}' has no load, {settings['default_use']} used")
            use = settings["default_use"]
        q = float(use_loads.get(use, 2.0))
        sn = float(settings["snow"]) if roof else 0.0
        # supports of this slab: beams under/along it, bearing walls under it, columns under it
        lines, points = [], []  # (kind, ref, a2, b2) / (node, xy)
        for k, m in enumerate(an.members):
            if m.kind == "column":
                top = m.a if m.a[2] >= m.b[2] else m.b
                if z0 - 0.15 - 0.3 <= top[2] <= z1 + 0.15 and (
                        _inside(top[None, :2], poly)[0] or _seg_dist_poly(top[:2], poly) <= 0.3):
                    top_node = _nearest_node(an, top)
                    points.append(("column", top_node, top[:2]))
                continue
            if abs(m.a[2] - m.b[2]) > 0.25 * m.length:  # sloping members do not carry slabs here
                continue
            zmid = (m.a[2] + m.b[2]) / 2
            if not (z0 - m.section["h"] - 0.15 <= zmid <= z1 + 0.05):
                continue
            mid = (m.a[:2] + m.b[:2]) / 2
            if _inside(mid[None, :], poly)[0] or _seg_dist_poly(mid, poly) <= 0.3:
                lines.append(("beam", k, m.a[:2], m.b[:2]))
        for w, wa, wb, thick, top, _bottom in walls:
            if abs(top - z0) <= 0.3 or (z0 - 0.3 <= top <= z1):
                mid = (wa + wb) / 2
                if _inside(mid[None, :], poly)[0] or _seg_dist_poly(mid, poly) <= thick / 2 + 0.3:
                    lines.append(("wall", w.GlobalId, wa, wb))
        record = {"area": round(area, 3), "G": g * area, "Q": q * area, "S": sn * area, "use": use, "dropped": False}
        an.slab_loads[slab.GlobalId] = record
        if not lines and not points:
            record["dropped"] = True
            an.warnings.append(f"{slab.Name or 'Slab'}: nothing supports it (no beams, bearing walls or columns "
                               f"found under it); its load is not in the analysis")
            continue
        # sample the slab and give each cell to its nearest support
        xmin, ymin = poly.min(axis=0)
        xmax, ymax = poly.max(axis=0)
        cell = max(0.1, math.sqrt(area / 6000.0))
        xs = np.arange(xmin + cell / 2, xmax, cell)
        ys = np.arange(ymin + cell / 2, ymax, cell)
        grid = np.array([(x, y) for y in ys for x in xs]) if len(xs) and len(ys) else np.zeros((0, 2))
        grid = grid[_inside(grid, poly)] if len(grid) else grid
        if not len(grid):
            grid = poly.mean(axis=0)[None, :]
        weight = area / len(grid)  # m2 per sample
        lift = windload.roof_suction(an.suction, grid) if roof and an.suction else None
        dists, params = [], []
        for _kind, _ref, a2, b2 in lines:
            dd, tt = _seg_distance(grid, a2, b2)
            dists.append(dd)
            params.append(tt)
        for _kind, _node, xy in points:
            dists.append(np.linalg.norm(grid - xy, axis=1))
            params.append(np.zeros(len(grid)))
        D = np.vstack(dists)
        ties = D <= D.min(axis=0) + 1e-9  # a cell equally near several supports is shared between them
        fraction = ties / ties.sum(axis=0)
        record["reach"], record["thickness"] = float(D.min(axis=0).max()), thickness
        record["material"], record["category"] = _name, _cat
        for si in range(len(lines) + len(points)):
            mask = fraction[si] > 0
            if not mask.any():
                continue
            cell_share = fraction[si][mask] * weight  # m2 per cell
            share = float(cell_share.sum())  # m2
            if si < len(lines):
                kind, ref, _a2, _b2 = lines[si]
                if kind == "wall":
                    rec = an.wall_loads.setdefault(ref, {c: 0.0 for c in CASES})
                    for c, v in (("G", g), ("Q", q), ("S", sn)):
                        rec[c] += v * share
                    if lift is not None:
                        rec["U"] = rec.get("U", 0.0) - float((cell_share * lift[mask]).sum())
                    continue
                m = an.members[ref]
                tt = params[si][mask]
                for idx, t0, t1 in m.subs:
                    sel = (tt >= t0) & ((tt < t1) | (t1 >= 1.0))
                    if not sel.any():
                        continue
                    length = (t1 - t0) * m.length
                    bins = max(1, min(12, math.ceil(length / 1.0)))  # about a metre each: the load's shape
                    local = (tt[sel] - t0) / (t1 - t0)
                    which = np.minimum((local * bins).astype(int), bins - 1)
                    area = np.bincount(which, weights=cell_share[sel], minlength=bins)
                    up = np.bincount(which, weights=(cell_share * lift[mask])[sel], minlength=bins) if lift is not None else None
                    for bi in range(bins):
                        if area[bi] <= 0:
                            continue
                        per_m = area[bi] / (length / bins)
                        for c, v in (("G", g), ("Q", q), ("S", sn)):
                            if v:
                                an.cases[c]["member"].append({"member": idx, "w": (0.0, 0.0, -v * per_m),
                                                              "a": bi / bins, "b": (bi + 1) / bins})
                        if up is not None:
                            an.cases["U"]["member"].append({"member": idx, "w": (0.0, 0.0, up[bi] / (length / bins)),
                                                            "a": bi / bins, "b": (bi + 1) / bins})
            else:
                _kind, node, _xy = points[si - len(lines)]
                for c, v in (("G", g), ("Q", q), ("S", sn)):
                    if v:
                        load = an.cases[c]["node"].setdefault(node, np.zeros(6))
                        load[2] -= v * share
                if lift is not None:
                    an.cases["U"]["node"].setdefault(node, np.zeros(6))[2] += float((cell_share * lift[mask]).sum())
                an.slab_columns.setdefault(slab.GlobalId, []).append((node, share))


def _seg_dist_poly(p: np.ndarray, poly: np.ndarray) -> float:
    best = float("inf")
    for i in range(len(poly)):
        d, _t = _seg_distance(p[None, :], poly[i], poly[(i + 1) % len(poly)])
        best = min(best, float(d[0]))
    return best


def _loaded_length(an: Analysis, load: dict) -> float:
    """The loaded length (m) of a member load: its element's length times the loaded fraction."""
    fm = an.frame_members[load["member"]]
    L = float(np.linalg.norm(np.asarray(an.nodes[fm["j"]]) - np.asarray(an.nodes[fm["i"]])))
    return L * (float(load.get("b", 1.0)) - float(load.get("a", 0.0)))


def _nearest_node(an: Analysis, p: np.ndarray) -> int:
    return int(np.argmin(np.linalg.norm(np.asarray(an.nodes) - p, axis=1)))


def _components(an: Analysis):
    parent = list(range(len(an.nodes)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for fm in an.frame_members:
        parent[find(fm["i"])] = find(fm["j"])
    return find


def _exclude(an: Analysis, roots: set, why: str) -> None:
    find = _components(an)
    gone = {fm["phys"] for fm in an.frame_members if find(fm["i"]) in roots}
    names = ", ".join(sorted({an.members[k].element.Name or an.members[k].kind for k in gone}))[:300]
    an.warnings.append(f"{len(gone)} member(s) left out: the part {why}: {names}")
    _keep(an, lambda fm: find(fm["i"]) not in roots, gone)
    an.supports = {n: v for n, v in an.supports.items() if find(n) not in roots}


def _keep(an: Analysis, keep_fm, gone: set) -> None:
    for k in sorted(gone):
        an.excluded.append(an.members[k].element.GlobalId)
    old_to_new = {}
    frame_members = []
    for old, fm in enumerate(an.frame_members):
        if keep_fm(fm):
            old_to_new[old] = len(frame_members)
            frame_members.append(fm)
    an.frame_members = frame_members
    for m in an.members:
        m.subs = [(old_to_new[i], t0, t1) for i, t0, t1 in m.subs if i in old_to_new]
    used = {fm["i"] for fm in frame_members} | {fm["j"] for fm in frame_members}
    for case in an.cases.values():
        case["member"] = [{**l, "member": old_to_new[l["member"]]} for l in case["member"] if l["member"] in old_to_new]
        case["node"] = {n: v for n, v in case["node"].items() if n in used}


def _drop_unsupported(an: Analysis) -> None:
    """Leave out connected parts with no support (they would be mechanisms), with a warning."""
    parent = list(range(len(an.nodes)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for fm in an.frame_members:
        parent[find(fm["i"])] = find(fm["j"])
    supported = {find(n) for n in an.supports}
    keep = [fm for fm in an.frame_members if find(fm["i"]) in supported]
    if len(keep) == len(an.frame_members):
        return
    gone = {fm["phys"] for fm in an.frame_members if find(fm["i"]) not in supported}
    for k in sorted(gone):
        e = an.members[k].element
        an.excluded.append(e.GlobalId)
    names = ", ".join(sorted({an.members[k].element.Name or an.members[k].kind for k in gone}))[:300]
    an.warnings.append(f"{len(gone)} member(s) are not connected to any support and are left out: {names}")
    old_to_new = {}
    frame_members = []
    for old, fm in enumerate(an.frame_members):
        if find(fm["i"]) in supported:
            old_to_new[old] = len(frame_members)
            frame_members.append(fm)
    an.frame_members = frame_members
    for k, m in enumerate(an.members):
        m.subs = [(old_to_new[i], t0, t1) for i, t0, t1 in m.subs if i in old_to_new]
    for case in an.cases.values():
        case["member"] = [{**l, "member": old_to_new[l["member"]]} for l in case["member"] if l["member"] in old_to_new]
        used = {fm["i"] for fm in frame_members} | {fm["j"] for fm in frame_members}
        case["node"] = {n: v for n, v in case["node"].items() if n in used}


# ---------------------------------------------------------------- solving and checking

def combinations(settings: dict) -> dict:
    """The gravity combinations and the project's own."""
    out = {"ULS": dict(settings["uls"]), "SLS": dict(settings["sls"])}
    for name, key in (("ULS dead", "uls_dead"), ("ULS snow", "uls_snow")):
        if any(settings[key].values()):
            out[name] = dict(settings[key])
    if not float(settings["snow"]):
        out.pop("ULS snow", None)
    for name, factors in settings["combinations"].items():
        clean = {k: float(v) for k, v in factors.items() if isinstance(v, (int, float))}
        if any(clean.values()):
            out[name if name.startswith(("ULS", "SLS")) else f"ULS {name}"] = clean
    return out


def _spin_axes(an: Analysis) -> dict:
    """Pinned supports hold their members against turning about their own axes."""
    out = {}
    for node, restraint in an.supports.items():
        if all(r is True for r in restraint):
            continue
        axes = []
        for fm in an.frame_members:
            if node in (fm["i"], fm["j"]):
                d = np.asarray(an.nodes[fm["j"]]) - np.asarray(an.nodes[fm["i"]])
                axes.append(d / np.linalg.norm(d))
        out[node] = axes
    return out


def _drop_mechanisms(an: Analysis) -> None:
    """Solve each connected part on its own; leave out the parts that are mechanisms, with a warning."""
    spin = _spin_axes(an)
    try:
        frame.check_stable(an.nodes, an.frame_members, an.supports, spin)
        return
    except frame.Unstable:
        pass
    find = _components(an)
    roots = {find(fm["i"]) for fm in an.frame_members}
    unstable = {}
    for root in roots:
        members = [fm for fm in an.frame_members if find(fm["i"]) == root]
        supports = {n: v for n, v in an.supports.items() if find(n) == root}
        try:
            frame.check_stable(an.nodes, members, supports, {n: spin[n] for n in supports if n in spin})
        except frame.Unstable as ex:
            unstable[root] = str(ex)
    if unstable:
        _exclude(an, set(unstable), "is a mechanism (a beam on one pinned support, or free to swing): it needs "
                                    "another support or a fixed connection")


def _solve_cases(an: Analysis, stations: int) -> dict:
    """Every load case in one factorisation."""
    loaded = [c for c in an.cases if an.cases[c]["member"] or an.cases[c]["node"]]
    out = {c: None for c in an.cases}
    if not loaded:
        return out
    results = frame.solve_many(an.nodes, an.frame_members, an.supports,
                               [(an.cases[c]["node"], an.cases[c]["member"]) for c in loaded], stations,
                               _spin_axes(an))
    out.update(zip(loaded, results))
    return out


FORCES = ("N", "Vy", "Vz", "T", "My", "Mz")


def _stack(results: dict, n_members: int, stations: int) -> dict:
    """{case: {force: (members, stations + 1)}} of the gravity solves, as arrays."""
    return {case: {k: np.array([m[k] for m in r["members"]]).reshape(n_members, stations + 1) for k in FORCES}
            for case, r in results.items() if r is not None}


def _buckling_chi(lam_bar: float) -> float:
    alpha = 0.34  # curve b
    phi = 0.5 * (1 + alpha * (lam_bar - 0.2) + lam_bar ** 2)
    return min(1.0, 1.0 / (phi + math.sqrt(max(phi * phi - lam_bar * lam_bar, 0.0))))


def _check_member(m: Member, F: dict, names: list[str], sls_disp: np.ndarray, settings: dict, cantilever: bool, up: bool) -> dict:
    """F: N, Vy, Vz, My, Mz of the ultimate combinations `names`, as (combinations, stations) arrays."""
    sec, mat = m.section, m.material
    f = float(mat["f"]) / float(mat.get("gamma", 1.0) or 1.0)
    N, My, Mz = F["N"], np.abs(F["My"]), np.abs(F["Mz"])
    V = np.hypot(F["Vy"], F["Vz"])
    compression = float(max(0.0, -N.min()))
    tension = float(max(0.0, N.max()))
    i_min = math.sqrt(min(sec["Iy"], sec["Iz"]) / sec["A"])
    lam = m.length / i_min if i_min > 0 else 0.0
    chi = 1.0
    notes = []
    extra = {}
    if m.category == "steel":
        eps_lam = 93.9 * math.sqrt(235e3 / float(mat["f"]))
        chi = _buckling_chi(lam / eps_lam) if compression > 0 else 1.0
        if lam > 200 and compression > 0:
            notes.append(f"slenderness {lam:.0f} > 200")
    elif m.category == "timber":
        chi = _buckling_chi(lam / (math.pi * math.sqrt(mat["E"] / mat["f"]))) if compression > 0 else 1.0
    combination = names[0]
    designed = concrete.member(m, F, up, settings) if m.category == "concrete" else None
    if designed is not None:
        util, governing, shear = designed["utilisation"], designed["governing"], designed["shear_utilisation"]
        combination = "ULS" if len(names) == 1 else "all ULS"  # its bars are for all of them together
        extra = {"reinforcement": designed["reinforcement"], "steel_cm2": round(designed["steel"] * 1e4, 2), "fc": designed["fc"]}
    elif m.category in ("concrete", "masonry"):
        sigma = (np.abs(N) / sec["A"] + My / sec["Wy"] + Mz / sec["Wz"]) / f
        util, governing, shear = float(sigma.max()), "stress (concrete, indicative)", 0.0
        combination = names[int(sigma.max(axis=1).argmax())]
        notes.append("indicative stress only: bars are designed for rectangles and circles")
    else:
        axial = np.where(N < 0, -N / (chi * sec["A"] * f), N / (sec["A"] * f))
        combined = axial + My / (sec["Wy"] * f) + Mz / (sec["Wz"] * f)
        shears = V / (0.5 * sec["A"] * f / math.sqrt(3))
        shear = float(shears.max())
        util = float(max(combined.max(), shear))
        governing = "shear" if shear >= combined.max() else ("N + M with buckling" if chi < 1 and compression > 0 else "N + M")
        combination = names[int(np.maximum(combined, shears).max(axis=1).argmax())]
    # deflection: the largest displacement across the member relative to its chord (SLS)
    d = m.b - m.a
    axis = d / np.linalg.norm(d)
    rel = sls_disp - (sls_disp[0] + np.outer(np.linspace(0, 1, len(sls_disp)), sls_disp[-1] - sls_disp[0]))
    if cantilever:
        rel = sls_disp - sls_disp[0]
    perp = rel - np.outer(rel @ axis, axis)
    deflection = float(np.linalg.norm(perp, axis=1).max())
    limit_ratio = float(settings["deflection_cantilever"] if cantilever else settings["deflection_span"])
    limit = m.length / limit_ratio
    if m.kind == "column":
        deflection_util = 0.0
    else:
        deflection_util = deflection / limit if limit > 0 else 0.0
    if deflection_util > util:
        governing = f"deflection (L/{limit_ratio:.0f})"
        combination = "SLS"
    worst = max(util, deflection_util)
    warn = float(settings["warn_utilisation"])
    status = "fail" if worst > 1.0 else ("warn" if worst > warn else "pass")
    return {"guid": m.element.GlobalId, "name": m.element.Name or m.kind, "kind": m.kind,
            "material": m.material_name, "category": m.category, "length": round(m.length, 3),
            "utilisation": round(worst, 3), "strength_utilisation": round(util, 3),
            "deflection_utilisation": round(deflection_util, 3), "governing": governing, "combination": combination,
            "N_compression": round(compression, 2), "N_tension": round(tension, 2),
            "My": round(float(My.max()), 2), "Mz": round(float(Mz.max()), 2), "V": round(float(V.max()), 2),
            "shear_utilisation": round(shear, 3), "chi": round(chi, 3), "slenderness": round(lam, 1),
            "deflection": round(deflection, 5), "deflection_limit": round(limit, 5), "cantilever": cantilever,
            "status": status, "notes": notes, **extra}


def _report_walls_and_slabs(an: Analysis, report: dict, f_uls: dict, settings: dict, model, totals: dict, walls: list, combos: dict,
                            names: list[str], F: dict) -> None:
    warn = float(settings["warn_utilisation"])

    def status(u):
        return "fail" if u > 1.0 else "warn" if u > warn else "pass"

    by_guid = {w.element.GlobalId: w for w in walls}
    piers: dict[str, list] = {}
    for p in model.piers if model is not None else ():
        piers.setdefault(p.wall.element.GlobalId, []).append(p)
    for guid in [*an.wall_loads, *(g for g in piers if g not in an.wall_loads)]:
        loads = an.wall_loads.get(guid, {})
        wall = by_guid.get(guid)
        length = wall.length if wall else 1.0
        total = sum(float(f_uls.get(c, 0.0)) * v for c, v in loads.items())
        row = {"guid": guid, "name": B._model.by_guid(guid).Name or "Wall", "uls_kN": round(total, 2),
               "uls_kN_per_m": round(total / max(length, 0.01), 2)}
        if guid in totals:
            row["base_kN"] = round(sum(float(f_uls.get(c, 0.0)) * v for c, v in totals[guid].items()), 2)
        if guid not in piers:
            report["walls"].append(row)
            continue
        weight = np.array([sum(float(combos[n].get(c, 0.0)) * v for c, v in totals[guid].items()) for n in names])
        for i, p in enumerate(piers[guid]):
            N = weight * p.share - F["N"][:, p.member, 0]
            M, V = np.abs(F["My"][:, p.member, :]).max(axis=1), np.abs(F["Vz"][:, p.member, 0])
            r = concrete.wall(p.length, p.wall.thickness, p.top - p.bottom, N, M, V, p.wall.material, p.wall.category,
                              " ".join(n for n, _c in _material_names(p.wall.element)), settings)
            report["walls"].append({**(row if i == 0 else {**row, "uls_kN": 0.0}), "pier": i + 1, "length": round(p.length, 2),
                                    "bottom": round(p.bottom, 2), "category": p.wall.category, "N": round(float(N.max()), 1),
                                    "N_min": round(float(N.min()), 1), "M": round(float(M.max()), 1), "V": round(float(V.max()), 1),
                                    "utilisation": round(min(r["utilisation"], 99.0), 3), "governing": r["governing"],
                                    "reinforcement": r["reinforcement"], "status": status(r["utilisation"])})
    for guid, rec in an.slab_loads.items():
        slab = B._model.by_guid(guid)
        row = {"guid": guid, "name": slab.Name or "Slab", "area": rec["area"], "use": rec["use"], "G": round(rec["G"], 2),
               "Q": round(rec["Q"], 2), "S": round(rec["S"], 2), "dropped": rec["dropped"]}
        if rec.get("category") == "concrete" and not rec["dropped"] and rec["reach"] > 0.05:
            w = max(sum(float(combos[n].get(c, 0.0)) * rec[c] for c in CASES) for n in names) / max(rec["area"], 0.01)
            sides = {}
            for m in an.members:
                if m.kind == "column" and m.subs:
                    for i, _a, _b in m.subs:
                        for n in (an.frame_members[i]["i"], an.frame_members[i]["j"]):
                            sides[n] = (m.section["b"], m.section["h"])
            on = [(w * share, *sides[n]) for n, share in an.slab_columns.get(guid, ()) if n in sides]
            r = concrete.slab(w, rec["reach"], rec["thickness"], rec["material"], settings, on)
            row.update(r, status=status(r["utilisation"]))
        report["slabs"].append(row)


def _assumptions(settings: dict, combos: dict, an: Analysis) -> list[str]:
    code = designcodes.NAMES[settings["design_code"]]
    return [
        f"Design code: {code}. Its values can be changed in the engineering settings",
        f"Supports: column bases {settings['base_support']}; beam ends on bearing walls pinned "
        f"(walls: {settings['bearing_walls'].replace('_', ' ')})",
        f"G: member and slab self-weight + {settings['superimposed_dead']:g} kN/m² superimposed",
        "Q: imposed loads by use " + ", ".join(f"{k} {v:g}" for k, v in settings["use_loads"].items()) + " kN/m²",
        f"S: snow {settings['snow']:g} kN/m² on roofs",
        "ULS " + " + ".join(f"{v:g} {k}" for k, v in combos["ULS"].items()) + "; SLS "
        + " + ".join(f"{v:g} {k}" for k, v in combos["SLS"].items()),
        f"Deflection limits L/{settings['deflection_span']:g} (cantilevers L/{settings['deflection_cantilever']:g})",
        "Slab load to the nearest support (45° envelope); members rigidly connected",
    ]


def _lateral_assumptions(settings: dict, report: dict) -> list[str]:
    out = []
    wind, quake = report["wind"], report["seismic"]
    if wind:
        gust = max(wind["gust"].values())
        out.append(f"W: wind {wind['speed']:g} m/s, terrain {wind['terrain']}: up to {wind['pressure']:.2f} kN/m² on the facades, along X and "
                   f"Y, at an angle and off centre; suction on the roofs; gust factor {gust:.2f}, hill factor {wind['hill']:.2f}")
    else:
        out.append("No wind: set the basic wind speed in the engineering settings")
    if quake:
        out.append("E: static earthquake forces, " + ", ".join(
            f"{d['direction']} {d['coefficient'] * 100:.1f} % of {quake['weight']:g} kN (T {d['period']:.2f} s)" for d in quake["directions"])
            + "; for regular buildings, no modal analysis")
    else:
        out.append("No earthquake: set the site's acceleration in the engineering settings")
    if wind or quake:
        n = sum(1 for w in report["walls"] if "pier" in w)
        out.append(("The frame and " + (f"{n} wall piers" if n else "no walls") + " take the horizontal forces")
                   + ": only walls marked as load-bearing (LoadBearing) brace the building")
    return out


def _gravity(an: Analysis, stations: int) -> dict:
    results = _solve_cases(an, stations) if an.frame_members else {}
    return {c: r for c, r in results.items() if r is not None}


def _wall_totals(an: Analysis, model_walls: list, gravity: dict) -> dict:
    """{wall guid: {case: kN at its foot}}: slabs and beams on it, its own weight, and the walls that stand on it."""
    out = {w.element.GlobalId: {"G": w.weight, **{}} for w in model_walls}
    for guid, loads in an.wall_loads.items():
        for c, v in loads.items():
            if guid in out:
                out[guid][c] = out[guid].get(c, 0.0) + v
    for node, guid in an.wall_nodes.items():
        for c, r in gravity.items():
            if guid in out and node in r["reactions"]:
                out[guid][c] = out[guid].get(c, 0.0) + float(r["reactions"][node][2])
    order = sorted(model_walls, key=lambda w: -w.bottom)
    for w in order:
        middle = (w.a + w.b) / 2
        for o in order:
            if o is w or abs(o.top - w.bottom) > 0.6:
                continue
            d, _t = _seg_distance(middle[None, :], o.a, o.b)
            if d[0] <= 0.35:
                for c, v in out[w.element.GlobalId].items():
                    out[o.element.GlobalId][c] = out[o.element.GlobalId].get(c, 0.0) + v
                break
    return out


def run_analysis(settings: dict | None = None) -> dict:
    """Build, solve and check. Returns the report (no model change)."""
    settings = settings or engsettings.get("structure_settings")
    an = build(settings)
    stations = int(settings["stations"])
    combos = combinations(settings)
    report = {"ok": True, "method": METHOD, "assumptions": [], "warnings": [], "members": [], "reactions": [], "walls": [], "slabs": [],
              "footings": [], "excluded": an.excluded, "combinations": combos, "counts": {}, "wind": None, "seismic": None,
              "design_code": settings["design_code"]}
    report["_analysis"] = an
    try:
        _drop_mechanisms(an) if an.frame_members else None
        gravity = _gravity(an, stations)
        model = an.lateral = lateral.build(an, settings)
        walls = lateral.walls(settings)
        totals = _wall_totals(an, walls, gravity)
        cases: dict = {}
        if model is not None and (windy := float(settings["wind_speed"]) > 0) | (shaky := designcodes.seismic_active(settings)):
            periods = lateral.periods(model, seismic.level_weights(model, settings))
            if windy:
                loads, an.wind = windload.cases(model, settings, periods)
                cases.update(loads)
                combos.update(windload.combinations(settings))
            if shaky and (made := seismic.cases(model, settings, periods)) is not None:
                loads, an.quake = made
                cases.update(loads)
                combos.update(seismic.combinations(settings, an.quake["vertical"]))
        elif float(settings["wind_speed"]) > 0 or designcodes.seismic_active(settings):
            an.warnings.append("wind and earthquake: there are no columns or load-bearing walls to take them")
        report["wind"], report["seismic"] = an.wind, an.quake
        lean = lateral.lean_cases(model, settings) if model is not None and model.levels else {}
        cases.update(lean)
        second = False
        if lean:
            report["stability"] = lateral.stability(model, settings, lateral.solve(model, list(lean.values())), list(lean))
            alphas = [row["alpha"] for row in report["stability"] if row["alpha"]]
            second = bool(settings["second_order"] == "always" or settings["second_order"] == "auto" and min(alphas, default=99) < 10)
            if second:
                f = combos["ULS"]
                for axis in "xy":
                    for sign, sense in ((1, "+"), (-1, "-")):
                        combos[f"ULS lean {sense}{axis.upper()}"] = {**f, f"L{axis}": sign}
        report["second_order"] = second
        if model is not None:
            an.warnings += model.warnings
        moved = _lateral_results(an, model, cases, combos, gravity, totals, second, stations, settings)
    except frame.Unstable as ex:
        report.update(ok=False, error=f"the structure is unstable: {ex}", warnings=list(an.warnings))
        return report
    report["warnings"], report["excluded"] = list(an.warnings), an.excluded
    names = [n for n in combos if n.startswith("ULS")]
    report["_names"] = names
    n_frame = len(an.frame_members)
    stacked = _stack(gravity, n_frame, stations)
    n_lateral = len(model.members) if model is not None else n_frame

    def forces(name):
        """The member forces of a combination: gravity, plus what the lateral model gives."""
        out = {k: np.zeros((n_lateral, stations + 1)) for k in FORCES}
        for case, factor in combos[name].items():
            if factor and case in stacked:
                for k in FORCES:
                    out[k][:n_frame] += factor * stacked[case][k]
        if name in moved:
            for k in FORCES:
                out[k] += moved[name][k]
        return out

    per = [forces(n) for n in names]
    F = {k: np.array([f[k] for f in per]) for k in FORCES}  # (combinations, members, stations + 1)
    del per
    report["_forces"] = F
    _report_walls_and_slabs(an, report, combos["ULS"], settings, model, totals, walls, combos, names, F)
    report["assumptions"] = _assumptions(settings, combos, an) + _lateral_assumptions(settings, report) + [
        "Second-order effects included: the building is flexible" if second else "First order: the building is stiff enough "
        "(alpha cr over 10)" if report.get("stability") and settings["second_order"] != "never" else "First order",
        "Design aid for early checks, not a certified calculation: check with the engineer of record"]

    if not n_frame and not report["walls"]:
        report["ok"] = False
        report["error"] = ("there is nothing to analyse: no supported columns or beams"
                           if an.members else "there are no columns or beams to analyse")
        return report
    if not n_frame:  # a masonry building: the slabs bear on walls
        report["warnings"].append("no supported columns or beams to check: the slab loads go to the bearing walls")
        report["total_uls_kN"] = report["total_reaction_kN"] = round(sum(w["uls_kN"] for w in report["walls"]), 2)
    if an.wind:
        disp = {n: moved[n]["disp"] for n in combos if n.startswith("SLS wind")}
        report["sway"] = windload.sway(model, an.wind, disp, settings)
        if report["sway"] and report["sway"]["status"] == "fail":
            report["warnings"].append(f"the building sways {report['sway']['displacement'] * 1000:.0f} mm in the wind, over "
                                      f"the limit of {report['sway']['limit'] * 1000:.0f} mm: brace it or stiffen the frame")
    if an.quake:
        report["drift"] = seismic.drift(model, settings, {n: moved[n]["disp"] for n in names if "quake" in n})
        if report["drift"]["status"] == "fail":
            report["warnings"].append(f"the storey drift in the earthquake is {report['drift']['drift'] * 100:.2f} % of the height, over the "
                                      f"limit of {report['drift']['limit'] * 100:.2f} %: brace the building or stiffen the frame")
    if model is not None and (an.wind or an.quake) and model.soft:
        shear = max((float(np.abs(moved[n]["reactions"][k][:2]).sum()) for n in names if n in moved for k in model.soft), default=0.0)
        total = max((abs(row["force_kN"]) for row in [*(an.wind or {}).get("levels", []), *(an.quake or {}).get("levels", [])]), default=0.0)
        if shear > 0.05 * total > 0:
            report["warnings"].append("part of the building has no frame and no load-bearing wall to take the horizontal forces: mark the "
                                      "walls that brace it as load-bearing")

    sls = np.zeros((n_frame, stations + 1, 3))
    for case, factor in combos["SLS"].items():
        if factor and case in gravity:
            sls += factor * np.array([m["disp"] for m in gravity[case]["members"]])
    report["_sls"] = sls
    degree: dict = {}
    for fm in an.frame_members:
        for n_ in (fm["i"], fm["j"]):
            degree[n_] = degree.get(n_, 0) + 1
    for m in an.members:
        if not m.subs:
            continue
        subs = [s[0] for s in m.subs]
        first = an.frame_members[subs[0]]
        ends = (first["i"], an.frame_members[subs[-1]]["j"])
        cantilever = any(degree.get(n_, 0) == 1 and n_ not in an.supports for n_ in ends)
        disp = np.vstack([sls[i] if j == 0 else sls[i][1:] for j, i in enumerate(subs)])
        axes, _L = frame.local_axes(np.asarray(an.nodes[first["i"]]), np.asarray(an.nodes[first["j"]]), first["zref"])
        report["members"].append(_check_member(m, {k: F[k][:, subs, :].reshape(len(names), -1) for k in FORCES}, names, disp, settings,
                                               cantilever, axes[2][2] >= 0))
    _reactions(an, model, report, combos, gravity, moved, totals, settings)
    if n_frame:
        report["total_uls_kN"] = round(_applied(an, combos["ULS"]), 2)
        report["total_reaction_kN"] = round(sum(r["force"][2] for r in report["reactions"]), 2)
    checked = report["members"] + [w for w in report["walls"] if "status" in w] + [s for s in report["slabs"] if "status" in s] \
        + [f for f in report["footings"] if not f["proposed"]]
    statuses = [m["status"] for m in checked]
    report["counts"] = {s: statuses.count(s) for s in ("pass", "warn", "fail")}
    report["max_utilisation"] = max((m["utilisation"] for m in checked), default=0.0)
    return report


def _applied(an: Analysis, factors: dict) -> float:
    total = 0.0
    for case, factor in factors.items():
        loads = an.cases.get(case) or {"member": [], "node": {}}
        for l in loads["member"]:
            total += factor * -l["w"][2] * _loaded_length(an, l)
        for v in loads["node"].values():
            total += factor * -v[2]
    return total


def _lateral_results(an: Analysis, model, cases: dict, combos: dict, gravity: dict, totals: dict, second: bool, stations: int,
                     settings: dict) -> dict:
    """{combination: {forces, disp, reactions}} of the horizontal part of each combination that has one. With second-order
    effects, each set of gravity factors has its own stiffness."""
    if model is None or not cases:
        return {}
    order = list(cases)
    for case in order:
        an.cases[case] = {"node": cases[case], "member": []}
    N = {c: np.array([m["N"] for m in r["members"]]) for c, r in gravity.items()}
    solved: dict = {}
    out = {}
    for name, factors in combos.items():
        if not any(factors.get(c) for c in order):
            continue
        axial, key = None, ()
        if second and name.startswith("ULS"):
            key = tuple(sorted((c, round(v, 4)) for c, v in factors.items() if c not in cases and v))
            axial = key and lateral.axial_forces(model, an, N, dict(key), totals)
        if key not in solved:
            try:
                solved[key] = lateral.solve(model, list(cases.values()), stations, axial if key else None)
            except frame.Unstable:
                if not key:
                    raise
                raise frame.Unstable("it falls sideways under its own load (second-order effects): brace the building "
                                     "or make its columns stiffer") from None
        r = solved[key]
        f = np.array([float(factors.get(c, 0.0)) for c in order])
        out[name] = {**{k: np.tensordot(f, r[k], 1) for k in FORCES}, "disp": np.tensordot(f, r["displacements"], 1),
                     "reactions": {n: f @ v for n, v in r["reactions"].items()}}
    return out


def _reactions(an: Analysis, model, report: dict, combos: dict, gravity: dict, moved: dict, totals: dict, settings: dict) -> None:
    """The supports' reactions, those that lift, and the footings under them."""
    names = list(combos)
    supports = [n for n in an.supports if gravity]
    all_of = {n: np.zeros((len(names), 6)) for n in supports}
    for i, name in enumerate(names):
        for n in supports:
            for case, factor in combos[name].items():
                if factor and case in gravity:
                    all_of[n][i] += factor * gravity[case]["reactions"][n]
            if name in moved and n in moved[name]["reactions"]:
                all_of[n][i] += moved[name]["reactions"][n]
    uls = names.index("ULS")
    lifted = []
    for n in supports:
        r = all_of[n]
        low = float(r[:, 2].min())
        report["reactions"].append({"node": n, "point": [round(float(v), 3) for v in an.nodes[n]], "kind": an.support_kind.get(n, ""),
                                    "force": [round(float(v), 3) for v in r[uls][:3]], "moment": [round(float(v), 3) for v in r[uls][3:]],
                                    "min": round(low, 2), "max": round(float(r[:, 2].max()), 2)})
        if low < -0.5:
            lifted.append((low, n))
    if lifted:
        low, n = min(lifted)
        p = an.nodes[n]
        report["warnings"].append(f"{len(lifted)} support(s) are pulled up, at most {-low:.0f} kN at {p[0]:.1f}, {p[1]:.1f}: anchor them")
    report["_uls"] = {n: all_of[n][uls] for n in supports}
    bases = []
    for k, m in enumerate(an.members):
        for n in {an.frame_members[i][e] for i, _a, _b in m.subs for e in ("i", "j")} & set(all_of):
            if m.kind == "column" and an.support_kind.get(n) != "wall":
                bases.append({"point": an.nodes[n], "forces": all_of[n], "side": max(0.1, min(m.section["b"], m.section["h"])),
                              "name": m.element.Name or "Column", "guid": m.element.GlobalId})
    ground = min([float(b["point"][2]) for b in bases] + [w.bottom for w in lateral.walls(settings) if w.element.GlobalId in totals], default=0.0)
    lowest: dict = {}
    if model is not None:
        for p in model.piers:
            foot = model.members[p.member]["i"]
            if foot in model.supports:
                lowest.setdefault(p.wall.element.GlobalId, []).append((p, foot))
    bearing = {g for g in an.wall_loads} | set(an.wall_nodes.values()) | set(lowest)
    for w in lateral.walls(settings):
        guid = w.element.GlobalId
        if guid not in bearing or w.bottom > ground + 0.6:
            continue
        forces = np.zeros((len(names), 6))
        middle = np.array([*((w.a + w.b) / 2), w.bottom])
        for i, name in enumerate(names):
            forces[i][2] = sum(f * totals[guid].get(c, 0.0) for c, f in combos[name].items())
            for _p, foot in lowest.get(guid, ()) if name in moved else ():
                r = moved[name]["reactions"][foot]
                arm = np.asarray(model.nodes[foot]) - middle
                forces[i][:3] += r[:3]
                forces[i][3:] += r[3:] + np.cross(arm, r[:3])
        d = (w.b - w.a) / w.length
        bases.append({"point": middle, "forces": forces, "side": w.thickness, "name": w.element.Name or "Wall", "guid": guid,
                      "wall": (w.length, d)})
    report["footings"] = soil.report(an, bases, names, settings)


def _public(report: dict) -> dict:
    return {k: v for k, v in report.items() if not k.startswith("_")}


# ---------------------------------------------------------------- IFC output

def _remove_previous(f) -> None:
    import ifcopenshell.api.root

    for cls in ("IfcStructuralPointReaction", "IfcStructuralPointAction", "IfcStructuralCurveAction", "IfcStructuralPointConnection"):
        try:
            found = f.by_type(cls)
        except RuntimeError:
            continue
        for e in found:
            if (e.Description or "") == TAG:
                for rel in list(getattr(e, "AssignedToStructuralItem", ()) or ()) + \
                        list(getattr(e, "ConnectsStructuralMembers", ()) or ()) + \
                        list(getattr(e, "ConnectedBy", ()) or ()) + list(getattr(e, "AssignedStructuralActivity", ()) or ()):
                    f.remove(rel)
                ifcopenshell.api.root.remove_product(f, product=e)
    for cls in ("IfcStructuralResultGroup", "IfcStructuralLoadGroup"):
        for g in list(f.by_type(cls)):
            if (g.Description or "") == TAG:
                for rel in list(getattr(g, "IsGroupedBy", ()) or ()):
                    f.remove(rel)
                for rel in list(getattr(g, "HasAssignments", ()) or ()):
                    f.remove(rel)
                f.remove(g)


def _write_ifc(report: dict, model_guid: str) -> None:
    """Inside an action (IFC4/IFC4X3): supports, load groups, member line loads and reactions."""
    import ifcopenshell.api.group
    import ifcopenshell.api.root

    f = B._model
    _remove_previous(f)
    if f.schema == "IFC2X3":
        return
    an: Analysis = report["_analysis"]
    s = _scale()
    model = f.by_guid(model_guid)
    rel_model = []
    ctx = A._body_context()

    def vertex(p):
        return f.createIfcVertexPoint(f.createIfcCartesianPoint(tuple(float(v) / s for v in p)))

    connections = {}
    for node, restraint in an.supports.items():
        conn = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralPointConnection",
                                                   name=f"Support {node} ({an.support_kind.get(node, '')})")
        conn.Description = TAG
        rep = f.createIfcTopologyRepresentation(ctx, "Reference", "Vertex", [vertex(an.nodes[node])])
        conn.Representation = f.createIfcProductDefinitionShape(None, None, [rep])
        kinds = ("IfcLinearStiffnessMeasure",) * 3 + ("IfcRotationalStiffnessMeasure",) * 3
        flags = [f.create_entity("IfcBoolean", r is True) if r is True or not r else f.create_entity(k, float(r) * 1000.0)
                 for r, k in zip(restraint, kinds)]  # D405: springs in N/m and Nm/rad
        conn.AppliedCondition = f.createIfcBoundaryNodeCondition(
            f"{an.support_kind.get(node, 'support')}", *flags)
        connections[node] = conn
        rel_model.append(conn)
    case_groups = {}
    used = {c for factors in report["combinations"].values() for c, v in factors.items() if v}
    for case in [c for c in an.cases if c in CASES or c in used]:
        g = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralLoadCase",
                                                name={"G": "G dead", "Q": "Q imposed", "S": "S snow",
                                                      **lateral.CASE_NAMES}[case])
        g.Description = TAG
        g.PredefinedType = "LOAD_CASE"
        g.ActionType = "PERMANENT_G" if case == "G" else "EXTRAORDINARY_A" if case[0] in "ER" else "VARIABLE_Q"
        g.ActionSource = {"G": "DEAD_LOAD_G", "Q": "LIVE_LOAD_Q", "S": "SNOW_S", "E": "EARTHQUAKE_E", "R": "EARTHQUAKE_E",
                          "L": "SYSTEM_IMPERFECTION"}.get(case[0], "WIND_W")
        case_groups[case] = g
        rel_model.append(g)
    lateral_nodes = an.lateral.nodes if an.lateral is not None else an.nodes
    for case in [c for c in case_groups if c not in (*CASES, "U")]:  # D396: the horizontal force on each node
        for node, load in an.cases[case]["node"].items():
            if node not in connections:
                conn = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralPointConnection", name=f"Node {node}")
                conn.Description = TAG
                rep = f.createIfcTopologyRepresentation(ctx, "Reference", "Vertex", [vertex(lateral_nodes[node])])
                conn.Representation = f.createIfcProductDefinitionShape(None, None, [rep])
                connections[node] = conn
                rel_model.append(conn)
            action = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralPointAction", name=f"{case} on node {node}")
            action.Description = TAG
            action.GlobalOrLocal = "GLOBAL_COORDS"
            action.AppliedLoad = f.createIfcStructuralLoadSingleForce(
                f"{case} {float(np.abs(load[:2]).max()):.2f} kN", *(float(v) * 1000.0 for v in load[:3]), 0.0, 0.0, 0.0)
            f.createIfcRelConnectsStructuralActivity(ifcopenshell.guid.new(), None, None, None, connections[node], action)
            ifcopenshell.api.group.assign_group(f, products=[action], group=case_groups[case])
    # one line action per physical member and case: the average of its sub-member loads
    curves = {}
    for rel in getattr(model, "IsGroupedBy", ()) or ():
        for item in rel.RelatedObjects:
            if item.is_a("IfcStructuralCurveMember"):
                data = ifcopenshell.util.element.get_pset(item, "KIMBIM_Analytical") or {}
                curves[data.get("SourceGuid")] = item
    joined = {(fm["phys"], n) for fm in an.frame_members for n in (fm["i"], fm["j"]) if n in connections}
    for k, node in sorted(joined):
        curve = curves.get(an.members[k].element.GlobalId)
        if curve is not None:
            f.createIfcRelConnectsStructuralMember(ifcopenshell.guid.new(), None, None, None, curve, connections[node])
    for case in [c for c in (*CASES, "U") if c in case_groups]:
        per_member: dict[int, float] = {}
        for l in an.cases[case]["member"]:
            fm = an.frame_members[l["member"]]
            L = float(np.linalg.norm(np.asarray(an.nodes[fm["j"]]) - an.nodes[fm["i"]]))
            per_member[fm["phys"]] = per_member.get(fm["phys"], 0.0) + -l["w"][2] * _loaded_length(an, l)
        for k, total in per_member.items():
            m = an.members[k]
            curve = curves.get(m.element.GlobalId)
            if curve is None or abs(total) <= 1e-9:
                continue
            action = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralCurveAction",
                                                         name=f"{case} on {m.element.Name or m.kind}")
            action.Description = TAG
            action.GlobalOrLocal = "GLOBAL_COORDS"
            action.ProjectedOrTrue = "TRUE_LENGTH"
            action.PredefinedType = "CONST"
            action.AppliedLoad = f.createIfcStructuralLoadLinearForce(
                f"{case} {total / m.length:.2f} kN/m", 0.0, 0.0, -total / m.length * 1000.0, 0.0, 0.0, 0.0)
            f.createIfcRelConnectsStructuralActivity(ifcopenshell.guid.new(), None, None, None, curve, action)
            ifcopenshell.api.group.assign_group(f, products=[action], group=case_groups[case])
    combos = report["combinations"]
    uls_react = report["_uls"]
    for name, factors in combos.items():
        g = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralLoadGroup", name=name)
        g.Description = TAG
        g.PredefinedType = "LOAD_COMBINATION"
        g.ActionType = "NOTDEFINED"
        g.ActionSource = "NOTDEFINED"
        rel_model.append(g)
        for c, v in factors.items():
            if c in case_groups and v:
                f.createIfcRelAssignsToGroupByFactor(ifcopenshell.guid.new(), None, None, None, [case_groups[c]],
                                                     None, g, float(v))
        if name != "ULS":
            continue
        result = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralResultGroup", name=f"{name} results")
        result.Description = TAG
        result.TheoryType = "FIRST_ORDER_THEORY"
        result.ResultForLoadGroup = g
        result.IsLinear = True
        rel_model.append(result)
        for node, r in uls_react.items():
            reaction = ifcopenshell.api.root.create_entity(f, ifc_class="IfcStructuralPointReaction",
                                                           name=f"Reaction {node}")
            reaction.Description = TAG
            reaction.GlobalOrLocal = "GLOBAL_COORDS"
            reaction.AppliedLoad = f.createIfcStructuralLoadSingleForce(
                f"R{node}", *(float(v) * 1000.0 for v in r[:3]), *(float(v) * 1000.0 for v in r[3:]))
            f.createIfcRelConnectsStructuralActivity(ifcopenshell.guid.new(), None, None, None,
                                                     connections[node], reaction)
            ifcopenshell.api.group.assign_group(f, products=[reaction], group=result)
    supports = [e for e in rel_model if e.is_a("IfcStructuralItem")]
    if supports:
        ifcopenshell.api.group.assign_group(f, products=supports, group=model)
    model.LoadedBy = [e for e in rel_model if e.is_a("IfcStructuralLoadGroup")] or None
    model.HasResults = [e for e in rel_model if e.is_a("IfcStructuralResultGroup")] or None


def _write_psets(report: dict) -> list[str]:
    f = B._model
    changed = []
    others: dict = {}  # D404: walls (their worst pier), slabs and footings
    for row in [*report["walls"], *report["slabs"], *(x for x in report["footings"] if not x["proposed"])]:
        if "status" in row and row["utilisation"] >= others.get(row["guid"], {"utilisation": -1})["utilisation"]:
            others[row["guid"]] = row
    for row in others.values():
        e = f.by_guid(row["guid"])
        pset = ifcopenshell.util.element.get_pset(e, RESULT_PSET)
        pset = f.by_id(pset["id"]) if pset else ifcopenshell.api.pset.add_pset(f, product=e, name=RESULT_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "MaxUtilisation": float(row["utilisation"]), "Status": row["status"], "GoverningCheck": row["governing"],
            "Reinforcement": row.get("reinforcement") or None, "Updated": _now()})
        changed.append(row["guid"])
    for row in report["members"]:
        e = f.by_guid(row["guid"])
        pset = ifcopenshell.util.element.get_pset(e, RESULT_PSET)
        pset = f.by_id(pset["id"]) if pset else ifcopenshell.api.pset.add_pset(f, product=e, name=RESULT_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "MaxUtilisation": float(row["utilisation"]), "Status": row["status"], "GoverningCheck": row["governing"],
            "Combination": "ULS/SLS" if row["combination"] in ("ULS", "SLS", "all ULS") else row["combination"], "Deflection": float(row["deflection"]),
            "DeflectionLimit": float(row["deflection_limit"]), "Material": row["material"],
            "Category": row["category"], "Reinforcement": row.get("reinforcement") or None, "Updated": _now()})
        changed.append(row["guid"])
    analysed = set(changed)
    for cls in RESULT_CLASSES:  # members left out: their old results would mislead
        for e in f.by_type(cls):
            if e.GlobalId in analysed:
                continue
            pset = ifcopenshell.util.element.get_pset(e, RESULT_PSET)
            if pset:
                ifcopenshell.api.pset.remove_pset(f, product=e, pset=f.by_id(pset["id"]))
    return changed


def _now() -> str:
    import datetime

    return datetime.datetime.now().replace(microsecond=0).isoformat()


# ---------------------------------------------------------------- bridge

def analyse_structure(apply: bool | str = True) -> str:
    """Analyse the structure: loads from the model, a frame solve, member checks. With `apply` the
    results are written to the members (KIMBIM_StructuralResult) and, in IFC4, to the analytical
    model (supports, load cases and combinations, line loads, reactions), as one undo step."""
    if B._model is None:
        return A._fail("no model open")
    apply = apply if isinstance(apply, bool) else str(apply).lower() not in ("0", "false", "no", "")
    try:
        report = run_analysis()
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    if not report["ok"] or not apply:
        return B._dump(_public(report))
    from . import console, structural

    try:
        with console.edit():
            made = json.loads(structural.create_analysis_model())
            if not made.get("ok"):
                raise RuntimeError(made.get("error"))

            def action():
                _write_ifc(report, made["guid"])
                return len(_write_psets(report)), [], []

            B._run(action, affects_drawings=False)
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**_public(report), **B._flags(), "applied": True})


def structure_results() -> str:
    """The stored results on the members (from the last applied analysis)."""
    if B._model is None:
        return A._fail("no model open")
    rows = []
    for cls in RESULT_CLASSES:
        for e in B._model.by_type(cls):
            data = ifcopenshell.util.element.get_pset(e, RESULT_PSET)
            if data:
                rows.append({"guid": e.GlobalId, "name": e.Name or "", "utilisation": data.get("MaxUtilisation"),
                             "status": data.get("Status"), "governing": data.get("GoverningCheck"),
                             "reinforcement": data.get("Reinforcement") or "",
                             "updated": data.get("Updated")})
    return B._dump({"ok": True, "members": rows})


def toggle_load_bearing(guids_json: str) -> str:
    """Mark the walls among these elements as load-bearing, or as not when all of them are. {walls, marked}"""
    if B._model is None:
        return A._fail("no model open")
    walls = [e for g in json.loads(guids_json) if (e := A._by_guid(g)) is not None and e.is_a("IfcWall")]
    if not walls:
        return B._dump({"ok": True, "walls": 0, "marked": False})
    marked = not all((ifcopenshell.util.element.get_pset(w, "Pset_WallCommon") or {}).get("LoadBearing") is True for w in walls)
    r = json.loads(B.set_property(json.dumps([w.GlobalId for w in walls]), "Pset_WallCommon", "LoadBearing", json.dumps(marked)))
    return B._dump({**r, "walls": len(walls), "marked": marked})


def utilisation_colours() -> str:
    """{guid: colour} for the members with stored results: green pass, amber warn, red fail."""
    if B._model is None:
        return A._fail("no model open")
    out = {}
    for row in json.loads(structure_results())["members"]:
        out[row["guid"]] = COLOURS.get(row["status"] or "none", COLOURS["none"])
    return B._dump({"ok": True, "colours": out, "legend": COLOURS})
