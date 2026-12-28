# SPDX-License-Identifier: GPL-3.0-or-later
"""Wind on the building (D396, D402), after the project's design code (designcodes).

The basic wind speed, the terrain and a hill near the building give the pressure on each level's strip of facade, along
X and along Y. Gusts add to it on a building that moves with them. Each level takes the wind of half a storey below and
above it, at the middle of the facade; the ground's half storey goes to the foundations.

Wind at an angle is part of both directions together. A part of the wind also acts off centre and turns the building.
Suction lifts the roofs, more near their edges. It acts with the light permanent load. Friction is not included.
"""
from __future__ import annotations

import numpy as np

from . import designcodes, lateral
from .designcodes import peak_pressure  # noqa: F401

CASES = ("Wx", "Wy")
TURNS = ("Tx", "Ty")


def roof(an, settings: dict, walls: list) -> dict | None:
    """What the suction on roofs needs, before the slabs' loads are shared: {inner, edge (kN/m2), lo, hi, strip (m)}."""
    from . import structanalysis as SA

    if float(settings["wind_speed"]) <= 0:
        return None
    outlines = [o for s in SA._slabs() if SA._is_roof(s) and (o := SA._slab_outline(s)) is not None]
    if not outlines:
        return None
    lo, hi = np.min([o[0].min(axis=0) for o in outlines], axis=0), np.max([o[0].max(axis=0) for o in outlines], axis=0)
    base = min([an.nodes[n][2] for n in an.supports if an.support_kind.get(n) != "wall"] + [w[5] for w in walls]
               or [min(o[1] for o in outlines)])
    height = max(max(o[2] for o in outlines) - base, 0.5)
    unit = {**settings, "wind_coefficient": 1.0}
    q = designcodes.level_pressure(unit, height, height, float(max(hi - lo)))
    if settings["design_code"] != "eurocode":
        q *= float(settings["wind_gust"])
    return {"inner": q * float(settings["wind_roof"]), "edge": q * float(settings["wind_roof_edge"]), "lo": lo, "hi": hi,
            "strip": min(float(max(hi - lo)), 2 * height) / 10}


def roof_suction(site: dict, points: np.ndarray) -> np.ndarray:
    """kN/m2 upwards at points in plan."""
    d = np.minimum((points - site["lo"]).min(axis=1), (site["hi"] - points).min(axis=1))
    return np.where(d <= site["strip"], site["edge"], site["inner"])


def cases(model: lateral.Lateral, settings: dict, periods: tuple[float, float]) -> tuple[dict, dict] | None:
    """({case: node loads}, what was applied), or None without a wind speed."""
    speed = float(settings["wind_speed"])
    if speed <= 0:
        return None
    lo, hi, height = model.lo, model.hi, model.height
    size = hi - lo
    out, rows, gusts = {}, [], {}
    eccentricity = float(settings["wind_eccentricity"])
    for axis, (case, turn) in enumerate(zip(CASES, TURNS)):
        width, depth = float(size[1 - axis]), float(size[axis])
        period = periods[axis]
        gust = designcodes.gust_factor(settings, height, max(width, 0.1), max(depth, 0.1), 1 / period if period > 0 else 0.0)
        gusts["XY"[axis]] = round(gust, 3)
        middle = (lo[:2] + hi[:2]) / 2
        out[case], out[turn] = {}, {}
        for level in model.levels:
            pressure = gust * designcodes.level_pressure(settings, level.top - model.base, height, width)
            force = pressure * width * max(level.top - level.bottom, 0.0)
            lateral._add(out[case], lateral.push(model, level, axis, force, middle))
            lateral._add(out[turn], lateral.push(model, level, axis, 0.0, None, force * eccentricity * width))
            rows.append({"direction": "XY"[axis], "z": round(level.z, 3), "force_kN": round(force, 2), "pressure": round(pressure, 3)})
    top = max((r["pressure"] for r in rows), default=0.0)
    return out, {"speed": speed, "terrain": settings["wind_terrain"], "height": round(height, 2), "pressure": top, "levels": rows,
                 "base": model.base, "gust": gusts, "hill": round(designcodes.orography(settings, height), 3),
                 "periods": [round(p, 3) for p in periods]}


def combinations(settings: dict) -> dict:
    """The combinations the wind leads, with the permanent load full and light: along each direction, at an angle, and off
    centre. The light ones have the roof's suction."""
    out = {}
    diagonal, off = float(settings["wind_diagonal"]), float(settings["wind_torsion"])
    for name, key in (("ULS wind", "uls_wind"), ("ULS wind light", "uls_wind_light"), ("SLS wind", "sls_wind")):
        factors = {k: v for k, v in settings[key].items() if k != "W"}
        w = float(settings[key].get("W", 0.0))
        if not w:
            continue
        if key == "uls_wind_light":
            factors["U"] = w
        for axis, case in enumerate(CASES):
            for sign, sense in ((1, "+"), (-1, "-")):
                out[f"{name} {sense}{case[1].upper()}"] = {**factors, case: sign * w}
                for side, mark in ((1, "left"), (-1, "right")) if off and settings["wind_eccentricity"] else ():
                    out[f"{name} {sense}{case[1].upper()} {mark}"] = {**factors, case: sign * w * off, TURNS[axis]: side * w * off}
        for sx, mx in ((1, "+"), (-1, "-")) if diagonal else ():
            for sy, my in ((1, "+"), (-1, "-")):
                out[f"{name} {mx}X{my}Y"] = {**factors, "Wx": sx * w * diagonal, "Wy": sy * w * diagonal}
    return out


def sway(model: lateral.Lateral, wind: dict, displacements: dict, settings: dict) -> dict | None:
    """The largest horizontal movement of a level in the SLS wind combinations, against height / limit."""
    worst = None
    for name, disp in displacements.items():
        for level in model.levels:
            h = float(level.z - wind["base"])
            if h <= 0.1:
                continue
            u = max(float(np.hypot(disp[n][0], disp[n][1])) for n in level.nodes)
            ratio = u * float(settings["sway_limit"]) / h
            if worst is None or ratio > worst["utilisation"]:
                worst = {"combination": name, "displacement": u, "height": h, "limit": h / float(settings["sway_limit"]),
                         "utilisation": ratio}
    if worst is None:
        return None
    return {k: round(v, 5) if isinstance(v, float) else v for k, v in worst.items()} | {
        "status": "fail" if worst["utilisation"] > 1 else "pass"}
