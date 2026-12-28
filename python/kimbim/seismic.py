# SPDX-License-Identifier: GPL-3.0-or-later
"""Earthquake as static lateral forces (D403), after the project's design code (designcodes.seismic).

The weight that shakes is the permanent load, the walls included, and a part of the imposed load and the snow. The
period and the spectrum give the shear at the base. It is shared between the levels by weight and height, at each
level's centre of weight, and also off centre. Both directions act together: all of one and a part of the other.

This method is for regular buildings. It is not a modal or time-history analysis.
"""
from __future__ import annotations

import numpy as np

from . import designcodes, lateral

CASES = ("Ex", "Ey")
TURNS = ("Rx", "Ry")


def level_weights(model: lateral.Lateral, settings: dict) -> list[float]:
    part = settings["seismic_mass"]
    return [sum(v * (1.0 if k == "G" else float(part.get(k, 0.0))) for k, v in level.weight.items()) for level in model.levels]


def cases(model: lateral.Lateral, settings: dict, periods: tuple[float, float]) -> tuple[dict, dict] | None:
    if not designcodes.seismic_active(settings) or not model.levels:
        return None
    weights = level_weights(model, settings)
    total = sum(weights)
    if total <= 0:
        return None
    size = model.hi - model.lo
    out, info = {}, {"weight": round(total, 1), "directions": [], "levels": []}
    top = max(l.z for l in model.levels) - model.base
    for axis, (case, turn) in enumerate(zip(CASES, TURNS)):
        r = designcodes.seismic(settings, top, len(model.levels), periods[axis])
        shear = r["coefficient"] * total
        share = np.array([w * max(l.z - model.base, 0.1) ** r["power"] for w, l in zip(weights, model.levels)])
        forces = shear * (1 - r["top"]) * share / share.sum()
        forces[-1] += shear * r["top"]
        out[case], out[turn] = {}, {}
        for level, force in zip(model.levels, forces):
            lateral._add(out[case], lateral.push(model, level, axis, float(force), level.centre))
            lateral._add(out[turn], lateral.push(model, level, axis, 0.0, None,
                                                 float(force) * float(settings["seismic_torsion"]) * float(size[1 - axis])))
            info["levels"].append({"direction": "XY"[axis], "z": round(level.z, 3), "force_kN": round(float(force), 2)})
        info["directions"].append({"direction": "XY"[axis], "period": round(r["period"], 3), "model_period": round(periods[axis], 3),
                                   "coefficient": round(r["coefficient"], 4), "shear_kN": round(shear, 2)})
        info["vertical"] = round(r["vertical"], 4)
    return out, info


def combinations(settings: dict, vertical: float) -> dict:
    out = {}
    cross = float(settings["seismic_cross"])
    off = float(settings["seismic_torsion"]) > 0
    for name, key, sense in (("ULS quake", "uls_seismic", 1), ("ULS quake light", "uls_seismic_light", -1)):
        e = float(settings[key].get("E", 0.0))
        if not e:
            continue
        factors = {k: v for k, v in settings[key].items() if k != "E"}
        factors["G"] = factors.get("G", 0.0) + sense * vertical * e
        for axis, case in enumerate(CASES):
            other = CASES[1 - axis]
            for s, m in ((1, "+"), (-1, "-")):
                for so, mo in ((1, "+"), (-1, "-")) if cross else ((0, ""),):
                    for side, mark in ((1, " left"), (-1, " right")) if off else ((0, ""),):
                        label = f"{name} {m}{case[1].upper()}" + (f"{mo}{other[1].upper()}" if cross else "") + mark
                        out[label] = {**factors, case: s * e, **({other: so * e * cross} if cross else {}),
                                      **({TURNS[axis]: side * e} if off else {})}
    return out


def drift(model: lateral.Lateral, settings: dict, displacements: dict) -> dict | None:
    """The largest storey drift in the earthquake, at the corners of the plan, against the limit."""
    if not displacements:
        return None
    corners = [(x, y) for x in (model.lo[0], model.hi[0]) for y in (model.lo[1], model.hi[1])]
    real = float(settings["seismic_displacement"]) / (1.0 if settings["design_code"] == "eurocode" else float(settings["seismic_importance"]))
    limit = float(settings["seismic_drift"])
    worst = None
    for name, disp in displacements.items():
        below, z = np.zeros(3), model.base
        for level in model.levels:
            now = lateral.movement(model, level, disp)
            d = now - below
            move = max(float(np.hypot(d[0] - d[2] * y, d[1] + d[2] * x)) for x, y in corners) * real
            ratio = move / max(level.z - z, 0.1)
            if worst is None or ratio > worst["drift"]:
                worst = {"combination": name, "z": round(level.z, 2), "movement": round(move, 5), "drift": ratio, "limit": limit}
            below, z = now, level.z
    worst["utilisation"] = round(worst["drift"] / limit, 3)
    worst["drift"] = round(worst["drift"], 5)
    worst["status"] = "fail" if worst["utilisation"] > 1 else "pass"
    return worst
