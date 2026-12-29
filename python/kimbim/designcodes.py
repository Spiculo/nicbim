# SPDX-License-Identifier: GPL-3.0-or-later
"""Wind and earthquake after the project's design code (D402, D403): EN 1991-1-4 and EN 1998-1, ASCE 7, or CIRSOC 102
and INPRES-CIRSOC 103. Only formulas: the loads are put on the model by windload and seismic."""
from __future__ import annotations

import math

TERRAINS = {"0": (0.003, 1.0), "I": (0.01, 1.0), "II": (0.05, 2.0), "III": (0.3, 5.0), "IV": (1.0, 10.0)}  # z0, zmin (m)
AIR_DENSITY = 1.25
# ASCE 7-16 table 26.11-1: alpha, zg, a-bar, b-bar, c, l, e-bar, z min (m)
EXPOSURES = {"B": (7.0, 365.76, 1 / 4, 0.45, 0.30, 97.54, 1 / 3, 9.14), "C": (9.5, 274.32, 1 / 6.5, 0.65, 0.20, 152.4, 1 / 5, 4.57),
             "D": (11.5, 213.36, 1 / 9, 0.80, 0.15, 198.12, 1 / 8, 2.13)}
EXPOSURE_OF = {"0": "D", "I": "D", "II": "C", "III": "B", "IV": "B"}
DIRECTIONALITY = 0.85
NAMES = {"eurocode": "Eurocodes", "aci": "ACI 318 and ASCE 7", "cirsoc": "CIRSOC 101, 102 and 201, INPRES-CIRSOC 103"}


# ---------------------------------------------------------------- wind

def orography(settings: dict, z: float) -> float:
    """How much a hill speeds up the wind at height z: EN 1991-1-4 A.3, or the root of the ASCE 7 factor Kzt. The wind
    may come from any side: the worse of the building before and after the top of the slope."""
    shape, H, length, x = (settings["hill_shape"], *(float(settings[k]) for k in ("hill_height", "hill_length", "hill_distance")))
    if shape == "none" or H <= 0 or length <= 0:
        return 1.0
    if settings["design_code"] != "eurocode":
        exposure = "BCD".index(EXPOSURE_OF[settings["wind_terrain"]])
        k1, gamma, mu = {"ridge": ((1.30, 1.45, 1.55), 3.0, 1.5), "escarpment": ((0.75, 0.85, 0.95), 2.5, 4.0),
                         "hill": ((0.95, 1.05, 1.15), 4.0, 1.5)}[shape]
        half = length / 2  # Lh is measured to half the height
        slope = H / half
        if slope < 0.2:
            return 1.0
        if slope > 0.5:
            slope, half = 0.5, 2 * H
        return 1 + k1[exposure] * slope * max(0.0, 1 - x / (mu * half)) * math.exp(-gamma * max(z, 0.0) / half)
    slope = H / length
    if slope < 0.05:
        return 1.0
    Le = length if slope < 0.3 else H / 0.3
    r = min(max(z, 0.0) / Le, 2.0)
    a = 0.1552 * r ** 4 - 0.8575 * r ** 3 + 1.8133 * r ** 2 - 1.9115 * r + 1.0124
    before = a * math.exp(-(0.3542 * r ** 2 - 1.0577 * r + 2.6456) * x / length) if x / length <= 1.5 else 0.0
    after = 0.0
    if shape == "escarpment":
        g = math.log10(max(r, 0.1))
        if x / Le <= 3.5:
            la, lb, lc = (-1.3420 * g ** 3 - 0.8222 * g ** 2 + 0.4609 * g - 0.0791, -1.0196 * g ** 3 - 0.8910 * g ** 2 + 0.5343 * g - 0.1156,
                          0.8030 * g ** 3 + 0.4236 * g ** 2 - 0.5738 * g + 0.1606)
            far = lambda t: la * math.log10(t) ** 2 + lb * math.log10(t) + lc  # noqa: E731
            t = x / Le
            after = far(t) if t >= 0.1 else a + (far(0.1) - a) * t / 0.1
    elif x / length <= 2.0:
        after = a * math.exp((-0.3056 * r ** 2 + 1.0212 * r - 1.7637) * x / length)
    s = max(before, after, 0.0)
    return 1 + (2 * s * slope if slope < 0.3 else 0.6 * s)


def peak_pressure(speed: float, terrain: str, height: float, hill: float = 1.0) -> float:
    """Peak velocity pressure qp(z) in kN/m2 (EN 1991-1-4 §4.3-4.5, season and direction factors 1)."""
    z0, zmin = TERRAINS[terrain]
    z = min(max(height, zmin), 200.0)
    roughness = 0.19 * (z0 / 0.05) ** 0.07 * math.log(z / z0)
    turbulence = 1.0 / (hill * math.log(z / z0))
    return (1 + 7 * turbulence) * 0.5 * AIR_DENSITY * (roughness * hill * speed) ** 2 / 1000.0


def velocity_pressure(speed: float, terrain: str, height: float, hill: float = 1.0) -> float:
    """qz in kN/m2 (ASCE 7 §26.10, CIRSOC 102), with the directionality factor."""
    alpha, zg = EXPOSURES[EXPOSURE_OF[terrain]][:2]
    z = min(max(height, 4.57), zg)
    return 0.613 * 2.01 * (z / zg) ** (2 / alpha) * hill ** 2 * DIRECTIONALITY * speed ** 2 / 1000.0


def level_pressure(settings: dict, z: float, height: float, width: float) -> float:
    """The pressure on the front and the suction behind a facade strip whose top is at z (kN/m2), without gust factor."""
    speed, terrain, force = float(settings["wind_speed"]), settings["wind_terrain"], float(settings["wind_coefficient"])
    if settings["design_code"] == "eurocode":
        at = height if height <= width else max(z, min(width, height))
        return force * peak_pressure(speed, terrain, at, orography(settings, at))
    top = velocity_pressure(speed, terrain, height, orography(settings, height))
    here = velocity_pressure(speed, terrain, z, orography(settings, z))
    return force * (0.8 * here + 0.5 * top) / 1.3


def gust_factor(settings: dict, height: float, width: float, depth: float, frequency: float) -> float:
    """What gusts add on a building that moves with them: EN 1991-1-4 annex B (cs cd), or Gf of ASCE 7 §26.11."""
    speed, damping = float(settings["wind_speed"]), float(settings["wind_damping"])
    stiff = float(settings["wind_gust"])

    def aero(eta):
        return 1.0 if eta <= 1e-6 else 1 / eta - (1 - math.exp(-2 * eta)) / (2 * eta * eta)

    if settings["design_code"] == "eurocode":
        if height < 15.0 or frequency <= 0:
            return stiff
        z0, zmin = TERRAINS[settings["wind_terrain"]]
        z = max(0.6 * height, zmin)
        hill = orography(settings, z)
        vm = 0.19 * (z0 / 0.05) ** 0.07 * math.log(z / z0) * hill * speed
        iv = 1 / (hill * math.log(z / z0))
        L = 300 * (min(z, 200.0) / 200.0) ** (0.67 + 0.05 * math.log(z0))
        f = frequency * L / vm
        b2 = 1 / (1 + 0.9 * ((width + height) / L) ** 0.63)
        spectrum = 6.8 * f / (1 + 10.2 * f) ** (5 / 3)
        r2 = math.pi ** 2 / (2 * 2 * math.pi * damping) * spectrum * aero(4.6 * height / L * f) * aero(4.6 * width / L * f)
        ups = max(0.08, frequency * math.sqrt(r2 / (b2 + r2)))
        root = math.sqrt(2 * math.log(ups * 600))
        kp = max(3.0, root + 0.6 / root)
        return stiff * max(0.85, (1 + 2 * kp * iv * math.sqrt(b2 + r2)) / (1 + 7 * iv))
    if frequency >= 1.0 or frequency <= 0:
        return stiff
    _a, _zg, abar, bbar, c, l, ebar, zmin = EXPOSURES[EXPOSURE_OF[settings["wind_terrain"]]]
    z = max(0.6 * height, zmin)
    iz = c * (10 / z) ** (1 / 6)
    L = l * (z / 10) ** ebar
    q2 = 1 / (1 + 0.63 * ((width + height) / L) ** 0.63)
    v = bbar * (z / 10) ** abar * speed
    n = frequency * L / v
    rn = 7.47 * n / (1 + 10.3 * n) ** (5 / 3)
    r2 = rn * aero(4.6 * frequency * height / v) * aero(4.6 * frequency * width / v) \
        * (0.53 + 0.47 * aero(15.4 * frequency * depth / v)) / damping
    root = math.sqrt(2 * math.log(3600 * frequency)) if 3600 * frequency > 1.7 else 1.0
    gr = root + 0.577 / root
    return stiff / 0.85 * 0.925 * (1 + 1.7 * iz * math.sqrt(3.4 ** 2 * q2 + gr * gr * r2)) / (1 + 1.7 * 3.4 * iz)


# ---------------------------------------------------------------- earthquake

EC8 = {"1": {"A": (1.0, 0.15, 0.4, 2.0), "B": (1.2, 0.15, 0.5, 2.0), "C": (1.15, 0.2, 0.6, 2.0), "D": (1.35, 0.2, 0.8, 2.0),
             "E": (1.4, 0.15, 0.5, 2.0)},
       "2": {"A": (1.0, 0.05, 0.25, 1.2), "B": (1.35, 0.05, 0.25, 1.2), "C": (1.5, 0.1, 0.25, 1.2), "D": (1.8, 0.1, 0.3, 1.2),
             "E": (1.6, 0.05, 0.25, 1.2)}}
# INPRES-CIRSOC 103 part I, tables 3.1 and 3.2: as -> T3 and (Ca, Cv) for the sites A-C, D and E. Na 1, Nv 1.2 (their least values)
INPRES = ((0.35, 13.0, ((0.37, 0.51 * 1.2), (0.40, 0.59 * 1.2), (0.36, 0.90 * 1.2))),
          (0.25, 8.0, ((0.29, 0.39 * 1.2), (0.32, 0.47 * 1.2), (0.35, 0.74 * 1.2))),
          (0.15, 5.0, ((0.18, 0.25), (0.22, 0.32), (0.30, 0.50))), (0.08, 3.0, ((0.09, 0.13), (0.12, 0.18), (0.19, 0.26))))


def seismic_active(settings: dict) -> bool:
    return float(settings["seismic_sds" if settings["design_code"] == "aci" else "seismic_ag"]) > 0


def _between(x: float, table) -> float:
    pairs = sorted(table)
    if x <= pairs[0][0]:
        return pairs[0][1]
    for (x0, y0), (x1, y1) in zip(pairs, pairs[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pairs[-1][1]


def seismic(settings: dict, height: float, storeys: int, model_period: float | None) -> dict:
    """{period, coefficient (base shear / weight), vertical (part of G to add and take), power (of the height in the
    distribution), top (part of the shear at the top)} in one direction."""
    code, R, importance = settings["design_code"], float(settings["seismic_factor"]), float(settings["seismic_importance"])
    formula = float(settings["seismic_ct"]) * max(height, 0.1) ** float(settings["seismic_ct_power"])
    T = model_period if settings["seismic_period"] == "model" and model_period else formula
    if code == "aci":
        sds, sd1 = float(settings["seismic_sds"]), float(settings["seismic_sd1"])
        T = min(T, formula * _between(sd1, ((0.1, 1.7), (0.15, 1.6), (0.2, 1.5), (0.3, 1.4))))
        c = sds * importance / R
        if sd1 > 0:
            c = min(c, sd1 * importance / (T * R))
        c = max(c, 0.044 * sds * importance, 0.01)
        return {"period": T, "coefficient": c, "vertical": 0.2 * sds, "power": _between(T, ((0.5, 1.0), (2.5, 2.0))), "top": 0.0}
    ag = float(settings["seismic_ag"])
    if code == "cirsoc":
        zone = min(INPRES, key=lambda row: abs(row[0] - ag))
        ca, cv = (v * ag / zone[0] for v in zone[2][{"D": 1, "E": 2}.get(settings["seismic_soil"], 0)])
        T = min(T, formula * _between(ag, ((0.08, 1.7), (0.15, 1.6), (0.25, 1.45), (0.35, 1.4))))
        t2 = cv / (2.5 * ca)
        sa = 2.5 * ca if T <= t2 else cv / T if T <= zone[1] else cv * zone[1] / T ** 2
        least = 0.8 * ag * 1.2 / R if zone[0] >= 0.25 else 0.11 * ca * importance
        return {"period": T, "coefficient": max(sa * importance / R, least), "vertical": ca / 2 * importance, "power": 1.0,
                "top": 0.1 if T > 2 * t2 else 0.0}
    S, tb, tc, td = EC8[settings["seismic_spectrum"]][settings["seismic_soil"]]
    a = ag * importance
    if T < tb:
        sd = a * S * (2 / 3 + T / tb * (2.5 / R - 2 / 3))
    elif T <= tc:
        sd = a * S * 2.5 / R
    else:
        sd = max(a * S * 2.5 / R * (tc / T if T <= td else tc * td / T ** 2), 0.2 * a)
    return {"period": T, "coefficient": sd * (0.85 if T <= 2 * tc and storeys > 2 else 1.0), "vertical": 0.0, "power": 1.0, "top": 0.0}
