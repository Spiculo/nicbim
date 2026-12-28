# SPDX-License-Identifier: GPL-3.0-or-later
"""Natural ventilation of each room through its openings (D397, D406): an estimate for early design.

A window, an outside door or an opening bay of a curtain wall belongs to the room on one side of it when the other side
is outdoors. After BS 5925 / CIBSE AM10:

* one facade: the larger of wind, Q = 0.025 A U, and buoyancy, Q = Cd A/3 sqrt(g H dT / T);
* wind through the building: each opening passes Q = Cd A sqrt(2 dp / rho). The pressure in each room is the one that
  balances its air, with the doors between rooms open in part. For one room with two facades this is
  Q = Cd Aw U sqrt(dCp), with 1/Aw^2 = 1/A1^2 + 1/A2^2.

Walls and masses in front of an opening shelter it. The result is compared with the fresh air the room needs (the HVAC
settings' method) and the openable area with a minimum fraction of the floor. It is not a flow simulation.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import engsettings, hvac, mepcalc
from . import structanalysis as SA

REACH = (0.15, 0.3, 0.45, 0.6, 0.8)  # m from the window's plane: where a room is looked for on each side
KELVIN = 293.0
RHO = 1.2  # kg/m3


def _fixed(window) -> bool:
    """Whether every panel of the window is fixed (no panel data: it opens)."""
    kinds = []
    for e in (window, ifcopenshell.util.element.get_type(window)):
        sets = [rel.RelatingPropertyDefinition for rel in getattr(e, "IsDefinedBy", None) or ()
                if rel.is_a("IfcRelDefinesByProperties")] + list(getattr(e, "HasPropertySets", None) or ())
        kinds += [d.OperationType for d in sets if d.is_a("IfcWindowPanelProperties")]
    return bool(kinds) and all(k == "FIXEDCASEMENT" for k in kinds)


def _glazed(door) -> bool:
    """Whether an outside door opens like a window: it slides or folds, or it is mostly glass."""
    for e in (door, ifcopenshell.util.element.get_type(door)):
        if e is None:
            continue
        if any(w in str(getattr(e, "OperationType", None) or "") for w in ("SLIDING", "FOLDING")):
            return True
        common = ifcopenshell.util.element.get_pset(e, "Pset_DoorCommon") or {}
        glass = common.get("GlazingAreaFraction") or common.get("GlazingAreaFration")  # IFC2X3 spells it so
        if isinstance(glass, (int, float)) and glass >= (30 if glass > 1 else 0.3):
            return True
    return False


def _obstacles(s: float) -> list:
    """[(a, b, top)]: the walls of the model and the outlines of its masses, which shelter from the wind."""
    out = []
    for wall in B._model.by_type("IfcWall"):
        line = SA._wall_line(wall)
        if line is not None:
            out.append((line[0], line[1], line[3]))
    for wall in B._model.by_type("IfcCurtainWall"):
        values = ifcopenshell.util.element.get_pset(wall, A.CURTAIN_PSET)
        if values:
            p1, p2, base = A._curtain_frame(wall, values)
            out.append((np.array(p1, float), np.array(p2, float), base + float(values.get("Height") or 0.0)))
    for mass in B._model.by_type("IfcBuildingElementProxy"):  # neighbouring buildings drawn as masses
        o = SA._slab_outline(mass)
        if o is not None and o[2] - o[1] >= 2.0 and SA._polygon_area(o[0]) >= 10.0:
            out += [(o[0][i], o[0][(i + 1) % len(o[0])], o[2]) for i in range(len(o[0]))]
    return out


def shelter(centre, outward, obstacles: list) -> float:
    """The part of the wind speed that reaches an opening. What stands in front, h over the opening and at a distance d,
    takes nothing over 6 h (the reach of EN 1991-1-4 A.5) and 70 % at h or nearer."""
    start = np.asarray(centre[:2], float)
    along = np.asarray(outward[:2], float) / np.linalg.norm(outward[:2])
    parts = []
    for angle in (-30.0, 0.0, 30.0):
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        ray = np.array([c * along[0] - s * along[1], s * along[0] + c * along[1]])
        best = 1.0
        for a, b, top in obstacles:
            h = float(top - centre[2])
            if h < 0.5:
                continue
            t, u = SA._crossing(start, start + ray, np.asarray(a, float), np.asarray(b, float))
            if t is not None and t > 0.8 and 0.0 <= u <= 1.0:
                best = min(best, 0.3 + 0.7 * min(max((t / h - 1) / 5, 0.0), 1.0))
        parts.append(best)
    return sum(parts) / 3


def _openings(spaces: list, cfg: dict) -> tuple[dict, list]:
    """({space id: [(openable area, height, outward direction, part of the wind)]}, [(space id, space id, area)] of the ways
    between rooms)."""
    s = SA._scale()
    outside: dict = {}
    inside: list = []
    obstacles = _obstacles(s)

    def room_at(p):
        for space, (poly, z0, z1, _t) in spaces:
            if z0 - 0.05 <= p[2] <= z1 + 0.05 and SA._inside(p[None, :2], poly)[0]:
                return space
        return None

    def place(centre, normal, h, area, external, between=None):
        sides = [next((r for d in REACH if (r := room_at(centre + sign * d * normal)) is not None), None) for sign in (1, -1)]
        if sides[0] is not None and sides[1] is not None:
            if between and sides[0] != sides[1]:
                inside.append((sides[0].id(), sides[1].id(), between))
            return
        if (sides[0] is None and sides[1] is None) or not external:
            return
        room, outward = (sides[0], -normal) if sides[0] is not None else (sides[1], normal)
        outside.setdefault(room.id(), []).append((area, h, outward, shelter(centre, outward, obstacles) * cfg["natural_shelter"]))

    for e in [*B._model.by_type("IfcWindow"), *B._model.by_type("IfcDoor")]:
        w, h = float(e.OverallWidth or 0.0) * s, float(e.OverallHeight or 0.0) * s
        if w * h <= 0:
            continue
        info = A._opening_info(e)
        common = (ifcopenshell.util.element.get_pset(info[1], "Pset_WallCommon") or {}) if info is not None else {}
        m = np.array(ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement), float)
        centre = m[:3, 3] * s + m[:3, 0] * w / 2 + m[:3, 2] * h / 2
        normal = m[:3, 1] / np.linalg.norm(m[:3, 1])
        door = e.is_a("IfcDoor")
        part = (0.0 if _fixed(e) else cfg["natural_openable"]) if not door or _glazed(e) else cfg["natural_doors"]
        place(centre, normal, h, w * h * part, common.get("IsExternal") is not False, w * h * cfg["natural_inside_doors"] if door else None)
    for opening in B._model.by_type("IfcOpeningElement"):  # nothing fills it: always open
        if getattr(opening, "HasFillings", None) or not getattr(opening, "VoidsElements", None):
            continue
        wall = opening.VoidsElements[0].RelatingBuildingElement
        line = SA._wall_line(wall) if wall.is_a("IfcWall") else None
        shape = SA._slab_outline(opening) if line is not None else None
        if shape is None:
            continue
        d = (line[1] - line[0]) / np.linalg.norm(line[1] - line[0])
        t = (shape[0] - line[0]) @ d
        middle, z0, z1 = line[0] + d * (t.min() + t.max()) / 2, max(shape[1], line[4]), min(shape[2], line[3])
        area = float(t.max() - t.min()) * max(z1 - z0, 0.0)
        if area > 0.01:
            place(np.array([*middle, (z0 + z1) / 2]), np.array([-d[1], d[0], 0.0]), z1 - z0, area, True, area)
    for wall in B._model.by_type("IfcCurtainWall"):
        data = json.loads(A.curtain_wall_info(wall.GlobalId))
        if not data.get("axis"):
            continue
        x1, y1, x2, y2 = data["axis"]
        length = math.dist((x1, y1), (x2, y2))
        d = np.array([(x2 - x1) / length, (y2 - y1) / length])
        base, top = data["base"], data["base"] + float(data["height"])
        for panel in data["panels"]:
            if panel["kind"] not in ("vent", "open"):
                continue
            width, middle = panel["to"] - panel["from"], np.array([x1, y1]) + d * (panel["from"] + panel["to"]) / 2
            for z0, z1 in sorted({(round(o[1], 2), round(o[2], 2)) for _s, o in spaces}):  # each storey it passes
                lo, hi = max(base, z0), min(top, z1)
                if hi - lo > 0.3:
                    h = min(cfg["natural_vent_height"], hi - lo) if panel["kind"] == "vent" else hi - lo
                    place(np.array([*middle, (lo + hi) / 2]), np.array([-d[1], d[0], 0.0]), h, width * h, True)
    return outside, inside


def _facades(openings: list) -> list:
    """The directions the openings look to, over 45 degrees apart."""
    out: list = []
    for o in openings:
        if not any(float(np.dot(f, o[2])) > math.cos(math.radians(45)) for f in out):
            out.append(o[2])
    return out


def through_flow(outside: dict, inside: list, cfg: dict) -> dict:
    """{room: L/s} that wind pushes through the rooms and the doors between them: the air balance of every room, for the
    wind on each facade in turn; the largest counts. The facade the wind is on has the pressure difference `natural_dcp`."""
    openings = [(room, *o) for room, some in outside.items() for o in some if o[0] > 0]
    rooms = sorted({o[0] for o in openings} | {r for a, b, area in inside if area > 0 for r in (a, b)})
    best = {r: 0.0 for r in rooms}
    if not openings:
        return best
    index = {r: i for i, r in enumerate(rooms)}
    factor = cfg["natural_discharge"] * math.sqrt(2 / RHO)
    ways = [(index[a], index[b], factor * area) for a, b, area in inside if area > 0]
    for wind in _facades([o[1:] for o in openings]):
        outs = [(index[r], factor * area, cfg["natural_dcp"] * 0.5 * RHO * (cfg["natural_wind"] * part) ** 2
                 if float(np.dot(wind, n)) > math.cos(math.radians(45)) else 0.0) for r, area, _h, n, part in openings]
        p = np.zeros(len(rooms))

        def flow(c, dp):
            soft = (dp * dp + 1e-8) ** 0.25
            return c * dp / soft, c * (1 / soft - 0.5 * dp * dp / soft ** 5)

        for _ in range(200):
            rest, J = np.zeros(len(rooms)), np.eye(len(rooms)) * 1e-9
            for i, c, po in outs:
                q, g = flow(c, po - p[i])
                rest[i] += q
                J[i, i] += g
            for i, j, c in ways:
                q, g = flow(c, p[i] - p[j])
                rest[i] -= q
                rest[j] += q
                J[i, i] += g
                J[j, j] += g
                J[i, j] -= g
                J[j, i] -= g
            if np.abs(rest).max() < 1e-7:
                break
            p = p + 0.7 * np.linalg.solve(J, rest)
        into = np.zeros(len(rooms))
        for i, c, po in outs:
            into[i] += max(0.0, flow(c, po - p[i])[0])
        for i, j, c in ways:
            q = flow(c, p[i] - p[j])[0]
            into[j if q > 0 else i] += abs(q)
        for r, i in index.items():
            best[r] = max(best[r], float(into[i]) * 1000.0)
    return best


def one_side_flow(openings: list, cfg: dict) -> float:
    """L/s through openings of one facade: the larger of wind and buoyancy."""
    openings = [o for o in openings if o[0] > 0]
    if not openings:
        return 0.0
    total, height = sum(o[0] for o in openings), max(o[1] for o in openings)
    wind = 0.025 * sum(o[0] * o[3] for o in openings) * cfg["natural_wind"]
    stack = cfg["natural_discharge"] * total / 3 * math.sqrt(9.81 * height * cfg["natural_delta_t"] / KELVIN)
    return max(wind, stack) * 1000.0


def natural_ventilation(_apply=False) -> str:
    """Each room's openable area, estimated air flow and air changes, against what it needs. Reads only."""
    if B._model is None:
        return A._fail("no model open")
    cfg = engsettings.get("hvac_settings")
    spaces = [(space, outline) for space in B._model.by_type("IfcSpace")
              if (outline := SA._slab_outline(space)) is not None]
    if not spaces:
        return A._fail("there are no rooms: place rooms first")
    outside, inside = _openings(spaces, cfg)
    through = through_flow(outside, inside, cfg)
    rows = []
    for space, _outline in spaces:
        area, volume = mepcalc.room_area_volume(space)
        found = outside.get(space.id(), [])
        alone, passing = one_side_flow(found, cfg), through.get(space.id(), 0.0)
        flow = max(alone, passing)
        opening = sum(o[0] for o in found)
        sides = len(_facades([o for o in found if o[0] > 0]))
        mode = "cross" if sides > 1 else "through rooms" if passing > max(alone, 0.05) else "single" if sides else "none"
        need = hvac._room_flow(space, cfg)
        ratio = opening / area if area else 0.0
        status = ("no opening window" if mode == "none" else "low airflow" if flow < need else "air from other rooms" if not sides
                  else "small openings" if ratio < cfg["natural_min_ratio"] else "ok")
        rows.append({"guid": space.GlobalId, "name": " ".join(x for x in (space.Name, space.LongName) if x) or "Room",
                     "area": round(area, 2), "windows": len(found), "openable": round(opening, 2), "ratio": round(ratio, 4),
                     "mode": mode, "flow": round(flow, 1), "required": round(need, 1),
                     "shelter": round(min((o[3] for o in found), default=1.0), 2),
                     "ach": round(flow * 3.6 / volume, 2) if volume else 0.0, "status": status})
    good = sum(r["status"] == "ok" for r in rows)
    return B._dump({"ok": True, "rooms": rows, "count": len(rows), "good": good, "warnings": [],
                    "method": "Envelope flow formulas for one facade, and the air balance of the rooms for wind through them "
                              "(BS 5925, CIBSE AM10)",
                    "assumptions": [
                        f"Wind {cfg['natural_wind']:g} m/s at the openings; inside {cfg['natural_delta_t']:g} K warmer than outside",
                        f"{cfg['natural_openable'] * 100:g} % of each window and of each glazed or sliding outside door opens; fixed windows do not",
                        f"{cfg['natural_doors'] * 100:g} % of the other outside doors and {cfg['natural_inside_doors'] * 100:g} % of the inside doors is open",
                        f"Curtain walls: the bays that open, {cfg['natural_vent_height']:g} m high",
                        "Walls and masses in front of an opening slow the wind, up to 6 times their height away"
                        + (f"; {cfg['natural_shelter'] * 100:g} % of the wind passes the buildings that are not in the model" if cfg["natural_shelter"] < 1 else ""),
                        f"Openable area at least {cfg['natural_min_ratio'] * 100:g} % of the floor",
                        "Flow is for the wind direction that suits each room; air that rises through stairs is not included",
                        "Design aid: not a flow simulation"]})
