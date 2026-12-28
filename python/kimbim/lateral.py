# SPDX-License-Identifier: GPL-3.0-or-later
"""The building against horizontal forces (D402, D403): the frame, the walls that brace it and the floors that tie them.

* Only walls marked as load-bearing (``Pset_WallCommon.LoadBearing`` true) resist. Each storey of a wall is one vertical
  member per pier (the wall between its openings), with shear deformation; stiff arms join its edges, and the wall over
  an opening couples two piers. Walls that meet share the corner, so they work as a core.
* A slab ties the columns and walls of its level in plan (setting ``floors``).
* Beams on walls that are not marked are held up, not sideways.
* Concrete and masonry have part of their stiffness (setting ``cracked``).
* Each level takes its forces at its own centre; a force off centre also turns the building.

Gravity stays on the model of structanalysis: these results are added to it.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import frame

SAME_LEVEL = 0.5  # m: nodes this close in height are one level
CORNER = 0.35  # m: walls whose ends are this close share the corner
SOFT = 10.0  # kN/m: how much a wall that does not brace holds the beam on it sideways
STIFF_E = 1e9
WORDS_LIGHT = ("insul", "aisl", "lana", "eps", "xps", "air", "cámara", "camara", "wool", "foam", "membran")
CASE_NAMES = {"U": "W roof suction", "Wx": "W wind X", "Wy": "W wind Y", "Tx": "W wind X off centre", "Ty": "W wind Y off centre",
              "Ex": "E earthquake X", "Ey": "E earthquake Y", "Rx": "E earthquake X off centre", "Ry": "E earthquake Y off centre",
              "Lx": "Out of plumb X", "Ly": "Out of plumb Y"}


@dataclass
class Wall:
    element: object
    a: np.ndarray
    b: np.ndarray
    bottom: float
    top: float
    thickness: float  # of the layer that carries
    material: dict
    category: str
    marked: bool
    known: bool  # the material is one of the structural table
    openings: list  # [(from, to, bottom, top)] along the wall
    weight: float  # kN

    @property
    def length(self) -> float:
        return float(np.linalg.norm(self.b - self.a))


@dataclass
class Pier:
    wall: Wall
    length: float
    share: float  # of the wall's vertical load
    bottom: float
    top: float
    centre: np.ndarray
    member: int = -1  # in Lateral.members


@dataclass
class Level:
    z: float
    nodes: list
    bottom: float = 0.0  # the height it takes the wind of
    top: float = 0.0
    centre: np.ndarray = field(default_factory=lambda: np.zeros(2))  # of its weight
    weight: dict = field(default_factory=lambda: {"G": 0.0, "Q": 0.0, "S": 0.0})


@dataclass
class Lateral:
    nodes: list
    members: list
    supports: dict
    spin: dict
    floors: list
    piers: list
    levels: list
    lo: np.ndarray
    hi: np.ndarray
    base: float
    soft: list  # nodes that only a wall that is not marked holds
    warnings: list

    @property
    def height(self) -> float:
        return float(self.hi[2] - self.base)


# ---------------------------------------------------------------- walls

def _layers(wall, line_thickness: float, settings: dict) -> tuple[float, dict, str, bool, float]:
    """(thickness that carries, material, category, known, kN per m2 of face)."""
    from . import structanalysis as SA

    table, s = settings["materials"], SA._scale()
    mat = ifcopenshell.util.element.get_material(wall, should_skip_usage=True)
    if mat is None and (t := ifcopenshell.util.element.get_type(wall)) is not None:
        mat = ifcopenshell.util.element.get_material(t, should_skip_usage=True)
    rows = []
    if mat is not None and mat.is_a("IfcMaterialLayerSet"):
        rows = [((l.Material.Name or "", getattr(l.Material, "Category", None) or "") if l.Material else ("", ""),
                 float(l.LayerThickness) * s) for l in mat.MaterialLayers or ()]
    if not rows:
        names = SA._material_names(wall)
        rows = [(names[0] if names else ("", ""), line_thickness)]
    face, by = 0.0, {}
    for (name, category), t in rows:
        props = table.get(name)
        cat = SA._category_of(name, category)
        props = props or table.get(cat)
        light = any(w in f"{name} {category}".lower() for w in WORDS_LIGHT)
        face += t * (0.3 if light else props["density"] if props else 12.0)
        if props and not light and cat != "steel":
            old = by.get(cat, (0.0, props))
            by[cat] = (old[0] + t, props)
    if not by:
        return line_thickness, table.get("masonry") or table["concrete"], "masonry", False, face
    cat = max(by, key=lambda c: by[c][0])
    return by[cat][0], by[cat][1], cat, True, face


def walls(settings: dict) -> list[Wall]:
    """Every straight wall, with its openings and its weight."""
    from . import structanalysis as SA

    out = []
    for w in B._model.by_type("IfcWall"):
        line = SA._wall_line(w)
        if line is None:
            continue
        a, b, thick, top, bottom = line
        length = float(np.linalg.norm(b - a))
        if length < 0.05 or top - bottom < 0.05:
            continue
        d = (b - a) / length
        openings = []
        for rel in getattr(w, "HasOpenings", None) or ():
            shape = SA._slab_outline(rel.RelatedOpeningElement)
            if shape is None:
                continue
            s = (shape[0] - a) @ d
            lo, hi = max(0.0, float(s.min())), min(length, float(s.max()))
            z0, z1 = max(bottom, shape[1]), min(top, shape[2])
            if hi - lo > 0.05 and z1 - z0 > 0.05:
                openings.append((lo, hi, z0, z1))
        t, props, cat, known, face = _layers(w, thick, settings)
        net = max(0.0, length * (top - bottom) - sum((o[1] - o[0]) * (o[3] - o[2]) for o in openings))
        common = ifcopenshell.util.element.get_pset(w, "Pset_WallCommon") or {}
        out.append(Wall(w, a, b, bottom, top, t, props, cat, common.get("LoadBearing") is True, known, openings, face * net))
    return out


def _storeys(wall: Wall, floors: list[float]) -> list[tuple[float, float]]:
    cuts = [wall.bottom, *(z for z in floors if wall.bottom + SAME_LEVEL < z < wall.top - SAME_LEVEL), wall.top]
    return list(zip(cuts, cuts[1:]))


def _piers(wall: Wall, z0: float, z1: float) -> tuple[list, list]:
    """([(from, to)] of the piers of one storey, [(from, to, wall left over the opening)])."""
    gaps = sorted((o[0], o[1], max(0.0, min(o[3], z1) - max(o[2], z0))) for o in wall.openings
                  if min(o[3], z1) - max(o[2], z0) > 0.1 * (z1 - z0))
    merged = []
    for lo, hi, h in gaps:
        if merged and lo - merged[-1][1] < 0.2:
            merged[-1] = (merged[-1][0], max(hi, merged[-1][1]), max(h, merged[-1][2]))
        else:
            merged.append((lo, hi, h))
    edges = [0.0, *(v for lo, hi, _h in merged for v in (lo, hi)), wall.length]
    piers = [(lo, hi) for lo, hi in zip(edges[0::2], edges[1::2]) if hi - lo >= 0.2]
    return piers, [(lo, hi, max(0.0, z1 - z0 - h)) for lo, hi, h in merged]


# ---------------------------------------------------------------- the model

def build(an, settings: dict) -> Lateral | None:
    """The model that takes the horizontal forces, or None when nothing can take them."""
    from . import structanalysis as SA

    warnings: list[str] = []
    every = walls(settings)
    marked = [w for w in every if w.marked]
    columns = sorted({n for fm in an.frame_members if an.members[fm["phys"]].kind == "column" for n in (fm["i"], fm["j"])})
    raised = [n for n in columns if n not in an.supports]
    if not marked and not raised:
        return None
    slabs = [(s, o) for s in SA._slabs() if (o := SA._slab_outline(s)) is not None]
    nodes = [np.asarray(p, float) for p in an.nodes]
    points = [nodes[n] for fm in an.frame_members for n in (fm["i"], fm["j"])]
    points += [np.array([x, y, o[2]]) for _s, o in slabs for x, y in o[0]]
    points += [np.array([*p, z]) for w in every for p in (w.a, w.b) for z in (w.top,)]
    P = np.array(points)
    held = [an.nodes[n][2] for n, kind in an.support_kind.items() if n in an.supports and kind != "wall"]
    base = min([*held, *(w.bottom for w in marked)] or [float(P[:, 2].min())])
    heights: list[float] = []  # of the floors
    for z in sorted([nodes[n][2] for n in raised] + [w.top for w in marked] + [o[1] for _s, o in slabs]):
        if z > base + SAME_LEVEL and (not heights or z - heights[-1] > SAME_LEVEL):
            heights.append(float(z))
    crack = settings["cracked"]
    members = []
    for fm in an.frame_members:
        m = an.members[fm["phys"]]
        k = float(crack["column" if m.kind == "column" else "beam"]) if m.category in ("concrete", "masonry") else 1.0
        members.append({**fm, "Iy": fm["Iy"] * k, "Iz": fm["Iz"] * k})
    supports = {n: v for n, v in an.supports.items() if an.support_kind.get(n) != "wall"}

    # the walls, from the bottom up
    storeys = []  # [wall, z0, z1, piers [(from, to, centre node)], lintels, chain [(s, node)]]
    for w in marked:
        for z0, z1 in _storeys(w, heights):
            piers, lintels = _piers(w, z0, z1)
            if piers:
                storeys.append([w, z0, z1, piers, lintels, []])
    storeys.sort(key=lambda st: st[1])
    for w in marked:
        if not w.known:
            warnings.append(f"{w.element.Name or 'Wall'}: its material is not in the structural materials table, analysed as masonry")

    def at(w, s, z):
        d = (w.b - w.a) / w.length
        return np.array([*(w.a + d * s), z])

    def node(p):
        nodes.append(np.asarray(p, float))
        return len(nodes) - 1

    def on_line(w, xy, reach):
        d = (w.b - w.a) / w.length
        s = float((xy - w.a) @ d)
        off = float(np.linalg.norm(xy - (w.a + d * s)))
        return min(max(s, 0.0), w.length) if off <= reach and -reach <= s <= w.length + reach else None

    corners: list[tuple[np.ndarray, int]] = []  # (point, node) where walls end
    for w, _z0, z1, *_rest in storeys:
        for p in (w.a, w.b):
            if not any(np.linalg.norm(c[:2] - p) <= CORNER and abs(c[2] - z1) <= SAME_LEVEL for c, _n in corners):
                q = np.array([*p, z1])
                corners.append((q, node(q)))
    kept, pier_rows = [], []
    for st in storeys:
        w, z0, z1, piers, _lintels, chain = st
        feet = []
        for lo, hi in piers:
            foot = at(w, (lo + hi) / 2, z0)
            under = None
            for other in kept:
                if abs(other[2] - z0) <= 0.6 and (s := on_line(other[0], foot[:2], CORNER)) is not None:
                    under = next((n for t, n in other[5] if abs(t - s) <= 0.02), None)
                    if under is None:
                        under = node(at(other[0], s, other[2]))
                        other[5].append((s, under))
                    break
            if under is None and z0 <= base + 0.6:
                under = node(foot)
                supports[under] = (True,) * 6
            feet.append(under)
        if any(f is None for f in feet):
            warnings.append(f"{w.element.Name or 'Wall'}: no load-bearing wall or foundation is under it, it does not brace the building")
            continue
        for p, n in corners:
            if abs(p[2] - z1) <= SAME_LEVEL and (s := on_line(w, p[:2], CORNER)) is not None:
                chain.append((s, n))
        total = sum(hi - lo for lo, hi in piers)
        for (lo, hi), foot in zip(piers, feet):
            head = node(at(w, (lo + hi) / 2, z1))
            chain.append(((lo + hi) / 2, head))
            for s in (lo, hi):
                if not any(abs(s - t) <= 0.05 for t, _n in chain):
                    chain.append((s, node(at(w, s, z1))))
            pier_rows.append((Pier(w, hi - lo, (hi - lo) / total, z0, z1, at(w, (lo + hi) / 2, z0)), foot, head))
        kept.append(st)
    piers = []
    for pier, foot, head in pier_rows:
        w, h = pier.wall, float(np.linalg.norm(nodes[head] - nodes[foot]))
        k = float(crack["wall"]) if w.category in ("concrete", "masonry") else 1.0
        E, G, t, l = w.material["E"], w.material["G"], w.thickness, pier.length
        area, inertia = t * l, k * t * l ** 3 / 12
        pier.member = len(members)
        members.append({"i": foot, "j": head, "E": E, "G": G, "A": area, "Iy": inertia, "Iz": k * l * t ** 3 / 12, "J": l * t ** 3 / 3,
                        "zref": np.array([*((w.b - w.a) / w.length), 0.0]), "shear": 12 * E * inertia / (G * k * area / 1.2 * h * h)})
        piers.append(pier)
    for w, z0, z1, own, lintels, chain in kept:
        chain.sort(key=lambda c: c[0])
        for (s0, n0), (s1, n1) in zip(chain, chain[1:]):
            if n0 == n1 or np.linalg.norm(nodes[n1] - nodes[n0]) < 1e-6:
                continue
            middle = (s0 + s1) / 2
            depth = next((d for lo, hi, d in lintels if lo < middle < hi), None)
            if depth is None:
                members.append({"i": n0, "j": n1, "E": STIFF_E, "G": STIFF_E, "A": 1.0, "Iy": 1.0, "Iz": 1.0, "J": 1e-3, "zref": None})
            elif depth > 0.05:
                k = float(crack["wall"])
                E, G, area, inertia = w.material["E"], w.material["G"], w.thickness * depth, k * w.thickness * depth ** 3 / 12
                L = float(np.linalg.norm(nodes[n1] - nodes[n0]))
                members.append({"i": n0, "j": n1, "E": E, "G": G, "A": area, "Iy": inertia, "Iz": k * depth * w.thickness ** 3 / 12,
                                "J": 1e-6, "zref": None, "shear": 12 * E * inertia / (G * k * area / 1.2 * L * L)})

    # beams on walls: with the wall when it braces, else only held up
    soft = []
    for n in (n for n, kind in an.support_kind.items() if kind == "wall" and n in an.supports):
        found = next((st for st in kept if st[1] <= nodes[n][2] <= st[2] + 1.0 and on_line(st[0], nodes[n][:2], st[0].thickness / 2 + 0.2)
                      is not None), None)
        if found is None:
            supports[n] = (SOFT, SOFT, True, False, False, False)
            soft.append(n)
        else:
            near = min((c[1] for c in found[5]), key=lambda c: float(np.linalg.norm(nodes[c] - nodes[n])))
            if np.linalg.norm(nodes[near] - nodes[n]) > 1e-6:
                members.append({"i": near, "j": n, "E": STIFF_E, "G": STIFF_E, "A": 1.0, "Iy": 1.0, "Iz": 1.0, "J": 1.0, "zref": None})
    if not supports:
        return None

    heads = [n for _p, _f, n in pier_rows]
    joints = {n for fm in an.frame_members if an.members[fm["phys"]].kind != "column" for n in (fm["i"], fm["j"])}
    levels = _levels(nodes, sorted({*raised, *heads}, key=lambda n: nodes[n][2]), joints)
    lo, hi = P.min(axis=0), P.max(axis=0)
    edges = [(a + b) / 2 for a, b in zip([base, *(l.z for l in levels)], [l.z for l in levels])] + [float(hi[2])]
    for level, z0, z1 in zip(levels, edges, edges[1:]):
        level.bottom, level.top = z0, z1
    used = {n for m in members for n in (m["i"], m["j"])}
    tied = sorted((used & {n for fm in an.frame_members for n in (fm["i"], fm["j"])}) | set(heads))
    floors = []
    if settings["floors"] == "rigid":
        xy = np.array([nodes[n] for n in tied])
        for _slab, (poly, z0, z1, _t) in slabs:
            near = [n for n, p in zip(tied, xy) if z0 - 0.6 <= p[2] <= z1 + 0.15
                    and (SA._inside(p[None, :2], poly)[0] or SA._seg_dist_poly(p[:2], poly) <= 0.3) and supports.get(n, (0,))[0] is not True]
            near = _one_per_place(nodes, near, joints)
            if len(near) > 1:
                floors.append(near)
    model = Lateral(nodes, members, supports, {}, floors, piers, levels, lo, hi, float(base), soft, warnings)
    model.spin = _spin(model)
    _weights(model, an, slabs, every)
    return model


def _one_per_place(nodes: list, some: list[int], joints: set) -> list[int]:
    """One node for each place in plan: where the beams join the column, else the highest. The floor is there: to hold
    the column's top as well, a little above, would make a false short column between them."""
    return sorted({tuple(np.round(nodes[n][:2], 1)): n for n in sorted(some, key=lambda n: (n in joints, nodes[n][2]))}.values())


def _levels(nodes: list, order: list[int], joints: set) -> list[Level]:
    groups: list[list[int]] = []
    for n in order:
        if groups and nodes[n][2] - nodes[groups[-1][0]][2] <= SAME_LEVEL:
            groups[-1].append(n)
        else:
            groups.append([n])
    groups = [_one_per_place(nodes, g, joints) for g in groups]
    return [Level(float(np.mean([nodes[n][2] for n in g])), g) for g in groups]


def _spin(model: Lateral) -> dict:
    out: dict = {}
    for m in model.members:
        for n in (m["i"], m["j"]):
            if n in model.supports and not all(v is True for v in model.supports[n]):
                d = model.nodes[m["j"]] - model.nodes[m["i"]]
                out.setdefault(n, []).append(d / np.linalg.norm(d))
    return out


def _weights(model: Lateral, an, slabs: list, every: list[Wall]) -> None:
    """What each level carries, and where its centre is."""
    items = []  # (z, x, y, {case: kN})
    for m in an.members:
        w = m.material["density"] * m.section["A"] * m.length
        for t in (0.25, 0.75):
            p = m.a + (m.b - m.a) * t
            items.append((p[2], p[0], p[1], {"G": w / 2}))
    from . import structanalysis as SA

    for slab, (poly, z0, z1, _t) in slabs:
        rec = an.slab_loads.get(slab.GlobalId)
        if rec:
            c = SA._centroid(poly)
            items.append(((z0 + z1) / 2, c[0], c[1], {k: rec[k] for k in ("G", "Q", "S")}))
    for w in every:
        for t in (0.25, 0.75):
            items.append((w.bottom + (w.top - w.bottom) * t, *((w.a + w.b) / 2), {"G": w.weight / 2}))
    moments = [np.zeros(2) for _ in model.levels]
    for z, x, y, w in items:
        i = next((i for i, l in enumerate(model.levels) if l.bottom <= z < l.top or (l is model.levels[-1] and z >= l.bottom)), None)
        if i is None:
            continue  # under the first half storey: it goes to the ground
        for case, v in w.items():
            model.levels[i].weight[case] += v
        moments[i] += np.array([x, y]) * w.get("G", 0.0)
    for level, m in zip(model.levels, moments):
        level.centre = m / level.weight["G"] if level.weight["G"] > 0 else np.mean([model.nodes[n][:2] for n in level.nodes], axis=0)


def push(model: Lateral, level: Level, axis: int, force: float, at: np.ndarray | None = None, turn: float = 0.0) -> dict:
    """{node: load} of a force along X (0) or Y (1) on a level, acting at the point `at`, plus a turning moment (kNm):
    every node takes the same force, and a couple for what is off centre."""
    xy = np.array([model.nodes[n][:2] for n in level.nodes])
    d = xy - xy.mean(axis=0)
    out = {n: np.zeros(6) for n in level.nodes}
    for n in level.nodes:
        out[n][axis] += force / len(level.nodes)
    if at is not None:
        arm = np.asarray(at, float) - xy.mean(axis=0)
        turn += force * (arm[0] if axis == 1 else -arm[1])
    r2 = float((d ** 2).sum())
    if r2 > 1e-6:
        for n, (dx, dy) in zip(level.nodes, d):
            out[n][0] -= turn * dy / r2
            out[n][1] += turn * dx / r2
    return out


def solve(model: Lateral, loads: list[dict], stations: int = 1, axial=None) -> dict:
    return frame.solve_nodal(model.nodes, model.members, model.supports, loads, stations, model.spin, axial, model.floors)


def movement(model: Lateral, level: Level, disp: np.ndarray) -> np.ndarray:
    """A level's movement as one plate from the nodes' displacements: (x, y, turn) about the origin of the plan."""
    rows, rhs = [], []
    for n in level.nodes:
        x, y = model.nodes[n][:2]
        rows += [[1, 0, -y], [0, 1, x]]
        rhs += [disp[n][0], disp[n][1]]
    return np.linalg.lstsq(np.array(rows, float), np.array(rhs, float), rcond=None)[0]


def periods(model: Lateral, weights: list[float]) -> tuple[float, float]:
    """The first period along X and Y (s), after Rayleigh, from the push of forces that grow with the height."""
    push_of = [max(w, 1e-6) * max(l.z - model.base, 0.1) for w, l in zip(weights, model.levels)]
    cases = []
    for axis in (0, 1):
        case: dict = {}
        for level, f in zip(model.levels, push_of):
            _add(case, push(model, level, axis, f, level.centre))
        cases.append(case)
    r = solve(model, cases)
    out = []
    for axis in (0, 1):
        u = np.array([np.mean([r["displacements"][axis][n][axis] for n in level.nodes]) for level in model.levels])
        work = float(np.dot(push_of, u))
        out.append(2 * math.pi * math.sqrt(float(np.dot(weights, u ** 2)) / (9.81 * work)) if work > 0 else 0.0)
    return out[0], out[1]


def _add(into: dict, loads: dict) -> None:
    for n, v in loads.items():
        into[n] = into.get(n, np.zeros(6)) + v


def lean_cases(model: Lateral, settings: dict) -> dict:
    """The building out of plumb: a part of the ultimate weight of each level, sideways."""
    f = settings["uls"]
    out = {}
    for axis, case in enumerate(("Lx", "Ly")):
        out[case] = {}
        for level in model.levels:
            weight = sum(float(f.get(k, 0.0)) * v for k, v in level.weight.items())
            _add(out[case], push(model, level, axis, max(float(settings["lean"]), 1e-4) * weight, level.centre))
    return out


def stability(model: Lateral, settings: dict, results: dict, cases: list[str]) -> list[dict]:
    """How near each storey is to falling sideways under its own load: theta = P d / (V h), and 1 / theta (alpha cr)."""
    f = settings["uls"]
    rows = []
    for axis, case in enumerate(("Lx", "Ly")):
        disp = results["displacements"][cases.index(case)]
        below, z = 0.0, model.base
        weights = [sum(float(f.get(k, 0.0)) * v for k, v in level.weight.items()) for level in model.levels]
        for i, level in enumerate(model.levels):
            u = float(np.mean([disp[n][axis] for n in level.nodes]))
            P = sum(weights[i:])
            V = max(float(settings["lean"]), 1e-4) * P
            h = level.z - z
            theta = max(0.0, P * (u - below) / (V * h)) if V > 0 and h > 0 else 0.0
            rows.append({"direction": "XY"[axis], "z": round(level.z, 2), "theta": round(theta, 4),
                         "alpha": round(1 / theta, 1) if theta > 1e-4 else None})
            below, z = u, level.z
    return rows


def axial_forces(model: Lateral, an, gravity_N: dict, factors: dict, wall_loads: dict) -> np.ndarray:
    """The force in each member that second-order effects come from: the frame's own, the load on the piers, and what
    the rest of the level (walls that do not brace) leans on them."""
    out = np.zeros(len(model.members))
    for case, N in gravity_N.items():
        out[:len(an.frame_members)] += float(factors.get(case, 0.0)) * N.mean(axis=1)
    for p in model.piers:
        out[p.member] = -p.share * sum(float(factors.get(c, 0.0)) * v for c, v in wall_loads.get(p.wall.element.GlobalId, {}).items())
    upright = [i for i, m in enumerate(model.members) if abs(model.nodes[m["j"]][2] - model.nodes[m["i"]][2]) > 0.3
               and (i < len(an.frame_members) or any(p.member == i for p in model.piers))]
    below = model.base
    for i, level in enumerate(model.levels):
        total = sum(float(factors.get(k, 0.0)) * v for l in model.levels[i:] for k, v in l.weight.items())
        middle = (below + level.z) / 2
        here = [k for k in upright if min(model.nodes[model.members[k]["i"]][2], model.nodes[model.members[k]["j"]][2]) < middle
                < max(model.nodes[model.members[k]["i"]][2], model.nodes[model.members[k]["j"]][2])]
        carried = -sum(out[k] for k in here if out[k] < 0)
        if carried > 0 and total > carried:
            for k in here:
                if out[k] < 0:
                    out[k] *= total / carried
        elif here and carried <= 0 < total:
            for k in here:
                out[k] = -total / len(here)
        below = level.z
    return out
