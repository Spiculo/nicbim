# SPDX-License-Identifier: GPL-3.0-or-later
"""Foundations on soil (D405).

A footing takes the columns and walls that stand on it. Under the service loads, the pressure on the part of it that
the force stays in the middle of is compared with what the soil allows. It must not slide, and it must not lift. Its
bars and punching are designed for the ultimate loads. Where a column has no footing, a square one is proposed.

With a soil stiffness, footings give way: the columns and walls on them stand on springs (stiffness x area, and x the
second moment of the area). Settlement in time, groundwater and piles are not included.
"""
from __future__ import annotations

import math

import numpy as np

from . import app_bridge as B
from . import concrete

UNIT_WEIGHT = 25.0
QUAKE = 1.5  # the soil may take this much more in an earthquake


def footings() -> list[dict]:
    from . import structanalysis as SA

    out = []
    for e in B._model.by_type("IfcFooting"):
        o = SA._slab_outline(e)
        if o is None:
            continue
        poly, z0, z1, _t = o
        area = SA._polygon_area(poly)
        if area < 0.01:
            continue
        edges = [poly[(i + 1) % len(poly)] - poly[i] for i in range(len(poly))]
        u = max(edges, key=lambda v: float(np.linalg.norm(v)))
        u = u / np.linalg.norm(u)
        v = np.array([-u[1], u[0]])
        c = SA._centroid(poly)
        along, across = (poly - c) @ u, (poly - c) @ v
        L, W = float(along.max() - along.min()), float(across.max() - across.min())
        out.append({"element": e, "poly": poly, "bottom": z0, "top": z1, "area": area, "centre": c, "u": u, "v": v, "length": L,
                    "width": W, "rectangle": abs(L * W - area) < 0.02 * area, "thickness": z1 - z0})
    return out


def under(found: list[dict], point) -> dict | None:
    """The footing a point stands on."""
    from . import structanalysis as SA

    p = np.asarray(point, float)
    return next((f for f in found if abs(p[2] - f["top"]) <= 0.6 and SA._inside(p[None, :2], f["poly"])[0]), None)


def springs(supports: dict, nodes: list, settings: dict) -> None:
    """Column bases on a footing get the soil's springs in place of a rigid base."""
    k = float(settings["soil_stiffness"])
    if k <= 0:
        return
    found = footings()
    on = {n: f for n in supports if (f := under(found, nodes[n])) is not None}
    for n, f in on.items():
        share = f["area"] / sum(1 for g in on.values() if g is f)
        turn = k * share ** 2 / 12
        fixed = supports[n][3] is True
        supports[n] = (0.5 * k * share, 0.5 * k * share, k * share, turn if fixed else False, turn if fixed else False, fixed)


def pressure(N: float, Mu: float, Mv: float, length: float, width: float) -> float:
    """The pressure on the part of a rectangle that the force is in the middle of; Mu tips it along its length."""
    if N <= 0:
        return math.inf
    a, b = length - 2 * abs(Mu) / N, width - 2 * abs(Mv) / N
    return N / (a * b) if a > 0.02 * length and b > 0.02 * width else math.inf


def _check(f: dict, loads: dict, side: float, settings: dict, st: dict) -> dict:
    """loads: {combination: (N down, Hx, Hy, Mx, My) at the footing's centre and top}."""
    from . import structanalysis as SA

    allowed, own = float(settings["soil_bearing"]), UNIT_WEIGHT * f["area"] * f["thickness"]
    checks = {"soil pressure": 0.0, "sliding": 0.0, "lifting": 0.0}
    peak, largest, combination = 0.0, 0.0, ""
    for name, (N, Hx, Hy, Mx, My) in loads.items():
        service = name.startswith("SLS")
        factor = 1.0 if service else 0.9
        total = N + own * factor
        H = math.hypot(Hx, Hy)
        if H > 1e-3:
            checks["sliding"] = max(checks["sliding"], H / max(total * float(settings["soil_friction"]), 1e-6))
        if total <= 0 or N < 0:
            checks["lifting"] = max(checks["lifting"], -N / own)
        # the force moves by M / N: My tips it towards +x, Mx towards -y; the horizontal force acts over the thickness
        tip = np.array([My + Hx * f["thickness"], -Mx + Hy * f["thickness"]])
        if f["rectangle"]:
            q = pressure(total, float(tip @ f["u"]), float(tip @ f["v"]), f["length"], f["width"])
        else:
            q = max(total / f["area"] + 6 * abs(float(tip @ f["u"])) / (f["area"] * f["length"])
                    + 6 * abs(float(tip @ f["v"])) / (f["area"] * f["width"]), 0.0)
        if service or "quake" in name:
            u = q / (allowed * (1.0 if service else QUAKE))
            if u > checks["soil pressure"]:
                checks["soil pressure"], peak, combination = u, q, name
        if not service and math.isfinite(q):
            largest = max(largest, min(q, 10 * allowed) - own * factor / f["area"])
    d = max(f["thickness"] - 0.05 - 0.016, 0.5 * f["thickness"])
    out = max((min(f["length"], f["width"]) if not f["rectangle"] else f["width"]) - side, 0.0) / 2
    if f["rectangle"]:
        out = max(out, (f["length"] - side) / 2 if f.get("pad", True) else 0.0)
    bars = ""
    if f["rectangle"] and largest > 0 and not f.get("several"):
        M = largest * out ** 2 / 2
        steel, _b, _u = concrete.bending(M, 1.0, d, f["thickness"] - d, st, f["thickness"])
        limit = st["depth"] * st["xlim"] * d
        checks["bending"] = M / (st["block"] * limit * (d - limit / 2))
        least = st["min_bending"] * d if st["code"] == "en" else 0.0018 * f["thickness"]
        bars = concrete.pick_mesh(max(steel, least), st)["text"] + " both ways, bottom"
        if f.get("pad", True):
            net = largest * max(0.0, f["area"] - (side + 2 * d) ** 2)
            checks["punching"] = concrete.punching(net, side, side, d, max(steel, least) / d, st)
    worst = max(checks, key=checks.get)
    u = checks[worst]
    warn = float(settings["warn_utilisation"])
    return {"pressure": round(peak, 1) if math.isfinite(peak) else None, "utilisation": round(min(u, 99.0), 3), "governing": worst,
            "combination": combination, "status": "fail" if u > 1 else "warn" if u > warn else "pass", "reinforcement": bars}


def _pad(centre, side: float, thickness: float) -> dict:
    return {"area": side * side, "length": side, "width": side, "thickness": thickness, "rectangle": True, "centre": np.asarray(centre),
            "u": np.array([1.0, 0.0]), "v": np.array([0.0, 1.0])}


def report(an, bases: list[dict], names: list[str], settings: dict) -> list[dict]:
    """bases: [{point, forces (combinations, 6: what the ground gives), side, name, wall (length, direction) or None}]."""
    found = footings()
    st = concrete.strengths(settings)
    groups: dict[int, list] = {}
    rows, alone = [], []
    for base in bases:
        f = under(found, base["point"])
        if f is None:
            alone.append(base)
        else:
            groups.setdefault(f["element"].id(), [f]).append(base)
    use = [i for i, n in enumerate(names) if n.startswith(("SLS", "ULS"))]
    for f, *stand in groups.values():
        loads = {}
        for i in use:
            N = Hx = Hy = Mx = My = 0.0
            for base in stand:
                r = base["forces"][i]  # what the ground gives: the footing takes the opposite
                dx, dy = np.asarray(base["point"][:2]) - f["centre"]
                N, Hx, Hy = N + r[2], Hx - r[0], Hy - r[1]
                Mx, My = Mx - r[3] - r[2] * dy, My - r[4] + r[2] * dx
            loads[names[i]] = (N, Hx, Hy, Mx, My)
        f["pad"] = len(stand) == 1 and not stand[0].get("wall")
        f["several"] = len(stand) > 1 and not all(b.get("wall") for b in stand)  # a raft: its bars are not designed
        row = _check(f, loads, max(b["side"] for b in stand) if not any(b.get("wall") for b in stand) else min(b["side"] for b in stand),
                     settings, st)
        rows.append({"guid": f["element"].GlobalId, "name": f["element"].Name or "Footing", "size": f"{f['length']:.2f} x {f['width']:.2f} x "
                     f"{f['thickness']:.2f} m", "carries": len(stand), "proposed": False, **row})
    for base in alone:
        loads = {names[i]: (base["forces"][i][2], *(-base["forces"][i][j] for j in (0, 1, 3, 4))) for i in use}
        row, size = None, 0.6
        strip = base.get("wall")
        while size <= 6.0:
            thickness = max(0.3, math.ceil((size - base["side"]) / 4 / 0.05) * 0.05)
            f = _pad(base["point"][:2], size, thickness)
            if strip:
                length, u = strip
                f.update(length=length, area=size * length, u=np.array(u), v=np.array([-u[1], u[0]]), pad=False)
            for _ in range(20):
                row = _check(f, loads, base["side"], settings, st)
                if row["governing"] not in ("punching", "bending") or row["status"] != "fail":
                    break
                f["thickness"] += 0.05
            if row["status"] != "fail" or row["governing"] == "sliding" and size > 3.0:
                break
            size = round(size + 0.1, 2)
        if row["status"] == "warn":  # it is as large as it needs to be
            row["status"] = "pass"
        text = f"{f['length']:.2f} x {f['width']:.2f} x {f['thickness']:.2f} m"
        rows.append({"guid": base["guid"], "name": base["name"], "size": text, "carries": 1, "proposed": True, **row})
    return rows
