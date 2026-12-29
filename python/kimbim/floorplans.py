# SPDX-License-Identifier: GPL-3.0-or-later
"""Floor plans from a room list (D415): numbers in, numbers out, no IFC. generator.py builds them.

A floor has two rows of rooms with a corridor between them, so each room has an outside wall and a door to the corridor.
The living room is at one end of its row and can take the end of the corridor. The stair, in the same place on every
floor, and the entrance hall are open to the corridor. An apartment building has a core (landing and stair) between two of
these plans, or at the end of one.

The search tries every way to share the rooms between the rows, for each width that fits the plot and in both directions,
and keeps the best ones that are different from each other. There is no chance in it: the same brief gives the same plans.

Lengths are in metres. A plan is made in its own frame (u along the corridor, v across it, 0 at the inner face of the
outside wall), then turned to the plot.
"""
from __future__ import annotations

import itertools
import math

MODULE = 0.05
WORDS = {  # what a room is, from its name
    "living": ("estar", "living", "comedor", "sala", "lounge", "dining", "monoambiente", "studio"),
    "kitchen": ("cocina", "kitchen", "kitchenette"),
    "toilet": ("toilet", "wc", "aseo"),
    "bath": ("baño", "bano", "bath", "shower"),
    "service": ("lavadero", "laundry", "depósito", "deposito", "storage", "store", "despensa", "pantry", "vestidor",
                "closet", "placard", "garaje", "garage", "cochera"),
}
# Design defaults, not limits of a code: a rule of the project that asks for more takes their place.
SIDES = {"living": 3.0, "kitchen": 1.8, "toilet": 1.0, "bath": 1.5, "service": 1.5, "room": 2.4}
ORDER = {"living": 0, "hall": 1, "kitchen": 2, "toilet": 3, "service": 4, "bath": 5, "room": 6, "stair": 9}
LIT = ("living", "kitchen", "room")  # they need a window
MAX_ROOMS = 12  # of one dwelling


def kind_of(name: str) -> str:
    text = name.casefold()
    return next((kind for kind, words in WORDS.items() if any(w in text for w in words)), "room")


def up(value: float) -> float:
    return round(math.ceil(round(value / MODULE, 6)) * MODULE, 3)


def near(value: float) -> float:
    return round(round(value / MODULE) * MODULE, 3)


# ---------------------------------------------------------------- one row of rooms

def _widths(slots: list[dict], width: float, wall: float) -> list[float] | None:
    """The widths of the slots of a row: in proportion to their areas, none under its least side."""
    free = width - wall * (len(slots) - 1) - sum(s["width"] for s in slots if "width" in s)
    out = [s.get("width") for s in slots]
    todo = [i for i, w in enumerate(out) if w is None]
    if not todo:
        return None  # nothing can take the rest of the row
    while todo:
        wanted = {i: slots[i]["area"] / slots[i]["depth"] for i in todo}
        scale = free / sum(wanted.values())
        if scale <= 0:
            return None
        small = [i for i in todo if wanted[i] * scale < slots[i]["side"] - 1e-9]
        if not small:
            break
        for i in small:
            out[i] = up(slots[i]["side"])
            free -= out[i]
            todo.remove(i)
    if not todo:
        return None if free < -1e-6 else [w + (free if i == max(range(len(out)), key=lambda k: out[k]) else 0.0)
                                          for i, w in enumerate(out)]
    for i in todo[1:]:
        out[i] = near(wanted[i] * scale)
    out[todo[0]] = free - sum(out[i] for i in todo[1:])
    return out if out[todo[0]] >= slots[todo[0]]["side"] - 0.03 * len(todo) else None


def _room_cost(slot: dict, width: float) -> float:
    if slot["kind"] in ("hall", "stair"):
        return 0.0
    ratio = math.log(width * slot["depth"] / slot["area"])
    service = slot["kind"] in ("bath", "toilet", "service")
    cost = 4.0 * -ratio if ratio < 0 else (0.35 if service else 0.8) * ratio + 2.0 * ratio ** 2
    long = max(width, slot["depth"]) / max(min(width, slot["depth"]), 0.1)
    return cost + (0.1 if service else 0.5) * max(0.0, long - 1.5) ** 2


class Floor:
    """The rooms of a floor in their rows. `cost`: lower is better."""

    __slots__ = ("cost", "extend", "far", "near", "start", "widths")

    def __init__(self, near_row, far_row, widths, extend, cost, start):
        self.near, self.far, self.widths, self.extend, self.cost, self.start = near_row, far_row, widths, extend, cost, start


def _row(rooms: list[dict], depth: float, extra: list[dict], reach: float = 0.0) -> list[dict]:
    """The slots of a row in their order. `reach`: the living room at its start takes this much of the corridor."""
    slots = sorted([dict(r, depth=depth) for r in rooms], key=lambda r: (ORDER[r["kind"]], -r["area"], r["index"]))
    if reach and slots and slots[0]["kind"] == "living":
        slots[0]["depth"] = depth + reach
    return sorted([*slots, *(dict(e, depth=depth) for e in extra)], key=lambda r: ORDER[r["kind"]])


def _floor(near_rooms, far_rooms, near_extra, far_extra, size, wall, extend) -> Floor | None:
    width, a, c, b = size
    near_row = _row(near_rooms, a, near_extra, wall + c if extend else 0.0)
    far_row = _row(far_rooms, b, far_extra)
    if not near_row or not far_row:
        return None
    if (one := _widths(near_row, width, wall)) is None or (two := _widths(far_row, width, wall)) is None:
        return None
    cost = sum(_room_cost(s, w) for row, ws in ((near_row, one), (far_row, two)) for s, w in zip(row, ws))
    start = 0.0
    if extend:
        start = one[0] + wall
        if width - start < 1.2:
            return None
        at = 0.0
        for s, w in zip(far_row, two):  # behind the living room: its door is to the living room
            if at + w - start < 1.0:
                cost += {"kitchen": -0.15, "living": 0.0, "toilet": 0.25, "service": 0.3, "bath": 0.8, "room": 0.7}.get(s["kind"], 1.0)
            at += w + wall
    return Floor(near_row, far_row, (one, two), extend, cost, start)


def _depth(rooms, extra, width: float, wall: float, reach: float) -> float:
    """The depth of a row that gives its rooms their areas."""
    fixed = sum(e["width"] for e in extra) + wall * (len(rooms) + len(extra) - 1)
    first = next((r["area"] for r in rooms if r["kind"] == "living"), 0.0) if reach else 0.0
    rest = sum(r["area"] for r in rooms) - first
    free = width - fixed
    if free <= 0.5:
        return math.inf
    if not first:
        return rest / free
    low, high = 0.5, 30.0
    for _ in range(24):
        d = (low + high) / 2
        low, high = (d, high) if first / (d + reach) + rest / d > free else (low, d)
    return high


def _shares(rooms: list[dict], fixed_near: int = -1):
    """Every way to share the rooms between two rows; equal rooms give one. The living room is in the near row."""
    seen = set()
    for bits in itertools.product((0, 1), repeat=len(rooms)):
        if any(b and r["kind"] == "living" for b, r in zip(bits, rooms)):
            continue
        key = tuple(sorted((r["kind"], r["area"], b) for b, r in zip(bits, rooms)))
        if key in seen:
            continue
        seen.add(key)
        yield [r for b, r in zip(bits, rooms) if not b], [r for b, r in zip(bits, rooms) if b]


# ---------------------------------------------------------------- the rooms of each floor of a house

def _floors_of(rooms: list[dict], storeys: int):
    """Ways to share the rooms of a house between its floors: living spaces below, bedrooms above; some bedrooms can be
    below when that makes the floors alike."""
    if storeys == 1:
        yield [rooms]
        return
    below = [r for r in rooms if r["kind"] in ("living", "kitchen", "toilet", "service")]
    baths = sorted((r for r in rooms if r["kind"] == "bath"), key=lambda r: r["area"])
    beds = sorted((r for r in rooms if r["kind"] == "room"), key=lambda r: r["area"])
    for k in range(min(3, len(beds))):
        above = beds[k:]
        if not above or len(above) < storeys - 1:
            break
        wash = list(baths)
        ground = below + beds[:k] + ([wash.pop(0)] if k and len(wash) > 1 else [])
        floors = [[] for _ in range(storeys - 1)]
        for r in sorted(above, key=lambda r: -r["area"]):
            min(floors, key=lambda f: sum(x["area"] for x in f)).append(r)
        for i, r in enumerate(reversed(wash)):
            floors[i % len(floors)].append(r)
        if len(ground) >= 2:
            yield [ground, *floors]


# ---------------------------------------------------------------- the search

def _signature(d: dict) -> tuple:
    return (d["swap"], d["entry"] == "hall", *(tuple(sorted(r["kind"] for r in row)) for f in d["floors"] for row in (f.near, f.far)))


def _size_cost(outer_w: float, outer_d: float, a: float, c: float, b: float, storeys: int) -> float:
    area = outer_w * outer_d
    walls = 2 * (outer_w + outer_d)
    return 0.35 * walls / math.sqrt(area) + 0.06 * c / (a + b + c) * 10


def search(brief: dict, fits, count: int = 6) -> list[dict]:
    """The best different plans for a brief. `fits(width, depth, along)` -> a place on the plot or None: along, the
    corridor is parallel to the street. The brief here is generator._brief's."""
    found = _apartments(brief, fits) if brief["kind"] == "apartments" else _houses(brief, fits)
    for d in found:  # a plan without a door or a window that it needs comes last
        d["wrong"] = sorted({w for n in range(len(d["floors"])) for rooms in [regions(d, n, brief)]
                             for w in openings(rooms, walls(rooms), brief, d, n)[1]})
        d["cost"] += 2.0 * len(d["wrong"])
    found.sort(key=lambda d: (round(d["cost"], 6), d["size"], d["entry"]))
    found = [d for d in found if d["cost"] <= found[0]["cost"] + 3.0]  # not an option, only the worst fit
    out: list[dict] = []
    taken: dict = {}
    for strict in (True, False):  # first of different kinds, then others of a kind with another width
        for d in found:
            if len(out) >= count:
                break
            sizes = taken.setdefault(_signature(d), [])
            if (sizes and strict) or any(abs(d["size"][0] - w) < 1.0 for w in sizes):
                continue
            sizes.append(d["size"][0])
            out.append(d)
    out.sort(key=lambda d: round(d["cost"], 6))
    return out


def _grid(limits: tuple[float, float]) -> list[float]:
    low, high = limits
    out = [near(low + 0.5 * i) for i in range(int((high - low) / 0.5) + 1)] if high >= low else []
    return out if not out or abs(out[-1] - high) < 1e-6 else [*out, math.floor(high * 100) / 100]


def _houses(brief: dict, fits) -> list[dict]:
    te, ti, c, storeys = brief["outer"], brief["inner"], brief["corridor"], brief["storeys"]
    out = []
    stair = {"kind": "stair", "name": "", "area": 1.0, "side": 1.0, "index": -2, "width": brief["stair"]["width"]}
    hall = {"kind": "hall", "name": "", "area": 1.0, "side": 1.0, "index": -1, "width": max(1.5, c)}
    far = [stair] if storeys > 1 else []
    ways = [("living", True, False), ("hall", True, False), ("hall", True, True), ("living", False, False), ("corridor", False, False)]
    for entry, along, swap in ways:
        near_extra = [hall] if entry == "hall" and not swap else []
        far_extra = [*([hall] if entry == "hall" and swap else []), *far]
        for floors in _floors_of(brief["rooms"], storeys):
            shares = [list(_shares(rooms)) for rooms in floors]
            for outer_w in _grid(brief["widths"][0 if along else 1]):
                width = outer_w - 2 * te
                best = None
                for extend in (True, False):
                    for one, two in shares[0]:
                        a = _depth(one, near_extra, width, ti, ti + c if extend else 0.0)
                        b = _depth(two, far_extra, width, ti, 0.0) if two else brief["stair"]["depth"]
                        a = near(max(a, 2.4, *(r["side"] for r in one)))
                        b = near(max(b, 1.8, *(r["side"] for r in two), brief["stair"]["depth"] if far else 0.0))
                        if a > 5.6 or b > 5.6:
                            continue
                        outer_d = round(a + c + b + 2 * ti + 2 * te, 3)
                        size = _size_cost(outer_w, outer_d, a, c, b, storeys)
                        if best is not None and size - 0.3 >= best["cost"]:
                            continue
                        ground = _floor(one, two, near_extra, far_extra, (width, a, c, b), ti, extend)
                        if ground is None or (best is not None and size + ground.cost >= best["cost"]):
                            continue
                        plans, cost = [ground], size + ground.cost + (0.12 if entry == "hall" else 0.0)
                        for options in shares[1:]:
                            upper = None
                            for x, y in options:
                                if not x or not (y or far) or not _alike(x, y, far, width, a, b, ti):
                                    continue
                                f = _floor(x, y, [], far, (width, a, c, b), ti, False)
                                if f is not None and (upper is None or f.cost < upper.cost):
                                    upper = f
                            if upper is None:
                                break
                            plans.append(upper)
                            cost += upper.cost
                        if len(plans) < storeys or (best is not None and cost >= best["cost"]):
                            continue
                        place = fits(outer_w, outer_d, along)
                        if place is None or not _lit(plans, place, along, swap):
                            continue
                        best = {"kind": "house", "entry": entry, "along": along, "swap": swap, "flip": entry == "corridor",
                                "floors": plans, "size": (outer_w, outer_d), "rows": (width, a, c, b), "place": place, "cost": cost}
                if best is not None:
                    out.append(best)
    return out


def _alike(one, two, extra, width, a, b, wall) -> bool:
    """Whether the rooms of an upper floor can fill the rows of the floor under it."""
    near_room = (width - wall * (len(one) - 1)) * a
    far_room = (width - sum(e["width"] for e in extra) - wall * (len(two) + len(extra) - 1)) * b
    asked = sum(r["area"] for r in one)
    if not 0.8 <= near_room / asked <= 1.8:
        return False
    return not two or 0.8 <= far_room / sum(r["area"] for r in two) <= 1.8


def _lit(floors: list[Floor], place: dict, along: bool, swap: bool) -> bool:
    """Whether each room that needs a window has an outside wall that can have one."""
    sides = ("front", "back") if along else ("left", "right")
    near_side, far_side = sides[::-1] if swap else sides
    ends = ("left", "right") if along else ("front", "back")
    for f in floors:
        for row, side in ((f.near, near_side), (f.far, far_side)):
            for i, s in enumerate(row):
                end = place["open"][ends[0]] and i == 0 or place["open"][ends[1]] and i == len(row) - 1
                if s["kind"] in LIT and not place["open"][side] and not end:
                    return False
    return True


def _apartments(brief: dict, fits) -> list[dict]:
    te, ti, c, units = brief["outer"], brief["inner"], brief["corridor"], brief["per_floor"]
    core = brief["stair"]["width"]
    out = []
    shares = list(_shares(brief["rooms"]))
    for swap in (False, True):
        depth_of_stair = brief["stair"]["depth"]
        for outer_w in _grid(brief["widths"][0]):
            width = (outer_w - 2 * te - core - units * ti) / units
            if width < 4:
                continue
            best = None
            for extend in (True, False):
                for one, two in shares:
                    if not two:
                        continue
                    a = near(max(_depth(one, [], width, ti, ti + c if extend else 0.0), 2.4, *(r["side"] for r in one)))
                    b = near(max(_depth(two, [], width, ti, 0.0), 1.8, *(r["side"] for r in two)))
                    a, b = (max(a, depth_of_stair), b) if swap else (a, max(b, depth_of_stair))  # the stair is at the back
                    if a > 5.6 or b > 5.6:
                        continue
                    outer_d = round(a + c + b + 2 * ti + 2 * te, 3)
                    f = _floor(one, two, [], [], (width, a, c, b), ti, extend)
                    if f is None:
                        continue
                    cost = f.cost + _size_cost(outer_w, outer_d, a, c, b, brief["storeys"])
                    if best is not None and cost >= best["cost"]:
                        continue
                    place = fits(outer_w, outer_d, True)
                    if place is None or not _lit([f], place, True, swap):
                        continue
                    best = {"kind": "apartments", "entry": "core", "along": True, "swap": swap, "flip": False,
                            "floors": [f] * brief["storeys"], "size": (outer_w, outer_d), "rows": (width, a, c, b),
                            "place": place, "cost": cost}
            if best is not None:
                out.append(best)
    return out


# ---------------------------------------------------------------- from rows to regions, walls, doors and windows

def regions(design: dict, floor: int, brief: dict) -> list[dict]:
    """The rooms of a floor: [{name, kind, unit, asked, area, rects: [(u0, v0, u1, v1)] up to the axes of their walls}].
    The corridor with its hall and stair is one. In the building's frame: u along the street (or away from it when the
    corridor goes in), v the other way."""
    width, a, c, b = design["rows"]
    te, ti = brief["outer"], brief["inner"]
    f: Floor = design["floors"][floor]
    depth = a + b + c + 2 * ti
    out = []

    def add_unit(shift: float, mirror: bool, unit: str, left: float, right: float) -> dict:
        def rect(u0, v0, u1, v1):
            """A net rectangle, out to the axes of the walls around it."""
            u0 -= left if u0 <= 1e-9 else ti / 2
            u1 += right if u1 >= width - 1e-9 else ti / 2
            v0 -= te / 2 if v0 <= 1e-9 else ti / 2
            v1 += te / 2 if v1 >= depth - 1e-9 else ti / 2
            if mirror:
                u0, u1 = width - u1, width - u0
            return (u0 + shift, v0, u1 + shift, v1)

        way = {"name": brief["names"]["corridor"], "kind": "way", "unit": unit, "asked": 0.0,
               "area": (width - f.start) * c, "rects": [rect(f.start, a + ti, width, a + ti + c)]}
        for row, widths, v0, v1, open_to in ((f.near, f.widths[0], 0.0, a, a + ti), (f.far, f.widths[1], a + c + 2 * ti, depth, a + ti + c)):
            at = 0.0
            for s, w in zip(row, widths):
                top = v0 + s["depth"]
                if s["kind"] in ("hall", "stair"):
                    way["rects"].append(rect(at, v0, at + w, v1))
                    way["area"] += w * (s["depth"] + ti)
                    if s["kind"] == "stair":
                        way["stair"] = (*((width - at - w, width - at) if mirror else (at, at + w)), open_to, v1)
                else:
                    out.append({"name": s["name"], "kind": s["kind"], "unit": unit, "asked": s["area"], "area": w * s["depth"],
                                "rects": [rect(at, v0, at + w, top)]})
                at += w + ti
        out.append(way)
        return way

    if design["kind"] == "apartments":
        core = brief["stair"]["width"]
        add_unit(0.0, False, "A", te / 2, ti / 2)
        u0 = width + ti
        two = brief["per_floor"] == 2
        if two:
            add_unit(u0 + core + ti, True, "B", te / 2, ti / 2)
        right = ti / 2 if two else te / 2
        out.append({"name": brief["names"]["landing"], "kind": "core", "unit": "", "asked": 0.0, "area": core * depth,
                    "rects": [(u0 - ti / 2, -te / 2, u0 + core + right, depth + te / 2)],
                    "stair": (u0, u0 + core, 0.0, 0.0)})
        v0, v1 = (a, 0.0) if design["swap"] else (depth - b, depth)  # from its first step to its half landing
        out[-1]["stair"] = (u0, u0 + core, v0, v1)
        total = units_width(design, brief)
    else:
        add_unit(0.0, False, "", te / 2, te / 2)
        total = width
    for r in out:  # to the building's frame
        if design["swap"]:
            r["rects"] = [(u0, depth - v1, u1, depth - v0) for u0, v0, u1, v1 in r["rects"]]
            if "stair" in r:
                r["stair"] = (*r["stair"][:2], depth - r["stair"][2], depth - r["stair"][3])
        if design["flip"]:
            r["rects"] = [(total - u1, v0, total - u0, v1) for u0, v0, u1, v1 in r["rects"]]
            if "stair" in r:
                r["stair"] = (total - r["stair"][1], total - r["stair"][0], *r["stair"][2:])
        r["rects"] = [tuple(round(x, 4) for x in q) for q in r["rects"]]
    return out


def units_width(design: dict, brief: dict) -> float:
    n = brief["per_floor"]
    return n * design["rows"][0] + brief["stair"]["width"] + n * brief["inner"]


def walls(rooms: list[dict]) -> list[dict]:
    """The walls between the regions, by their axes: [{p, q, outer, sides: [(from, to, region, region)]}] with the
    distances from p and -1 for the outside. Where two walls cross, one is cut."""
    us = sorted({x for r in rooms for q in r["rects"] for x in (q[0], q[2])})
    vs = sorted({x for r in rooms for q in r["rects"] for x in (q[1], q[3])})
    cell = [[-1] * len(vs) for _ in us]
    for i in range(len(us) - 1):
        for j in range(len(vs) - 1):
            u, v = (us[i] + us[i + 1]) / 2, (vs[j] + vs[j + 1]) / 2
            cell[i][j] = next((k for k, r in enumerate(rooms) if any(q[0] < u < q[2] and q[1] < v < q[3] for q in r["rects"])), -1)

    def at(i, j):
        return cell[i][j] if 0 <= i < len(us) - 1 and 0 <= j < len(vs) - 1 else -1

    flat = {(i, j): (at(i, j - 1), at(i, j)) for i in range(len(us) - 1) for j in range(len(vs)) if at(i, j - 1) != at(i, j)}
    tall = {(i, j): (at(i - 1, j), at(i, j)) for i in range(len(us)) for j in range(len(vs) - 1) if at(i - 1, j) != at(i, j)}
    out = []

    def run(keys, along, line, point, cut) -> None:
        """Join the pieces of one line."""
        piece = None
        for k in keys:
            sides = along.get(k)
            outer = sides is not None and -1 in sides
            index = k[0] if along is flat else k[1]
            if piece is not None and (sides is None or outer != piece["outer"] or cut(k)):
                out.append(piece)
                piece = None
            if sides is None:
                continue
            start, end = line[index], line[index + 1]
            if piece is None:
                piece = {"p": point(start), "q": point(end), "outer": outer, "sides": [], "_at": start}
            piece["q"] = point(end)
            t0, t1 = start - piece["_at"], end - piece["_at"]
            if piece["sides"] and piece["sides"][-1][2:] == sides:
                piece["sides"][-1] = (piece["sides"][-1][0], t1, *sides)
            else:
                piece["sides"].append((t0, t1, *sides))
        if piece is not None:
            out.append(piece)

    for j, v in enumerate(vs):
        run([(i, j) for i in range(len(us) - 1)], flat, us, lambda u, v=v: (u, v), lambda k: False)
    for i, u in enumerate(us):
        run([(i, j) for j in range(len(vs) - 1)], tall, vs, lambda v, u=u: (u, v),
            lambda k: (k[0] - 1, k[1]) in flat and k in flat)
    for w in out:
        del w["_at"]
    out.sort(key=lambda w: (not w["outer"], -math.dist(w["p"], w["q"]), w["p"]))
    return out


def _on(wall: dict, along: float) -> tuple[float, float]:
    (u0, v0), (u1, v1) = wall["p"], wall["q"]
    t = along / math.dist(wall["p"], wall["q"])
    return u0 + t * (u1 - u0), v0 + t * (v1 - v0)


def openings(rooms: list[dict], plan: list[dict], brief: dict, design: dict, floor: int) -> tuple[list[dict], list[str]]:
    """The doors and windows of a floor: [{kind, wall, along, width, height, sill, room}], and what has no door or not
    enough window."""
    te, ti = brief["outer"], brief["inner"]
    out: list[dict] = []
    wrong: list[str] = []
    ways = [k for k, r in enumerate(rooms) if r["kind"] == "way"]
    living = [k for k, r in enumerate(rooms) if r["kind"] == "living"]
    core = next((k for k, r in enumerate(rooms) if r["kind"] == "core"), None)

    def shared(a: int, b: int) -> list[tuple]:
        """The pieces of wall between two regions: [(length, wall, from, to)], the longest first."""
        return sorted(((t1 - t0, w, t0, t1) for w, wall in enumerate(plan) for t0, t1, x, y in wall["sides"] if {x, y} == {a, b}),
                      key=lambda s: (-round(s[0], 4), s[1]))

    def door(a: int, b: int, width: float) -> bool:
        for length, w, t0, t1 in shared(a, b):
            if length - ti >= width + 0.1 - 1e-6:
                margin = ti / 2 + 0.1 + width / 2
                along = t0 + min(margin, length / 2) if length - 2 * margin > 0 else t0 + length / 2
                out.append({"kind": "door", "wall": w, "along": along, "width": width, "height": 2.1, "sill": 0.0, "room": a, "_other": t0 + t1 - along})
                return True
        return False

    for k, r in enumerate(rooms):
        if r["kind"] in ("way", "core"):
            continue
        same = lambda ks, r=r: [i for i in ks if rooms[i]["unit"] == r["unit"]]
        to = [*same(living), *same(ways)] if r["kind"] == "kitchen" else [*same(ways), *same(living)]
        width = 0.9 if r["kind"] == "living" else 0.8
        if not any(door(k, other, width) for other in to if other != k):
            wrong.append(f"{r['name']}: no door")
    if core is not None:
        for k in ways:
            if not door(k, core, 0.9):
                wrong.append("a dwelling without a door to the landing")

    ends = {"u0": min(q[0] for r in rooms for q in r["rects"]), "u1": max(q[2] for r in rooms for q in r["rects"]),
            "v0": min(q[1] for r in rooms for q in r["rects"]), "v1": max(q[3] for r in rooms for q in r["rects"])}

    def side(wall: dict) -> str:
        (u0, v0), (_u1, v1) = wall["p"], wall["q"]
        if v0 == v1:
            names = ("front", "back") if design["along"] else ("left", "right")
            return names[0] if v0 == ends["v0"] else names[1]
        names = ("left", "right") if design["along"] else ("front", "back")
        return names[0] if u0 == ends["u0"] else names[1]

    taken: dict[int, list] = {}
    if floor == 0:  # the way in
        inside = core if core is not None else living[0] if design["entry"] == "living" and living else ways[0]
        doors = [s for s in shared(inside, -1) if side(plan[s[1]]) == "front" and s[0] - ti >= 0.95]
        if doors:
            _length, w, t0, t1 = doors[-1] if design["entry"] == "hall" else doors[0]
            along = (t0 + t1) / 2 if t1 - t0 < 3 else t1 - te / 2 - 0.65
            out.append({"kind": "door", "wall": w, "along": along, "width": 0.9, "height": 2.1, "sill": 0.0, "room": inside, "entry": True})
            taken[w] = [(along - 0.6, along + 0.6)]
            way_in = _on(plan[w], along)
            for o in out[:-1]:  # a door beside the way in goes to the other end of its wall: their leaves would touch
                near_, far_ = (math.dist(way_in, _on(plan[o["wall"]], x)) for x in (o["along"], o["_other"]))
                if near_ < 1.6 and far_ > near_:
                    o["along"] = o["_other"]
        else:
            wrong.append("no entrance")
    for k, r in enumerate(rooms):
        small = r["kind"] in ("bath", "toilet", "service")
        light = brief["light"].get(r["name"], {})
        area = 0.36 if small or r["kind"] in ("way", "core") else max(brief["window_share"], light.get("ratio", 0.0)) * 1.03 * r["area"]
        area = max(area, light.get("area", 0.0))
        for length, w, t0, t1 in shared(k, -1):
            if area <= 0.01:
                break
            if not design["place"]["open"][side(plan[w])]:
                continue
            free = [(t0 + te / 2 + 0.2, t1 - te / 2 - 0.2)]
            for x0, x1 in taken.get(w, ()):
                free = [p for lo, hi in free for p in ((lo, min(hi, x0)), (max(lo, x1), hi)) if p[1] - p[0] > 0.4]
            if not free:
                continue
            lo, hi = max(free, key=lambda p: p[1] - p[0])
            room = min(hi - lo, 3.0)
            height, sill = next(((h, s) for h, s in ((0.6, 1.5),) if small), None) or \
                next(((h, s) for h, s in ((1.2, 0.9), (1.5, 0.6), (2.1, 0.0)) if area / h <= room), (2.1, 0.0))
            width = min(max(up(area / height), 0.6), math.floor(room / MODULE + 1e-6) * MODULE)
            out.append({"kind": "window", "wall": w, "along": (lo + hi) / 2, "width": round(width, 3), "height": height, "sill": sill, "room": k})
            area -= width * height
            if small or r["kind"] in ("way", "core"):
                break
        if area > 0.01 and r["kind"] in LIT:
            wrong.append(f"{r['name']}: not enough window")
    for o in out:
        o.pop("_other", None)
    return out, wrong
