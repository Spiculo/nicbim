# SPDX-License-Identifier: GPL-3.0-or-later
"""Force diagrams and the deflected shape over the model (D396), from the analysis of structanalysis.

Each member's diagram stands on its axis: bending on the side in tension, the rest towards the member's own
axis. Forces are the envelope of the ultimate combinations (at each point, the largest with its sign); the
deflected shape is the SLS combination's, enlarged.
"""
from __future__ import annotations

import json

import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import engsettings, frame
from . import structanalysis as SA

# quantity -> (unit, local axis it is drawn along (1 y, 2 z), sign)
QUANTITIES = {"N": ("kN", 2, 1.0), "Vy": ("kN", 1, 1.0), "Vz": ("kN", 2, 1.0),
              "My": ("kNm", 2, 1.0),  # positive My bends the member's +z side into tension
              "Mz": ("kNm", 1, -1.0), "deflection": ("mm", 0, 1.0)}
_cache: dict = {"key": None, "model": None, "report": None}


def _report() -> dict:
    settings = engsettings.get("structure_settings")
    key = (B._current_id(), json.dumps(settings, sort_keys=True))
    if _cache["model"] is not B._model or _cache["key"] != key:
        _cache.update(key=key, model=B._model, report=SA.run_analysis(settings))
    return _cache["report"]


def structure_diagrams(quantity: str) -> str:
    """The diagram of `quantity` (N, Vy, Vz, My, Mz or deflection) of every analysed member:
    {unit, peak, members: [{guid, base, curve, at, value}]}; points in world metres, `at` where the peak is."""
    if B._model is None:
        return A._fail("no model open")
    if quantity not in QUANTITIES:
        return A._fail(f"unknown diagram {quantity}")
    try:
        report = _report()
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    if not report["ok"]:
        return A._fail(report["error"])
    if "_sls" not in report:
        return A._fail("there are no columns or beams to analyse")
    an: SA.Analysis = report["_analysis"]
    unit, axis, sign = QUANTITIES[quantity]
    rows = []
    for m in an.members:
        base, values, across = [], [], None
        for idx, _t0, _t1 in m.subs:
            fm = an.frame_members[idx]
            a, b = np.asarray(an.nodes[fm["i"]], float), np.asarray(an.nodes[fm["j"]], float)
            R, _L = frame.local_axes(a, b, fm["zref"])
            across = R[axis] * sign
            if quantity == "deflection":
                v = np.asarray(report["_sls"][idx], float)
            else:
                cases = report["_forces"][quantity][:, idx, :]
                v = cases[np.abs(cases).argmax(axis=0), np.arange(cases.shape[1])]
            t = np.linspace(0.0, 1.0, len(v))[:, None]
            base.append(a + (b - a) * t)
            values.append(v)
        if base:
            rows.append((m, np.vstack(base), np.concatenate(values), across))
    if not rows:
        return A._fail("there are no columns or beams to analyse")

    def size(v):
        return np.linalg.norm(v, axis=1) if v.ndim == 2 else np.abs(v)

    peak = max(float(size(v).max()) for _m, _b, v, _a in rows)
    height = min(max(0.2 * float(np.median([m.length for m, *_ in rows])), 0.3), 1.5)  # the peak's size, m
    scale = height / peak if peak > 1e-9 else 0.0
    out = []
    for m, base, v, across in rows:
        curve = base + scale * (v if v.ndim == 2 else np.outer(v, across))
        i = int(size(v).argmax())
        value = float(size(v)[i]) * 1000.0 if quantity == "deflection" else float(v[i])
        out.append({"guid": m.element.GlobalId, "base": base.round(4).tolist(), "curve": curve.round(4).tolist(),
                    "at": curve[i].round(4).tolist(), "value": round(value, 2)})
    return B._dump({"ok": True, "quantity": quantity, "unit": unit, "members": out,
                    "peak": round(peak * (1000.0 if quantity == "deflection" else 1.0), 2),
                    "combinations": ["SLS"] if quantity == "deflection" else report["_names"]})
