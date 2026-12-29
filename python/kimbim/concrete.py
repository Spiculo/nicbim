# SPDX-License-Identifier: GPL-3.0-or-later
"""Reinforced concrete design (D404): the bars that beams, columns, walls and slabs need.

EN 1992-1-1, or ACI 318 (CIRSOC 201 follows it), with a rectangular stress block:

* beams: bars at the top and the bottom, compression bars when the section needs them, stirrups;
* columns: bending both ways with axial force, with the second-order moment of the column itself (nominal curvature,
  or the ACI moment magnifier); bars all round, ties;
* walls: bending in their plane with axial force, buckling out of it, shear;
* slabs: the span is twice the longest way to a support; bars per metre, and punching at columns.

The utilisation says whether the *section* is enough with the most steel the code allows, so it stays low when a normal
amount of steel is enough. Units: m, kN, kN/m2 inside; mm and cm2 in the texts. Circular columns are designed as the
square with the same area. Anchorage, laps, cracks and ductile detailing for earthquakes are not designed.
"""
from __future__ import annotations

import math
import re

import numpy as np

STEEL_E = 200e6
RATIOS = 0.04  # the most steel, as part of the section


def strengths(settings: dict, name: str = "") -> dict:
    """The design values of the project's code; the concrete's class comes from its name when it has one (C25/30, H-25)."""
    c = settings["concrete_design"]
    found = re.search(r"(?:^|[^A-Za-z])[CH]\s?-?\s?(\d{2,3})(?!\d)", name or "")
    fc = float(found.group(1)) if found and 12 <= int(found.group(1)) <= 100 else float(c["fc"])
    fy = float(c["fy"])
    out = {"fc": fc, "fy": fy, "cover": float(c["cover"]), "sizes": [int(v) for v in settings["bar_sizes"].split()],
           "code": "en" if settings["design_code"] == "eurocode" else "aci"}
    if out["code"] == "en":
        over = max(0.0, fc - 50)
        fcd = float(c["alpha_cc"]) * fc / float(c["gamma_c"]) * 1000
        fctm = 0.3 * fc ** (2 / 3) if fc <= 50 else 2.12 * math.log(1 + (fc + 8) / 10)
        return {**out, "gamma_c": float(c["gamma_c"]), "fcd": fcd, "block": (1 - over / 200) * fcd, "depth": 0.8 - over / 400,
                "xlim": 0.45 if fc <= 50 else 0.35, "ecu": 0.0035 if fc <= 50 else 0.0026 + 0.035 * ((90 - fc) / 100) ** 4,
                "fyd": fy / float(c["gamma_s"]) * 1000, "min_bending": max(0.26 * fctm / fy, 0.0013), "min_column": 0.002}
    phi = {k: float(c[f"phi_{k}"]) for k in ("bending", "compression", "shear")}
    return {**out, "phi": phi, "fcd": 0.85 * fc * 1000, "block": phi["bending"] * 0.85 * fc * 1000,
            "depth": min(0.85, max(0.65, 0.85 - 0.05 * (fc - 28) / 7)), "xlim": 0.375, "ecu": 0.003, "fyd": phi["bending"] * fy * 1000,
            "min_bending": max(0.25 * math.sqrt(fc), 1.4) / fy, "min_column": 0.01}


def bar_area(size: float) -> float:
    return math.pi * (size / 1000.0) ** 2 / 4


def bending(M: float, b: float, d: float, d2: float, st: dict, h: float | None = None) -> tuple[float, float, float]:
    """(steel in tension, steel in compression (m2), utilisation) for a moment M on a section b x d."""
    h = h or d + d2
    amax = st["depth"] * st["xlim"] * d
    limit = st["block"] * b * amax * (d - amax / 2)
    most = limit + st["fyd"] * RATIOS / 2 * b * h * max(d - d2, 0.0)
    if M <= 0:
        return 0.0, 0.0, 0.0
    if M <= limit:
        a = d - math.sqrt(max(d * d - 2 * M / (st["block"] * b), 0.0))
        return st["block"] * b * a / st["fyd"], 0.0, M / most
    extra = (M - limit) / (st["fyd"] * max(d - d2, 0.01))
    return st["block"] * b * amax / st["fyd"] + extra, extra, M / most


def shear(V: float, b: float, d: float, steel: float, st: dict) -> tuple[float, float, float]:
    """(stirrup steel per metre (m2/m), utilisation of the section, largest spacing (m))."""
    fc, fy = st["fc"], st["fy"]
    if st["code"] == "en":
        k = min(2.0, 1 + math.sqrt(0.2 / d))
        vc = max(0.18 / st["gamma_c"] * k * (100 * min(steel / (b * d), 0.02) * fc) ** (1 / 3), 0.035 * k ** 1.5 * math.sqrt(fc)) * 1000 * b * d
        z = 0.9 * d
        crush = b * z * 0.6 * (1 - fc / 250) * st["fcd"]
        least = 0.08 * math.sqrt(fc) / fy * b
        ratio = 2 * V / crush  # sin 2θ of the strut
        if V <= vc:
            return least, ratio, min(0.75 * d, 0.6)
        theta = 0.5 * math.asin(min(1.0, ratio))
        cot = min(2.5, 1 / math.tan(max(theta, 0.05)))
        return max(least, V / (z * st["fyd"] * cot)), ratio, min(0.75 * d, 0.6)
    phi = st["phi"]["shear"]
    vc = 0.17 * math.sqrt(fc) * 1000 * b * d
    least = max(0.062 * math.sqrt(fc), 0.35) / fy * b
    most = phi * (vc + 0.66 * math.sqrt(fc) * 1000 * b * d)
    if V <= phi * vc / 2:
        return 0.0, V / most, min(d / 2, 0.6)
    need = max(0.0, V / phi - vc)
    high = need > 0.33 * math.sqrt(fc) * 1000 * b * d
    return max(least, need / (fy * 1000 * d)), V / most, min(d / 4, 0.3) if high else min(d / 2, 0.6)


def pick_bars(steel: float, width: float, st: dict, least: int = 10) -> dict:
    """The bars in one or two layers nearest above `steel`: {n, size, area, text}."""
    best = None
    for size in (s for s in st["sizes"] if s >= least):
        gap = max(size / 1000.0, 0.025)
        room = max(2, int((width + gap) / (size / 1000.0 + gap)))
        n = max(2, math.ceil(steel / bar_area(size) - 1e-6))
        if n > 2 * room:
            continue
        cost = n * bar_area(size) * (1.0 if n <= room else 1.1)
        if best is None or cost < best[0] - 1e-9:
            best = (cost, n, size)
    if best is None:
        size = st["sizes"][-1]
        best = (0.0, math.ceil(steel / bar_area(size)), size)
    return {"n": best[1], "size": best[2], "area": best[1] * bar_area(best[2]), "text": f"{best[1]} Ø{best[2]}"}


def pick_mesh(steel: float, st: dict, largest: float = 0.3) -> dict:
    """Bars at a spacing for `steel` m2 per metre."""
    for size in (s for s in st["sizes"] if s >= 8):
        spacing = min(largest, math.floor(bar_area(size) / max(steel, 1e-9) / 0.025) * 0.025)
        if spacing >= 0.1:
            return {"size": size, "spacing": spacing, "text": f"Ø{size} / {spacing * 1000:.0f}"}
    size = st["sizes"][-1]
    spacing = max(0.05, math.floor(bar_area(size) / max(steel, 1e-9) / 0.01) * 0.01)
    return {"size": size, "spacing": spacing, "text": f"Ø{size} / {spacing * 1000:.0f}"}


def pick_stirrups(per_metre: float, largest: float, b: float, st: dict) -> str:
    legs = 2 if b <= 0.5 else 4
    if per_metre <= 0:
        return ""
    sizes = [s for s in st["sizes"] if s <= 16] or st["sizes"][:1]
    for size in sizes:
        spacing = min(math.floor(legs * bar_area(size) / per_metre / 0.025) * 0.025, math.floor(largest / 0.025) * 0.025)
        if spacing >= 0.075:
            break
    return f"Ø{size} / {max(spacing, 0.05) * 1000:.0f}" + (f" x{legs}" if legs > 2 else "")


def beam(b: float, h: float, top: float, bottom: float, side: float, V: float, tension: float, st: dict) -> dict:
    """Design a beam from its largest moments that put the top, the bottom and a side in tension."""
    edge = st["cover"] + 0.016
    d = max(h - edge, 0.5 * h)
    rows, use = {}, []
    for name, M in (("top", top), ("bottom", bottom)):
        steel, back, u = bending(M, b, d, edge, st, h)
        rows[name] = max(steel + max(tension, 0.0) / st["fyd"] / 2, 0.0)
        rows[name + "_back"] = back
        use.append(u)
    least = st["min_bending"] * b * d
    up, down = max(rows["top"], rows["bottom_back"], 0.0), max(rows["bottom"], rows["top_back"], least)
    if top > 1e-6:
        up = max(up, least)
    lateral, _back, u = bending(side, h, max(b - edge, 0.5 * b), edge, st, b)
    stirrup, shear_use, largest = shear(V, b, d, min(up or down, down), st)
    room = b - 2 * (st["cover"] + 0.008)
    bars = {"top": pick_bars(up, room, st), "bottom": pick_bars(down, room, st)}
    text = f"top {bars['top']['text']}, bottom {bars['bottom']['text']}"
    if lateral > 0.1 * (up + down):
        text += f", each side {pick_bars(lateral, h - 2 * edge, st)['text']}"
        use.append(u)
    links = pick_stirrups(stirrup, largest, b, st) or pick_stirrups(1e-6, largest, b, st)
    bend = max(use)
    return {"utilisation": max(bend, shear_use), "governing": "shear (concrete)" if shear_use > bend else "bending (concrete)",
            "reinforcement": f"{text}, stirrups {links}", "steel": bars["top"]["area"] + bars["bottom"]["area"],
            "shear_utilisation": shear_use}


def _curve(b: float, h: float, layers: list[tuple[float, float]], st: dict) -> tuple[np.ndarray, np.ndarray]:
    """The moments a section takes at each axial force (compression positive), sorted by the force."""
    x = h * np.concatenate([np.geomspace(0.02, 1.0, 30), np.linspace(1.05, 6.0, 20)])
    a = np.minimum(st["depth"] * x, h)
    raw = st["block"] if st["code"] == "en" else st["fcd"]
    N, M = raw * b * a, raw * b * a * (h - a) / 2
    fy = st["fyd"] if st["code"] == "en" else st["fy"] * 1000
    total = 0.0
    for depth, area in layers:
        stress = np.clip(st["ecu"] * (x - depth) / x * STEEL_E, -fy, fy)
        N, M = N + stress * area, M + stress * area * (h / 2 - depth)
        total += area
    if st["code"] == "aci":
        far = max(d for d, _a in layers)
        strain = st["ecu"] * (far - x) / x
        lo, hi = st["phi"]["compression"], st["phi"]["bending"]
        phi = np.clip(lo + (hi - lo) * (strain - 0.002) / 0.003, lo, hi)
        N, M = np.minimum(N * phi, 0.8 * lo * (raw * (b * h - total) + fy * total)), M * phi
        tension = -hi * fy * total
    else:
        tension = -fy * total
    N, M = np.concatenate([[tension], N]), np.concatenate([[0.0], np.maximum(M, 0.0)])
    order = np.argsort(N, kind="stable")
    return N[order], M[order]


def _layers(h: float, n: int, size: float, st: dict) -> list[tuple[float, float]]:
    """n = 4 + 4k bars round a section, as layers across its depth."""
    k = (n - 4) // 4
    edge = st["cover"] + 0.008 + size / 2000
    area = bar_area(size)
    return [(edge, (2 + k) * area), (h - edge, (2 + k) * area)] + [(edge + (h - 2 * edge) * (i + 1) / (k + 1), 2 * area) for i in range(k)]


def _both_ways(N, My, Mz, b, h, make, st) -> np.ndarray:
    Ny, Ry = _curve(b, h, make(h), st)
    Nz, Rz = _curve(h, b, make(b), st)
    top = min(Ny[-1], Nz[-1])
    u = np.maximum(N / top, N / min(Ny[0], Nz[0]))
    ry, rz = (np.maximum(np.interp(N, n, m, left=0, right=0), 1e-6) for n, m in ((Ny, Ry), (Nz, Rz)))
    a = np.interp(N / top, (0.1, 0.7, 1.0), (1.0, 1.5, 2.0))
    with np.errstate(over="ignore"):
        bend = (np.minimum(My / ry, 1e3) ** a + np.minimum(Mz / rz, 1e3) ** a) ** (1 / a)
    return np.where(np.abs(u) >= 1, np.maximum(u, 1.0), np.maximum(bend, u))


def second_order(N, M, b: float, h: float, length: float, st: dict) -> np.ndarray:
    """The moment with the column's own second-order effect, and the least eccentricity (h: the depth in this direction)."""
    N = np.maximum(N, 0.0)
    r = h / math.sqrt(12)
    if st["code"] == "en":
        n = N / (b * h * st["fcd"])
        slender = length / r > 10.8 / np.sqrt(np.maximum(n, 1e-6))
        d = 0.9 * h
        kr = np.clip((1.05 - n) / (1.05 - 0.4), 0.0, 1.0)
        e2 = length ** 2 / 10 * kr * (st["fyd"] / STEEL_E) / (0.45 * d)
        return np.maximum(M + N * length / 400 + np.where(slender, N * e2, 0.0), N * max(h / 30, 0.02))
    M = np.maximum(M, N * (0.015 + 0.03 * h))
    if length / r <= 22:
        return M
    ei = 0.4 * 4700 * math.sqrt(st["fc"]) * 1000 * b * h ** 3 / 12 / 1.6
    room = 1 - N / (0.75 * math.pi ** 2 * ei / length ** 2)
    return M * np.where(room > 0.05, 1 / np.maximum(room, 0.05), 20.0)


def column(b: float, h: float, length: float, N, My, Mz, V: float, st: dict) -> dict:
    """Design a column for sets of N (compression positive), My (across h) and Mz (across b) that act together."""
    N, My, Mz = (np.asarray(v, float).ravel() for v in (N, My, Mz))
    My, Mz = second_order(N, np.abs(My), b, h, length, st), second_order(N, np.abs(Mz), h, b, length, st)
    keep = np.unique(np.round(np.column_stack([N, My, Mz]), 2), axis=0)
    N, My, Mz = keep.T
    area = b * h
    least = max(st["min_column"] * area, 0.1 * float(max(N.max(), 0.0)) / st["fyd"] if st["code"] == "en" else 0.0)
    options = sorted(((n * bar_area(s), n, s) for s in st["sizes"] if s >= 12 for n in (4, 8, 12, 16, 20)
                      if min(b, h) - 2 * (st["cover"] + 0.008) >= (2 + (n - 4) // 4) * s / 1000 + (1 + (n - 4) // 4) * max(0.04, s / 1000)))
    options = [o for o in options if o[0] <= RATIOS * area] or options[:1] or [(4 * bar_area(12), 4, 12)]
    chosen, found = options[-1], False
    for option in (o for o in options if o[0] >= least * 0.999):
        use = _both_ways(N, My, Mz, b, h, lambda depth, o=option: _layers(depth, o[1], o[2], st), st)
        if use.max() <= 1.0:
            chosen, found = option, True
            break
    most = options[-1]
    heavy = float(_both_ways(N, My, Mz, b, h, lambda depth: _layers(depth, most[1], most[2], st), st).max())
    d = 0.9 * max(b, h)
    stirrup, shear_use, largest = shear(V, min(b, h), d, chosen[0] / 2, st)
    largest = min(largest, (20 if st["code"] == "en" else 16) * chosen[2] / 1000, min(b, h), 0.4)
    links = pick_stirrups(max(stirrup, 1e-6), largest, b, st)
    use = max(heavy if found else max(heavy, 1.001), shear_use)
    return {"utilisation": use, "governing": "shear (concrete)" if shear_use >= heavy else "N + M (concrete)",
            "reinforcement": f"{chosen[1]} Ø{chosen[2]}, ties {links}" if found else "the section is too small", "steel": chosen[0],
            "shear_utilisation": shear_use}


def member(m, F: dict, up: bool, settings: dict) -> dict | None:
    """Design a frame member: F holds N, Vy, Vz, My, Mz (combinations, stations); `up`: its local z is upwards.
    None when the section is not a rectangle or a circle."""
    sec = m.section
    if sec["kind"] not in ("rectangle", "circle", "estimated"):
        return None
    b, h = float(sec["b"]), float(sec["h"])
    if sec["kind"] == "circle":
        b = h = math.sqrt(sec["A"])
    if min(b, h) < 0.08:
        return None
    st = strengths(settings, m.material_name)
    N = -F["N"]
    V = float(np.hypot(F["Vy"], F["Vz"]).max())
    if m.kind != "beam" or float(N.max()) > 0.1 * b * h * st["fcd"]:
        return {**column(b, h, m.length, N, F["My"], F["Mz"], V, st), "fc": st["fc"]}
    plus, minus = max(0.0, float(F["My"].max())), max(0.0, float(-F["My"].min()))  # positive: tension on +z
    top, bottom = (plus, minus) if up else (minus, plus)
    return {**beam(b, h, top, bottom, float(np.abs(F["Mz"]).max()), V, float(max(0.0, F["N"].max())), st), "fc": st["fc"]}


def wall(length: float, thickness: float, height: float, N, M, V, material: dict, category: str, name: str, settings: dict) -> dict:
    """A pier with sets of N (compression positive), M in its plane and V."""
    N, M, V = (np.asarray(v, float).ravel() for v in (N, np.abs(M), np.abs(V)))
    e = 0.02 + height / 400
    slender = max(0.05, min(1.14 * (1 - 2 * e / thickness) - 0.02 * height / thickness, 1 - 2 * e / thickness))
    if category != "concrete":
        f = float(material["f"]) / float(material.get("gamma", 1.0) or 1.0)
        press = np.maximum(N, 1e-3)
        lean = M / press  # off centre along the wall
        turn = lean / (length / 2)
        long = np.maximum(length - 2 * lean, 0.02 * length)
        crush = press / (long * thickness * f * slender)
        slide = V / (long * thickness * (float(settings["masonry_shear"]) + 0.4 * press / (long * thickness)))
        checks = {"overturning (needs reinforcement)": float(np.where(M > 1e-3, turn, 0).max()), "compression": float(crush.max()),
                  "shear": float(slide.max())}
        worst = max(checks, key=checks.get)
        return {"utilisation": checks[worst], "governing": worst, "reinforcement": ""}
    st = strengths(settings, name)
    d = 0.8 * length
    horizontal, shear_use, _s = shear(float(V.max()), thickness, d, 0.0025 * length * thickness, st)
    out_of_plane = float(np.maximum(N, 0).max()) / (length * thickness * st["block"] * slender)

    def use(ratio):
        depths = (np.arange(20) + 0.5) / 20 * length
        n, m = _curve(thickness, length, [(float(x), ratio * length * thickness / 20) for x in depths], st)
        cap = np.maximum(np.interp(N, n, m, left=0, right=0), 1e-6)
        return float(np.where((N > n[-1]) | (N < n[0]), 2.0, np.minimum(M / cap, 1e3)).max())

    ratios = (0.0025, 0.004, 0.006, 0.01, 0.015, 0.02, 0.03, RATIOS)
    ratio = next((r for r in ratios if use(r) <= 1.0), None)
    heavy = max(use(RATIOS), out_of_plane)
    vertical = pick_mesh((ratio or RATIOS) * thickness / 2, st)
    across = pick_mesh(max(horizontal, 0.0025 * thickness) / 2, st)
    total = max(heavy if ratio else max(heavy, 1.001), shear_use)
    return {"utilisation": total, "governing": "shear" if shear_use >= heavy else "N + M", "steel_ratio": ratio or RATIOS,
            "reinforcement": f"each face: vertical {vertical['text']}, horizontal {across['text']}" if ratio else "the wall is too thin"}


def punching(V: float, side_a: float, side_b: float, d: float, ratio: float, st: dict) -> float:
    """Utilisation of a slab or footing round a column, without shear reinforcement."""
    if st["code"] == "en":
        k = min(2.0, 1 + math.sqrt(0.2 / d))
        v = max(0.18 / st["gamma_c"] * k * (100 * min(ratio, 0.02) * st["fc"]) ** (1 / 3), 0.035 * k ** 1.5 * math.sqrt(st["fc"])) * 1000
        return 1.15 * V / ((2 * (side_a + side_b) + 4 * math.pi * d) * d * v)
    v = st["phi"]["shear"] * 0.33 * math.sqrt(st["fc"]) * 1000
    return 1.1 * V / ((2 * (side_a + side_b) + 4 * d) * d * v)


def slab(load: float, reach: float, thickness: float, name: str, settings: dict, columns: list[tuple[float, float, float]]) -> dict:
    """A slab with an ultimate load (kN/m2) whose farthest point is `reach` from a support; columns: [(kN, side, side)]."""
    st = strengths(settings, name)
    d = max(thickness - st["cover"] - 0.006, 0.6 * thickness)
    M = load * reach ** 2 / 2  # a span of twice the reach, or a cantilever of the reach
    steel, _back, _u = bending(M, 1.0, d, thickness - d, st, thickness)
    limit = st["depth"] * st["xlim"] * d
    bend = M / (st["block"] * limit * (d - limit / 2))
    least = st["min_bending"] * d if st["code"] == "en" else 0.0018 * thickness
    mesh = pick_mesh(max(steel, least), st, min(2 * thickness, 0.3))
    checks = {"bending": bend, "span / depth": 2 * reach / d / 35.0}
    if columns:
        checks["punching at a column"] = max(punching(v, a, b, d, max(steel, least) / d, st) for v, a, b in columns)
    worst = max(checks, key=checks.get)
    return {"moment": round(M, 2), "utilisation": round(checks[worst], 3), "governing": worst,
            "reinforcement": f"{mesh['text']} both ways, bottom and over the supports"}
