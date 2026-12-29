# SPDX-License-Identifier: GPL-3.0-or-later
"""The building generator (D415): a room list and a plot in, options out, each one checked and priced.

floorplans.py makes the plans. Here they are put on the plot, inside its setbacks, height and coverage; built from normal
NicBim elements (walls, slabs, stairs, rooms, doors, windows, a roof); checked with the project's rules (D413) and priced
with its costs (D412). An option is built for real and rolled back, so what is said of it is what you get.

NicBim has no code limits: the brief and the project's rules have them. What the rules ask of a room by its name (area,
narrowest width, windows) and of the building goes into the search.

    building_defaults()                 what a brief starts with here: the plot, the types, the limits of the rules
    generate_buildings(brief_json)      the options
    create_building(brief_json, id)     one of them, as one undo step
"""
from __future__ import annotations

import json
import math

from . import app_bridge as B
from . import authoring as A
from . import floorplans as F

KINDS = ("house", "apartments")
ROOFS = ("flat", "gable", "hip")
MAX_OPTIONS = 12
ROOF = 0.25  # m, its thickness
DEFAULTS = {"kind": "house", "storeys": 1, "floor_height": 3.0, "per_floor": 2, "front": 0, "setback_front": 0.0,
            "setback_side": 0.0, "setback_back": 0.0, "window_distance": 0.0, "corridor": 1.0, "window_share": 12.0,
            "roof": "flat", "pitch": 25.0, "count": 6, "max_height": 0.0, "max_coverage": 0.0, "max_floor_ratio": 0.0}


class _Wrong(ValueError):
    """What is wrong in a brief, for the user."""


# ---------------------------------------------------------------- limits of the project's rules

def _active_rules() -> list[dict]:
    from . import rules

    return [r for r in rules._stored().values() if rules.is_active(r)]


def _lowest(found: dict, key: str, r: dict) -> None:
    if r["op"] in ("gte", "gt") and isinstance(r.get("value"), (int, float)):
        found[key] = max(found.get(key, 0.0), float(r["value"]))


def room_limits(name: str) -> dict:
    """What the rules ask of every room with this name: {area, side, height, ratio, window}. A rule with a condition on a
    size is left to the check of the option."""
    from . import rules

    out: dict = {}
    for r in _active_rules():
        if r["subject"] != "rooms":
            continue
        when = r.get("when", [])
        if any(c["field"].get("source") != "attribute" or c["field"].get("name") not in ("LongName", "Name") for c in when):
            continue
        if not all(rules._holds(name if c["field"]["name"] == "LongName" else "", c) for c in when):
            continue
        key = {("quantity", "area"): "area", ("quantity", "height"): "height", ("measure", "narrowest"): "side",
               ("measure", "window_ratio"): "ratio", ("measure", "opening_ratio"): "ratio", ("measure", "window_area"): "window",
               ("measure", "opening_area"): "window"}.get((r["field"].get("source"), r["field"].get("name")))
        if key:
            _lowest(out, key, r)
    return out


def building_limits() -> dict:
    """{max_height, max_coverage, max_floor_ratio, max_storeys, setback, stair_width, riser, railing} of the rules, where there are."""
    out: dict = {}
    names = {"building_height": "max_height", "coverage": "max_coverage", "floor_ratio": "max_floor_ratio", "storeys": "max_storeys"}
    for r in _active_rules():
        name, value = r["field"].get("name"), r.get("value")
        if r.get("when") or r["field"].get("source") != "measure" or not isinstance(value, (int, float)):
            continue
        if r["subject"] == "building" and name in names and r["op"] in ("lte", "lt"):
            out[names[name]] = min(out.get(names[name], math.inf), float(value))
        elif r["subject"] == "building" and name == "setback":
            _lowest(out, "setback", r)
        elif r["subject"] == "stairs" and name == "stair_width":
            _lowest(out, "stair_width", r)
        elif r["subject"] == "stairs" and name == "riser" and r["op"] in ("lte", "lt"):
            out["riser"] = min(out.get("riser", math.inf), float(value))
        elif r["subject"] == "railings" and name == "railing_height":
            _lowest(out, "railing", r)
    return out


# ---------------------------------------------------------------- the plot

def _plot(given) -> list[tuple[float, float]]:
    """The plot, counter-clockwise: given as points or {width, depth}, else the site's boundary."""
    from shapely.geometry import Polygon

    from . import parcels

    if isinstance(given, dict):
        w, d = float(given.get("width") or 0), float(given.get("depth") or 0)
        points = [(0.0, 0.0), (w, 0.0), (w, d), (0.0, d)] if w > 0 and d > 0 else []
    elif given:
        points = [(float(p[0]), float(p[1])) for p in given]
    else:
        points = [(p[0], p[1]) for p in json.loads(parcels.site_boundary()).get("points") or ()]
        if len(points) > 1 and math.dist(points[0], points[-1]) < 1e-6:
            points.pop()
    if len(points) < 3:
        raise _Wrong("the plot is missing: set a site boundary, or give its width and depth")
    shape = Polygon(points)
    if not shape.is_valid or shape.area < 1:
        raise _Wrong("the outline of the plot crosses itself or has no area")
    return points if shape.exterior.is_ccw else points[::-1]


class _Site:
    """Where a building can be: the plot less its setbacks, seen from the street side."""

    def __init__(self, points, front: int, setbacks: tuple, window_distance: float):
        import shapely
        from shapely import affinity
        from shapely.geometry import LineString, Polygon

        n = len(points)
        if not 0 <= front < n:
            raise _Wrong(f"the street side is a number from 0 to {n - 1}")
        p, q = points[front], points[(front + 1) % n]
        self.origin, self.angle = p, math.atan2(q[1] - p[1], q[0] - p[0])
        turned = affinity.rotate(affinity.translate(Polygon(points), -p[0], -p[1]), -self.angle, origin=(0, 0), use_radians=True)
        self.plot = turned
        ring = list(turned.exterior.coords)[:-1]
        blocked = []
        for i in range(n):
            (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % n]
            length = math.hypot(x1 - x0, y1 - y0)
            if length < 1e-6:
                continue
            along = (x1 - x0) / length  # 1: as the street, -1: the back
            setback = setbacks[0] if i == front or along > 0.7 else setbacks[2] if along < -0.7 else setbacks[1]
            if setback > 0:
                blocked.append(LineString([(x0, y0), (x1, y1)]).buffer(setback, cap_style="flat" if length > setback else "round"))
        free = turned.difference(shapely.union_all(blocked)) if blocked else turned
        self.free = max(getattr(free, "geoms", [free]), key=lambda g: g.area)
        if self.free.is_empty or self.free.area < 20:
            raise _Wrong("the setbacks leave no room for a building on this plot")
        self.window_distance = window_distance
        x0, y0, x1, y1 = self.free.bounds
        self.bounds, self.width, self.depth = (x0, y0, x1, y1), x1 - x0, y1 - y0
        self._found: dict = {}

    def place(self, w: float, d: float):
        """The place of a w x d building: (x, y), as near to the street and as centred as it can; or None."""
        key = round(w, 3), round(d, 3)
        if key not in self._found:
            self._found[key] = self._place(w, d)
        return self._found[key]

    def _place(self, w: float, d: float):
        from shapely.geometry import box

        x0, y0, x1, y1 = self.bounds
        if w > x1 - x0 + 1e-6 or d > y1 - y0 + 1e-6:
            return None
        free = self.free.buffer(1e-4)
        for j in range(int((y1 - y0 - d) / 0.25 + 1e-6) + 2):
            y = min(y0 + 0.25 * j, y1 - d)
            room = x1 - x0 - w
            tries = {round(room / 2 + s * k * 0.25, 4) for k in range(int(room / 0.5) + 2) for s in (1, -1)}
            for t in sorted((t for t in tries | {0.0, room} if -1e-9 <= t <= room + 1e-9), key=lambda t: (abs(t - room / 2), t)):
                if free.covers(box(x0 + t, y, x0 + t + w, y + d)):
                    return x0 + t, y
        return None

    def open_sides(self, x: float, y: float, w: float, d: float) -> dict:
        """The sides that can have windows: with nothing but the plot in front of them for the asked distance. The street
        side always can."""
        from shapely.geometry import box

        far, plot = max(self.window_distance, 0.05), self.plot.buffer(1e-4)
        return {"front": True, "back": plot.covers(box(x + 0.1, y + d, x + w - 0.1, y + d + far)),
                "left": plot.covers(box(x - far, y + 0.1, x, y + d - 0.1)),
                "right": plot.covers(box(x + w, y + 0.1, x + w + far, y + d - 0.1))}

    def world(self, x: float, y: float) -> tuple[float, float]:
        c, s = math.cos(self.angle), math.sin(self.angle)
        return self.origin[0] + x * c - y * s, self.origin[1] + x * s + y * c


# ---------------------------------------------------------------- the brief

def _types(kind: str) -> list[dict]:
    return [t for t in json.loads({"wall": A.wall_types, "slab": A.slab_types}[kind]())["types"] if t.get("thickness")]


def _chosen(types: list[dict], guid: str, outer: bool | None) -> dict:
    if guid:
        found = next((t for t in types if t["guid"] == guid or t["name"] == guid), None)
        if found is None:
            raise _Wrong(f"there is no type {guid}")
        return found
    if not types:
        raise _Wrong("the project has no wall or slab types with layers")
    if outer is None:
        return types[0]
    named = [t for t in types if "ext" in t["name"].casefold()]
    if outer:
        return named[0] if named else max(types, key=lambda t: t["thickness"])
    return min((t for t in types if t not in named), key=lambda t: (abs(t["thickness"] - 0.12), t["name"]), default=types[0])


def _brief(data: dict) -> dict:
    """The brief with its defaults, types, limits and the stair; the numbers that floorplans needs."""
    from . import stairs

    if not isinstance(data, dict):
        raise _Wrong("the brief is an object")
    unknown = set(data) - set(DEFAULTS) - {"rooms", "plot", "outer_type", "inner_type", "slab_type", "level", "names"}
    if unknown:
        raise _Wrong(f"unknown in the brief: {', '.join(sorted(unknown))}")
    b = {**DEFAULTS, **{k: v for k, v in data.items() if v is not None}}
    if b["kind"] not in KINDS or b["roof"] not in ROOFS:
        raise _Wrong(f"the kind is one of {', '.join(KINDS)} and the roof one of {', '.join(ROOFS)}")
    for k, low, high in (("storeys", 1, 10), ("per_floor", 1, 2), ("count", 1, MAX_OPTIONS), ("front", 0, 999)):
        b[k] = int(b[k])
        if not low <= b[k] <= high:
            raise _Wrong(f"{k} is from {low} to {high}")
    for k, v in DEFAULTS.items():
        if isinstance(v, float):
            b[k] = float(b[k])
            if not math.isfinite(b[k]) or b[k] < 0:
                raise _Wrong(f"{k} is a number, not less than 0")
    if not 2.2 <= b["floor_height"] <= 6 or not 0.7 <= b["corridor"] <= 3 or not 0 < b["pitch"] <= 60 or b["window_share"] > 60:
        raise _Wrong("the floor height is from 2.2 to 6 m, the corridor from 0.7 to 3 m, the pitch to 60 degrees and the windows to 60 %")
    if b["kind"] == "house" and b["storeys"] > 3:
        raise _Wrong("a house has 1 to 3 storeys")
    names = {"corridor": "Corridor", "landing": "Landing", "level": "Level", "roof": "Roof", **(data.get("names") or {})}
    rooms = []
    for r in b.get("rooms") or ():
        name, area, many = str(r.get("name") or "").strip(), float(r.get("area") or 0), int(r.get("count") or 1)
        if not name or not 0.5 <= area <= 300 or not 1 <= many <= F.MAX_ROOMS:
            raise _Wrong("each room has a name, an area from 0.5 to 300 m² and a count")
        for i in range(many):
            limits = room_limits(name)
            kind = r.get("kind") or F.kind_of(name)
            if kind not in F.SIDES:
                raise _Wrong(f"a room's kind is one of {', '.join(F.SIDES)}")
            rooms.append({"name": name if many == 1 else f"{name} {i + 1}", "area": max(area, limits.get("area", 0.0) * 1.02),
                          "kind": kind, "side": F.up(max(F.SIDES[kind], limits.get("side", 0.0) + 0.02)), "index": len(rooms)})
    if not 2 <= len(rooms) <= F.MAX_ROOMS:
        raise _Wrong(f"a dwelling has from 2 to {F.MAX_ROOMS} rooms, without corridors and stairs")
    if sum(r["kind"] == "living" for r in rooms) != 1:
        raise _Wrong("the room list needs one living room (for example \"Living room\" or \"Estar comedor\")")
    walls, slabs = _types("wall"), _types("slab")
    outer, inner = _chosen(walls, b.get("outer_type") or "", True), _chosen(walls, b.get("inner_type") or "", False)
    slab = _chosen(slabs, b.get("slab_type") or "", None)
    limits = building_limits()
    for k in ("max_height", "max_coverage", "max_floor_ratio"):
        own = b[k] or math.inf
        b[k] = min(own, limits.get(k, math.inf))
    if b["storeys"] > limits.get("max_storeys", math.inf):
        raise _Wrong(f"the rules of the project allow {limits['max_storeys']:g} storeys")
    setback = limits.get("setback", 0.0)
    site = _Site(_plot(b.get("plot")), b["front"], tuple(max(b[f"setback_{k}"], setback) for k in ("front", "side", "back")), b["window_distance"])
    # A U stair, up from the corridor and back to it.
    wide = max(0.9 if b["kind"] == "house" else 1.2, limits.get("stair_width", 0.0))
    riser = min(0.18, limits.get("riser", math.inf))
    n = math.ceil(b["floor_height"] / riser - 1e-6)
    n += n % 2  # two flights that end at the same line
    tread = 0.28
    stair = {"wide": wide, "railing": limits.get("railing", 0.0), "riser": b["floor_height"] / n, "tread": tread, "width": F.up(2 * wide + stairs.U_GAP + 0.04),
             "depth": F.up((n / 2 - 1) * tread + wide + 0.05)}
    corridor = F.up(max(b["corridor"], room_limits(names["corridor"]).get("side", 0.0) + 0.02))
    widths = (min(6.0, site.width), min(site.width, 30.0 if b["kind"] == "apartments" else 18.0))
    return {**b, "rooms": rooms, "names": names, "types": {"outer": outer, "inner": inner, "slab": slab}, "outer": outer["thickness"],
            "inner": inner["thickness"], "site": site, "stair": stair, "corridor": corridor,
            "widths": (widths, (min(6.0, site.depth), min(site.depth, 18.0))),
            "light": {r["name"]: {k: v / (100 if k == "ratio" else 1) for k, v in (("ratio", x.get("ratio", 0.0)), ("area", x.get("window", 0.0)))}
                      for r in rooms for x in [room_limits(r["name"])]},
            "window_share": b["window_share"] / 100}


def _rise(brief: dict, size: tuple[float, float]) -> float:
    """The height of the roof over the top floor's walls."""
    return ROOF if brief["roof"] == "flat" else math.tan(math.radians(brief["pitch"])) * min(size) / 2 + ROOF


def _designs(brief: dict) -> list[dict]:
    site: _Site = brief["site"]
    area = site.plot.area

    def fits(w: float, d: float, along: bool):
        x_size, y_size = (w, d) if along else (d, w)
        if 100 * w * d / area > brief["max_coverage"] + 1e-6 or 100 * w * d * brief["storeys"] / area > brief["max_floor_ratio"] + 1e-6:
            return None
        if brief["storeys"] * brief["floor_height"] + _rise(brief, (w, d)) > brief["max_height"] + 1e-6:
            return None
        if (at := site.place(x_size, y_size)) is None:
            return None
        return {"at": at, "open": site.open_sides(*at, x_size, y_size)}

    return F.search(brief, fits, brief["count"])


# ---------------------------------------------------------------- a design in the world

def _drawn(design: dict, brief: dict) -> list[dict]:
    """The floors in world metres: [{rooms, walls, openings, stair}]."""
    site: _Site = brief["site"]
    te = brief["outer"]
    x, y = design["place"]["at"]

    def world(p):
        u, v = p[0] + te, p[1] + te  # from the inner face to the outer one
        return site.world(x + u, y + v) if design["along"] else site.world(x + v, y + u)

    floors = []
    for n in range(brief["storeys"]):
        rooms = F.regions(design, n, brief)
        plan = F.walls(rooms)
        holes, _wrong = F.openings(rooms, plan, brief, design, n)
        out = {"rooms": [], "walls": [], "openings": holes, "stair": None}
        for r in rooms:
            q = max(r["rects"], key=lambda q: (q[2] - q[0]) * (q[3] - q[1])) if r["kind"] not in ("way", "core") else r["rects"][0]
            centre = ((q[0] + q[2]) / 2, (q[1] + q[3]) / 2)
            if r["kind"] == "core":  # beside the stair: its landing is no place for a label
                (u0, u1, v0, v1), low, high = r["stair"], q[1], q[3]
                centre = (centre[0], (v0 + (high if v1 < v0 else low)) / 2)
            out["rooms"].append({"name": r["name"], "kind": r["kind"], "unit": r["unit"], "asked": r["asked"], "area": round(r["area"], 2),
                                 "at": world(centre), "outline": [[world(c) for c in ((a, b), (c, b), (c, d), (a, d))] for a, b, c, d in r["rects"]]})
            if "stair" in r and brief["storeys"] > 1:
                u0, u1, v0, v1 = r["stair"]
                wide, gap = brief["stair"]["wide"], (u1 - u0) - 2 * brief["stair"]["wide"]
                start, second, ahead = (u0 + wide / 2 + 0.01, v0), (u1 - wide / 2 - 0.01, v0), (u0 + wide / 2 + 0.01, v1)
                out["stair"] = {"start": world(start), "side": world(second), "ahead": world(ahead), "wide": wide, "well": round(gap - 0.02, 4),
                                "outline": [world(p) for p in ((u0, v0), (u1, v0), (u1, v1), (u0, v1))]}
        for w in plan:
            out["walls"].append({"p": world(w["p"]), "q": world(w["q"]), "outer": w["outer"], "thickness": brief["outer" if w["outer"] else "inner"]})
        floors.append(out)
    return floors


def _outline(design: dict, brief: dict, over: float = 0.0) -> list[tuple[float, float]]:
    x, y = design["place"]["at"]
    w, d = design["size"] if design["along"] else design["size"][::-1]
    return [brief["site"].world(*p) for p in ((x - over, y - over), (x + w + over, y - over), (x + w + over, y + d + over), (x - over, y + d + over))]


# ---------------------------------------------------------------- building it

def _ok(answer: str) -> dict:
    r = json.loads(answer)
    if not r.get("ok"):
        raise _Wrong(r.get("error") or "it could not be built")
    return r


def _levels(brief: dict) -> list:
    """The levels of the floors and of the roof: those that are there, else new ones."""
    own = sorted((s for s in B._model.by_type("IfcBuildingStorey") if not A._is_model(s)), key=A._elevation)
    ground = A._by_guid(brief["level"]) if brief.get("level") else next((s for s in own if A._elevation(s) >= -0.01), None)
    if ground is None or not ground.is_a("IfcBuildingStorey"):
        raise _Wrong("the project has no level for the ground floor")
    out, taken = [ground], {s.Name for s in own}
    for n in range(1, brief["storeys"] + 1):
        z = A._elevation(ground) + n * brief["floor_height"]
        level = next((s for s in own if abs(A._elevation(s) - z) < 0.01), None)
        if level is None:
            name, k = (brief["names"]["roof"] if n == brief["storeys"] else f"{brief['names']['level']} {n + 1}"), 2
            base = name
            while name in taken:
                name, k = f"{base} ({k})", k + 1
            level = A._by_guid(_ok(A.add_storey(name, z))["guid"])
            taken.add(name)
        out.append(level)
    return out


def _type_of(kind: str, width: float):
    types = json.loads(A.opening_types(kind))["types"]
    if kind == "door":  # a single leaf
        types = [t for t in types if t["width"] <= 1.05] or types
    return A._by_guid(min(types, key=lambda t: (abs(t["width"] - width), t["name"]))["guid"])


def _build(design: dict, brief: dict) -> int:
    """Inside one step: the elements of a design. Returns how many."""
    import ifcopenshell.api.geometry
    import ifcopenshell.api.group
    import ifcopenshell.api.root

    from . import renovation, roofs, stairs
    from . import rooms as R

    f = B._model
    levels = _levels(brief)
    top = levels[-1]
    outer, inner = (A._by_guid(brief["types"][k]["guid"]) for k in ("outer", "inner"))
    slab, made = brief["types"]["slab"], []
    outline = json.dumps(_outline(design, brief))
    drawn = _drawn(design, brief)
    last: list = []
    for n, (floor, level) in enumerate(zip(drawn, levels)):
        _ok(A.create_slab(level.GlobalId, slab["guid"], outline, 0.0))
        height = brief["floor_height"] - (slab["thickness"] if n < len(drawn) - 1 else 0.0)  # up to the slab over it
        built = [A._new_wall(level, outer if w["outer"] else inner, w["p"], w["q"], height) for w in floor["walls"]]
        for wall in built:
            A.layers.assign_active(wall)
            renovation.stamp_new(wall)
        for i, w in enumerate(floor["walls"]):  # each end to the wall it stands on
            for end in (w["p"], w["q"]):
                for j, other in enumerate(floor["walls"]):
                    if j == i or _off(end, other["p"], other["q"]) > 0.01:
                        continue
                    at_end = min(math.dist(end, other["p"]), math.dist(end, other["q"])) < 0.01
                    if at_end and j > i:
                        continue  # a corner is one join
                    ifcopenshell.api.geometry.connect_wall(f, wall1=built[i], wall2=built[j], is_atpath=not at_end)
        for wall, w in zip(built, floor["walls"]):
            A._regenerate(f, wall, length=math.dist(w["p"], w["q"]), height=height)
        for o in floor["openings"]:
            made.append(A._make_filling(o["kind"], built[o["wall"]], _type_of(o["kind"], o["width"]), o["along"], o["width"],
                                        o["height"], o["sill"]))
        zones: dict = {}
        for r in floor["rooms"]:
            space = A._by_guid(_ok(R.create_room(level.GlobalId, *r["at"], r["name"]))["guid"])
            if r["unit"]:
                zones.setdefault(r["unit"], []).append(space)
        for k, spaces in enumerate(zones.values()):
            zone = ifcopenshell.api.root.create_entity(f, ifc_class="IfcZone", name=f"{n + 1}{k + 1:02d}")
            zone.ObjectType = R.DWELLING
            ifcopenshell.api.group.assign_group(f, products=spaces, group=zone)
        if floor["stair"] and n < len(drawn) - 1:
            _stair(floor["stair"], level, brief, stairs)
        made += built
        last = built
    B._step[0].extend(e.GlobalId for e in made)
    flat = brief["roof"] == "flat"
    roof = _ok(roofs.create_roof(top.GlobalId, json.dumps(_outline(design, brief, 0.0 if flat else 0.4)), brief["roof"], brief["pitch"], ROOF, 0.0, ""))
    if not flat:
        _ok(roofs.attach_walls_to_roof(roof["guid"], json.dumps([w.GlobalId for w in last])))
    return len(made)


def _stair(s: dict, level, brief: dict, stairs) -> None:
    (x, y), ahead, side = s["start"], s["ahead"], s["side"]
    d = (ahead[0] - x, ahead[1] - y)
    turn = "left" if d[0] * (side[1] - y) - d[1] * (side[0] - x) > 0 else "right"
    made = _ok(stairs.create_stair(level.GlobalId, x, y, math.atan2(d[1], d[0]), s["wide"], brief["floor_height"], json.dumps(
        {"shape": "U", "turn": turn, "riser": brief["stair"]["riser"] + 1e-6, "tread": brief["stair"]["tread"], "tread_mode": "fixed",
         "well": s["well"]})))
    _ok(stairs.add_stair_railings(made["guid"], max(stairs.RAILING_HEIGHT["stair"], brief["stair"]["railing"]), turn))


def _off(p, a, b) -> float:
    """From a point to a line piece."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / max(dx * dx + dy * dy, 1e-12)))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


# ---------------------------------------------------------------- what is said of an option

def _said(design: dict, brief: dict, n: int) -> dict:
    floors = _drawn(design, brief)
    w, d = design["size"]
    plot = brief["site"].plot.area
    asked = [r for f in floors for r in f["rooms"] if r["asked"]]
    return {"id": n, "storeys": brief["storeys"], "width": w, "depth": d, "footprint": round(w * d, 2),
            "floor_area": round(w * d * brief["storeys"], 2), "coverage": round(100 * w * d / plot, 2),
            "height": round(brief["storeys"] * brief["floor_height"] + _rise(brief, design["size"]), 2),
            "dwellings": brief["storeys"] * brief["per_floor"] if brief["kind"] == "apartments" else 1,
            "net_area": round(sum(r["area"] for r in asked), 2), "entry": design["entry"], "notes": list(design["wrong"]),
            "outline": [_round(p) for p in _outline(design, brief)],
            "floors": [{"rooms": [{"name": r["name"], "kind": r["kind"], "area": r["area"], "asked": round(r["asked"], 2), "unit": r["unit"], "at": _round(r["at"]),
                                   "outline": [[_round(p) for p in ring] for ring in r["outline"]]} for r in f["rooms"]],
                        "walls": [{"p": _round(x["p"]), "q": _round(x["q"]), "thickness": x["thickness"], "outer": x["outer"]} for x in f["walls"]],
                        "openings": [{k: o[k] for k in ("kind", "wall", "along", "width")} for o in f["openings"]],
                        "stair": [_round(p) for p in f["stair"]["outline"]] if f["stair"] else []} for f in floors]}


def _round(p) -> list[float]:
    return [round(p[0], 4), round(p[1], 4)]


def _look(before: set, cost: float | None):
    """After an option is built: the rules for its elements, and what it adds to the cost."""
    from . import costing, rules

    out: dict = {"issues": [], "errors": 0, "warnings": 0, "unmeasured": 0, "cost": None}
    if table := rules._stored():
        only = {e.id() for e in B._model.by_type("IfcProduct") if e.id() not in before}
        issues, _groups = rules._run(table, only)
        # The plot can be only in the brief. The search has followed these limits on it.
        followed = {n for n, r in table.items() if r["subject"] == "building" and not r.get("when")
                    and r["field"].get("name") in ("coverage", "floor_ratio", "setback")}
        issues = [i for i in issues if i["severity"] != "info" or i["group"] not in followed]
        out["issues"] = [{"severity": i["severity"], "rule": i["group"], "message": i["message"]} for i in issues]
        out.update(errors=sum(i["severity"] == "error" for i in issues), warnings=sum(i["severity"] == "warning" for i in issues),
                   unmeasured=sum(i["severity"] == "info" for i in issues))
    bill = json.loads(costing.cost_estimate())
    if bill.get("ok"):
        out["cost"] = round(bill["total"] - (cost or 0.0), 2)
        out["currency"], out["unpriced"] = bill["currency"], len(bill["unpriced"])
    return out


def _net_height(brief: dict) -> list[dict]:
    """A room is measured from level to level; the height under the slab is less."""
    net = brief["floor_height"] - brief["types"]["slab"]["thickness"]
    asked = max((room_limits(r["name"]).get("height", 0.0) for r in brief["rooms"]), default=0.0)
    if brief["storeys"] < 2 or net >= asked - 1e-6:
        return []
    return [{"severity": "error", "rule": "", "message": f"under the slab a room is {net:.2f} m high; the rules ask for {asked:g} m"}]


# ---------------------------------------------------------------- bridge

def building_defaults() -> str:
    """For the dialog: {plot: [points], limits (of the rules), wall_types, slab_types, defaults, outer_type, inner_type, slab_type}."""
    if B._model is None:
        return A._fail("no model open")
    from . import parcels

    walls, slabs = _types("wall"), _types("slab")
    try:
        chosen = {"outer_type": _chosen(walls, "", True)["guid"], "inner_type": _chosen(walls, "", False)["guid"],
                  "slab_type": _chosen(slabs, "", None)["guid"]}
    except _Wrong as ex:
        return A._fail(str(ex))
    points = json.loads(parcels.site_boundary()).get("points") or []
    return B._dump({"ok": True, "defaults": DEFAULTS, "limits": building_limits(), "plot": [p[:2] for p in _plot(None)] if points else [],
                    "wall_types": walls, "slab_types": slabs, **chosen})


def generate_buildings(brief_json: str) -> str:
    """The options for a brief, the best first: {options: [{id, floors (rooms, walls, openings), floor_area, coverage,
    height, cost, issues, errors, warnings, ...}]}. The model is not changed.
    The brief: kind (house, apartments), storeys, rooms [{name, area, count}] of one dwelling, per_floor (dwellings: 1, 2),
    plot (points or {width, depth}; else the site's boundary), front (the number of its street side), setback_front,
    setback_side, setback_back, window_distance (windows only on sides this far from the boundary), max_height, max_coverage
    and max_floor_ratio (%), floor_height, corridor, window_share (% of the floor), roof (flat, gable, hip), pitch, count."""
    from . import costing

    if B._model is None:
        return A._fail("no model open")
    try:
        brief = _brief(json.loads(brief_json))
        designs = _designs(brief)
    except (_Wrong, ValueError, TypeError) as ex:
        return A._fail(str(ex))
    if not designs:
        return A._fail("no plan fits: the rooms are too many, too few or too big for the plot, its limits and the storeys, or a side needs windows")
    bill = json.loads(costing.cost_estimate())
    before = {e.id() for e in B._model.by_type("IfcProduct")}
    options, seen = [], _net_height(brief)
    for n, design in enumerate(designs):
        option = _said(design, brief, n)
        try:
            look = B._one_step(lambda design=design: _build(design, brief), lambda: _look(before, bill.get("total")))
        except Exception as ex:  # noqa: BLE001 - the others can be good
            option.update(failed=f"{type(ex).__name__}: {ex}" if not isinstance(ex, _Wrong) else str(ex))
            continue
        look["issues"] = [*seen, *look["issues"]]
        look["errors"] += len(seen)
        options.append({**option, **look})
    if not options:
        return A._fail(option["failed"])
    options.sort(key=lambda o: (o["errors"], len(o["notes"]), o["id"]))
    return B._dump({"ok": True, "options": options, "rules": len(_active_rules())})


def create_building(brief_json: str, option) -> str:
    """Build the option with this id of the same brief, as one undo step."""
    if B._model is None:
        return A._fail("no model open")
    try:
        brief = _brief(json.loads(brief_json))
        design = next((d for n, d in enumerate(_designs(brief)) if n == int(option)), None)
        if design is None:
            return A._fail(f"there is no option {option}")
        return B._dump(B._one_step(lambda: _build(design, brief)))
    except (_Wrong, ValueError, TypeError) as ex:
        return A._fail(str(ex))
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
