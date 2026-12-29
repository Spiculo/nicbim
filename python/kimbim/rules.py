# SPDX-License-Identifier: GPL-3.0-or-later
"""Project rules (D413): what a building code or an office asks of the model, written by the user and checked by NicBim.

A rule is an entry of the ``check_rules`` project setting, by its name:

    {"subject": "rooms", "when": [condition...], "field": {source, name}, "op": "gte", "value": 2.5,
     "severity": "error" | "warning", "reference": "Art. 12", "enabled": true,
     "set": "the regulation", "source": "its address or file", "quote": "its words", "proposed": true}

``subject`` is a kind of element (SUBJECTS), {"classes": [...]}, or "building". ``when`` has the conditions that pick the
elements (all must hold), ``field`` is what is measured: a schedule field (schedules._field_error) or a measure of this
module ({"source": "measure", "name": ...}). Lengths are in m, areas in m2, ratios in %.

Without ``count`` every element must meet the rule. ``count`` {"op": "gte" | "lte" | "eq", "value": 1, "per": "building" |
"level" | "dwelling"} says how many must (D433): "one room of 10 m2 in each dwelling". A dwelling is an IfcZone (rooms.dwellings);
a project without them is one dwelling.

NicBim ships no limits: every value comes from the user. ``set`` groups the rules of one regulation. A ``proposed`` rule
(an agent read it in a regulation, ``quote``) is not checked until the user approves it. What can't be measured is reported ("info"), never passed.

``live`` is the check while drawing: the rules and the clash sets for the elements an edit touched.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit

from . import app_bridge as B
from . import schedules as Q

KEY = "check_rules"
SEVERITIES = ("error", "warning")
COUNT_OPS = ("gte", "lte", "eq")
PER = ("building", "level", "dwelling")
OPS = ("gte", "lte", "gt", "lt", "eq", "ne", "contains", "not_contains", "is_not_empty", "is_empty")
SUBJECTS = {
    "rooms": ("IfcSpace",), "doors": ("IfcDoor",), "windows": ("IfcWindow",), "stairs": ("IfcStair",), "ramps": ("IfcRamp",),
    "railings": ("IfcRailing",), "walls": ("IfcWall",), "slabs": ("IfcSlab",), "columns": ("IfcColumn",), "beams": ("IfcBeam",),
    "roofs": ("IfcRoof",)}
# measure -> (kind, subject)
MEASURES = {
    "narrowest": ("length", "rooms"), "window_area": ("area", "rooms"), "window_ratio": ("percent", "rooms"),
    "opening_area": ("area", "rooms"), "opening_ratio": ("percent", "rooms"),
    "riser": ("length", "stairs"), "tread": ("length", "stairs"), "step": ("length", "stairs"),
    "stair_width": ("length", "stairs"),
    "ramp_slope": ("percent", "ramps"), "ramp_width": ("length", "ramps"),
    "railing_height": ("length", "railings"), "railing_gap": ("length", "railings"),
    "plot_area": ("area", "building"), "footprint": ("area", "building"), "coverage": ("percent", "building"),
    "floor_area": ("area", "building"), "floor_ratio": ("percent", "building"), "building_height": ("length", "building"),
    "storeys": ("count", "building"), "setback": ("length", "building")}
LABELS = {
    "narrowest": "Narrowest width", "window_area": "Area of windows to the outside",
    "window_ratio": "Windows to the outside / floor area", "opening_area": "Area of windows and doors to the outside",
    "opening_ratio": "Windows and doors to the outside / floor area", "riser": "Riser", "tread": "Tread",
    "step": "2 risers + tread", "stair_width": "Width", "ramp_slope": "Slope", "ramp_width": "Width",
    "railing_height": "Height", "railing_gap": "Widest gap", "plot_area": "Plot area", "footprint": "Building footprint",
    "coverage": "Footprint / plot area", "floor_area": "Floor area", "floor_ratio": "Floor area / plot area",
    "building_height": "Height above the project's zero", "storeys": "Storeys", "setback": "Distance to the plot boundary"}
QUANTITIES = {  # of the schedules, the ones that mean something for each subject
    "rooms": ("area", "height", "perimeter", "volume"), "doors": ("width", "height", "area"),
    "windows": ("width", "height", "area", "sill"), "walls": ("thickness", "height", "length", "net_side_area"),
    "slabs": ("thickness", "area"), "columns": ("height",), "beams": ("length",)}
# How much a value can miss its limit and still pass: rounding, not tolerance of the code.
SLACK = {"length": 0.0005, "area": 0.005, "percent": 0.005, "volume": 0.0005, "number": 1e-9, "count": 0.0}
WORDS = {"gte": "at least", "lte": "at most", "gt": "more than", "lt": "less than", "eq": "", "ne": "not",
         "contains": "text with", "not_contains": "text without", "is_not_empty": "a value", "is_empty": "no value"}


# ---------------------------------------------------------------- the table

def _field_error(field, subject) -> str | None:
    if isinstance(field, dict) and field.get("source") == "measure":
        if field.get("name") not in MEASURES:
            return f"unknown measure {field.get('name')}"
        wanted = MEASURES[field["name"]][1]
        return None if subject == wanted else f"the measure {field['name']} is for {wanted}"
    if subject == "building":
        return "a rule for the building needs one of its measures"
    if isinstance(field, dict) and field.get("source") == "formula":
        return "a rule can't use a formula"
    return Q._field_error(field)


def _condition_error(c, subject) -> str | None:
    if not isinstance(c, dict):
        return "a condition must be an object"
    if (err := _field_error(c.get("field"), subject)) is not None:
        return err
    op, value = c.get("op"), c.get("value")
    if op not in OPS:
        return f"unknown condition {op}"
    if op in ("is_empty", "is_not_empty"):
        return None
    number = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    if op in ("gte", "lte", "gt", "lt"):
        return None if number else "the limit is a number"
    if op in ("contains", "not_contains"):
        return None if isinstance(value, str) and value.strip() else "the condition needs text"
    return None if number or isinstance(value, bool) or (isinstance(value, str) and value) else "the condition needs a value"


def _count_error(count, subject) -> str | None:
    if not isinstance(count, dict) or count.get("op") not in COUNT_OPS or count.get("per") not in PER:
        return "count needs op (gte, lte or eq), value and per (building, level or dwelling)"
    if not isinstance(count.get("value"), int) or isinstance(count["value"], bool) or count["value"] < 0:
        return "the count is a whole number"
    if subject == "building":
        return "a rule for the building counts nothing"
    if count["per"] == "dwelling" and subject != "rooms":
        return "only rooms are counted in each dwelling"
    return None


def rule_error(rule) -> str | None:
    if not isinstance(rule, dict):
        return "a rule must be an object"
    subject = rule.get("subject")
    if isinstance(subject, dict):
        classes = subject.get("classes")
        if not (isinstance(classes, list) and classes and all(isinstance(c, str) and c.startswith("Ifc") for c in classes)):
            return "classes must be a list of IFC class names"
    elif subject not in SUBJECTS and subject != "building":
        return f"unknown subject {subject}"
    when = rule.get("when", [])
    if not isinstance(when, list) or len(when) > Q.MAX_FILTER_RULES:
        return "when must be a list of conditions"
    if when and subject == "building":
        return "a rule for the building has no conditions"
    for c in when:
        if (err := _condition_error(c, subject)) is not None:
            return err
    if (err := _condition_error(rule, subject)) is not None:
        return err
    if "count" in rule and (err := _count_error(rule["count"], subject)) is not None:
        return err
    if rule.get("severity", "error") not in SEVERITIES:
        return "the severity is error or warning"
    for key in ("reference", "set", "source", "quote"):
        if not isinstance(rule.get(key, ""), str):
            return f"the {key} is text"
    if not isinstance(rule.get("enabled", True), bool) or not isinstance(rule.get("proposed", False), bool):
        return "enabled and proposed must be true or false"
    return None


def validate(value) -> str | None:
    if not isinstance(value, dict) or any(not isinstance(k, str) or not k.strip() for k in value):
        return "check_rules must map names to rules"
    for name, rule in value.items():
        if (err := rule_error(rule)) is not None:
            return f"rule {name}: {err}"
    return None


def is_active(rule: dict) -> bool:
    return rule.get("enabled", True) and not rule.get("proposed", False)


def _stored() -> dict:
    from . import settings

    return settings.current().get(KEY) or {}


# ---------------------------------------------------------------- text

def _kind(field: dict) -> str:
    if field.get("source") == "measure":
        return MEASURES[field["name"]][0]
    return Q._kind_of(field)


def field_label(field: dict) -> str:
    if field.get("source") == "measure":
        return LABELS[field["name"]]
    return f"{field['pset']}.{field['name']}" if field.get("source") == "property" else Q._label(field)


def _text(value, kind: str) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if kind == "length":
        return f"{value:.3f}".rstrip("0").rstrip(".") + " m"
    if kind == "area":
        return f"{value:.2f} m²"
    if kind == "volume":
        return f"{value:.2f} m³"
    if kind == "percent":
        return f"{value:.2f}".rstrip("0").rstrip(".") + " %"
    return f"{value:g}"


def _asked(c: dict) -> str:
    word = WORDS[c["op"]]
    return word if c["op"] in ("is_empty", "is_not_empty") else f"{word} {_text(c['value'], _kind(c['field']))}".strip()


def _holds(value, c: dict) -> bool:
    op, target, slack = c["op"], c.get("value"), SLACK.get(_kind(c["field"]), 0.0)
    if op in ("gte", "gt"):
        target = target - slack if op == "gte" else target + slack
    elif op in ("lte", "lt"):
        target = target + slack if op == "lte" else target - slack
    elif op in ("eq", "ne") and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (value, target)):
        return (abs(value - target) <= slack) == (op == "eq")
    return Q._matches(value, op, target)


# ---------------------------------------------------------------- measures

class _More(Exception):
    """The time of this slice is over; what it made is kept for the next one."""


class _Shapes:
    """The meshes and plans a check needs, each made once, by GlobalId. With a `deadline` (time.perf_counter) the making
    stops there with _More."""

    CHUNK = 48

    def __init__(self, model):
        self.model, self.made, self.plans, self.deadline = model, {}, {}, None

    def drop(self, guids) -> None:
        for g in guids:
            self.made.pop(g, None)
            self.plans.pop(g, None)

    def poll(self) -> None:
        import time

        if self.deadline is not None and time.perf_counter() > self.deadline:
            raise _More

    def get(self, elements) -> dict:
        """{id: (vertices, triangles)} in world metres; an element without a shape is left out."""
        import multiprocessing

        import ifcopenshell.geom
        import numpy as np

        todo = [e for e in elements if e.GlobalId not in self.made and getattr(e, "Representation", None)]
        st = ifcopenshell.geom.settings()
        st.set("use-world-coords", True)
        step = len(todo) if self.deadline is None else self.CHUNK
        for i in range(0, len(todo), step or 1):
            if i:
                self.poll()
            chunk = todo[i:i + step]
            self.made.update({e.GlobalId: None for e in chunk})
            guids = {e.id(): e.GlobalId for e in chunk}
            it = ifcopenshell.geom.iterator(st, self.model, max(1, min(8, multiprocessing.cpu_count())), include=chunk)
            if it.initialize():
                while True:
                    shape = it.get()
                    vertices = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3)
                    if len(vertices):
                        self.made[guids[shape.id]] = (vertices, np.array(shape.geometry.faces, dtype=int).reshape(-1, 3))
                    if not it.next():
                        break
        return {e.id(): mesh for e in elements if (mesh := self.made.get(e.GlobalId)) is not None}


def _plan(element, shapes: _Shapes):
    """The element seen from above, as a shapely polygon; None without a shape."""
    if element.GlobalId not in shapes.plans:
        shapes.poll()
        shapes.plans[element.GlobalId] = _seen_from_above(element, shapes)
    return shapes.plans[element.GlobalId]


def _seen_from_above(element, shapes: _Shapes):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from . import editing

    try:
        points = editing._slab_outline_world(element)
        if points and (p := Polygon(points)).is_valid and p.area > 1e-6:
            return p
    except Exception:  # noqa: BLE001 - not an extrusion: its mesh has the answer
        pass
    mesh = shapes.get([element]).get(element.id())
    if mesh is None:
        return None
    v, t = mesh
    parts = [p for p in (Polygon(v[f][:, :2]) for f in t) if p.area > 1e-9]
    whole = unary_union([p.buffer(0) for p in parts]) if parts else None
    return whole if whole is not None and whole.area > 1e-6 else None


REACH = 1.0  # m from an opening to the room it opens to: half of a thick wall and more


def _near(a, b) -> bool:
    """Whether two (x0, y0, x1, y1) boxes are within REACH."""
    return a[0] - REACH <= b[2] and b[0] - REACH <= a[2] and a[1] - REACH <= b[3] and b[1] - REACH <= a[3]


def _flat_box(mesh) -> tuple:
    low, high = mesh[0].min(axis=0), mesh[0].max(axis=0)
    return low[0], low[1], high[0], high[1]


def _to_outside(rooms: dict, model, shapes: _Shapes, levels: dict) -> dict[int, dict[str, float]]:
    """{room id: {"window": area, "door": area}}: the openings with the room on one side and no room on the other."""
    import numpy as np
    import shapely
    from shapely.geometry import MultiPoint, Point

    by_level: dict = {}
    for i, polygon in rooms.items():
        by_level.setdefault(levels[i], []).append((i, polygon))
    everything = {}  # a neighbour that no rule asks about is still a room
    for space in model.by_type("IfcSpace"):
        level = Q._level(space)
        key = level.id() if level is not None else 0
        if key in by_level and space.id() not in rooms:
            everything.setdefault(key, []).append(space)
    for key, spaces in everything.items():
        by_level[key] += [(s.id(), p) for s in spaces if (p := _plan(s, shapes)) is not None]
    openings = []
    for cls in ("IfcWindow", "IfcDoor"):
        for e in model.by_type(cls):
            level = Q._level(e)
            if (key := level.id() if level is not None else 0) in by_level:
                openings.append((e, cls, key))
    out = {i: {"window": 0.0, "door": 0.0} for i in rooms}
    meshes = shapes.get([e for e, _c, _k in openings])
    asked: dict = {}
    for i, polygon in rooms.items():
        asked.setdefault(levels[i], []).append(polygon.bounds)
    openings = [(e, c, k) for e, c, k in openings if (mesh := meshes.get(e.id())) is not None
                and any(_near(_flat_box(mesh), bounds) for bounds in asked.get(k, ()))]
    areas = Q.collect_elements([e for e, _c, _k in openings], [Q._field("quantity", "area")])
    for (e, cls, key), record in zip(openings, areas):
        area, mesh = record["values"].get("quantity:area"), meshes[e.id()]
        if not area:
            continue
        box = MultiPoint(np.unique(np.round(mesh[0][:, :2], 4), axis=0)).minimum_rotated_rectangle
        if box.geom_type != "Polygon":
            continue
        corners = np.array(box.exterior.coords)
        a, b = corners[1] - corners[0], corners[2] - corners[1]
        short = a if np.linalg.norm(a) < np.linalg.norm(b) else b
        depth = float(np.linalg.norm(short))
        if depth < 1e-6:
            continue
        normal, centre = short / depth, np.array(box.centroid.coords[0])
        sides = []
        for sign in (1, -1):  # out of the opening, through the wall, into what is there
            found = None
            for step in (0.02, 0.1, 0.2, 0.35, 0.5, 0.7):
                p = Point(centre + sign * normal * (depth / 2 + step))
                found = next((i for i, polygon in by_level[key] if shapely.intersects(polygon, p)), None)
                if found is not None:
                    break
            sides.append(found)
        inside = [i for i in sides if i is not None]
        if len(inside) == 1 and inside[0] in out:
            out[inside[0]]["window" if cls == "IfcWindow" else "door"] += float(area)
    return out


def _stair(e) -> dict:
    """Riser, tread and width of a stair: NicBim's own, else its flights' or its own common properties."""
    from . import stairs

    if stairs.kind_of(e) == "stair":
        lay, data = stairs._layout_of(e), stairs._params(e)
        return {"riser": float(lay["riser"]), "tread": float(lay["tread"]), "stair_width": float(data["Width"])}
    unit = ifcopenshell.util.unit.calculate_unit_scale(B._model)
    flights = [p for rel in e.IsDecomposedBy or () for p in rel.RelatedObjects if p.is_a("IfcStairFlight")]
    out: dict = {}
    for source in (*flights, e):
        psets = ifcopenshell.util.element.get_psets(source)
        for name in ("Pset_StairFlightCommon", "Pset_StairCommon"):
            for key, prop, worst in (("riser", "RiserHeight", max), ("tread", "TreadLength", min)):
                v = psets.get(name, {}).get(prop)
                if isinstance(v, (int, float)) and v > 0 and not (source is e and key in out):
                    out[key] = worst(out[key], float(v) * unit) if key in out else float(v) * unit
        for key, attribute in (("riser", "RiserHeight"), ("tread", "TreadLength")):  # IFC2X3 and IFC4 flights
            v = getattr(source, attribute, None)
            if key not in out and isinstance(v, (int, float)) and v > 0:
                out[key] = float(v) * unit
    return out


def _measure(names: set[str], elements: list, shapes: _Shapes) -> dict[int, dict]:
    """{id: {measure: value}} of the elements; a measure without a value is left out."""
    import shapely

    from . import stairs

    out: dict[int, dict] = {e.id(): {} for e in elements}
    rooms = [e for e in elements if e.is_a("IfcSpace")]
    if rooms and names & {"narrowest", "window_area", "window_ratio", "opening_area", "opening_ratio"}:
        plans = {e.id(): p for e in rooms if (p := _plan(e, shapes)) is not None}
        if "narrowest" in names:
            for i, p in plans.items():  # the widest circle that fits: in a rectangle, its short side
                largest = max(getattr(p, "geoms", [p]), key=lambda g: g.area)
                out[i]["narrowest"] = 2 * float(shapely.maximum_inscribed_circle(largest, tolerance=1e-4).length)
        if names - {"narrowest"}:
            levels = {e.id(): (level.id() if (level := Q._level(e)) is not None else 0) for e in rooms}
            areas = {e.id(): r["values"].get("quantity:area")
                     for e, r in zip(rooms, Q.collect_elements(rooms, [Q._field("quantity", "area")]))}
            for i, found in _to_outside(plans, B._model, shapes, levels).items():
                both = found["window"] + found["door"]
                out[i].update(window_area=found["window"], opening_area=both)
                if areas.get(i):
                    out[i].update(window_ratio=100 * found["window"] / areas[i], opening_ratio=100 * both / areas[i])
    for e in elements:
        mine = out[e.id()]
        if e.is_a("IfcStair") and names & {"riser", "tread", "step", "stair_width"}:
            mine.update(_stair(e))
            if "riser" in mine and "tread" in mine:
                mine["step"] = 2 * mine["riser"] + mine["tread"]
        elif e.is_a("IfcRamp") and stairs.kind_of(e) == "ramp":
            data = stairs._params(e)
            mine.update(ramp_slope=float(data["Slope"]), ramp_width=float(data["Width"]))
        elif e.is_a("IfcRailing"):
            gap = ifcopenshell.util.element.get_pset(e, stairs.RAILING_PSET, "Gap")
            if isinstance(gap, (int, float)):  # of a railing of another program it is not known
                mine["railing_gap"] = float(gap)
            own = ifcopenshell.util.element.get_pset(e, stairs.RAILING_PSET, "Height")
            common = ifcopenshell.util.element.get_pset(e, "Pset_RailingCommon", "Height")
            if isinstance(own, (int, float)) and own > 0:
                mine["railing_height"] = float(own)
            elif isinstance(common, (int, float)) and common > 0:
                mine["railing_height"] = float(common) * ifcopenshell.util.unit.calculate_unit_scale(B._model)
    return out


def building_measures(names: set[str], shapes: _Shapes) -> dict[str, float]:
    """The measures of the whole building. Floors are the slabs of the levels at or above the project's zero, less roof
    slabs; the height goes from the zero to the top of the walls, slabs and roofs."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from . import authoring as A
    from . import parcels
    from . import renovation

    f, out = B._model, {}
    stands = [e for cls in ("IfcSlab", "IfcWall", "IfcRoof") for e in f.by_type(cls)
              if renovation.status_of(e) != "demolished"]
    floors: dict[int, list] = {}
    if names & {"footprint", "coverage", "floor_area", "floor_ratio", "storeys", "setback"}:
        for slab in stands:
            if not slab.is_a("IfcSlab") or slab.PredefinedType in ("ROOF", "LANDING"):
                continue
            if (whole := ifcopenshell.util.element.get_aggregate(slab)) is not None and whole.is_a("IfcRoof"):
                continue
            level = Q._level(slab)
            if level is None or A._is_model(level) or A._elevation(level) < -0.01:
                continue
            if (p := _plan(slab, shapes)) is not None:
                floors.setdefault(level.id(), []).append(p)
    footprint = None
    if floors:
        levels = {i: unary_union(ps) for i, ps in floors.items()}
        footprint = unary_union(list(levels.values()))
        out.update(footprint=footprint.area, floor_area=sum(p.area for p in levels.values()), storeys=len(levels))
    if "building_height" in names and stands:
        tops = [float(v[:, 2].max()) for v, _t in shapes.get(stands).values()]
        if tops:
            out["building_height"] = max(tops)
    if names & {"plot_area", "coverage", "floor_ratio", "setback"}:
        site = json.loads(parcels.site_boundary())
        if len(site.get("points") or ()) >= 3:
            plot = Polygon([p[:2] for p in site["points"]])
            out["plot_area"] = plot.area
            if footprint is not None and plot.area > 0:
                out.update(coverage=100 * footprint.area / plot.area, floor_ratio=100 * out["floor_area"] / plot.area,
                           setback=plot.exterior.distance(footprint) if plot.covers(footprint) else 0.0)
    return out


# ---------------------------------------------------------------- the check

def _elements(subject, only: set[int] | None = None) -> list:
    from . import authoring as A
    from . import renovation

    found: dict = {}
    for cls in SUBJECTS[subject] if isinstance(subject, str) else subject["classes"]:
        try:
            for e in B._model.by_type(cls):
                if only is None or e.id() in only:
                    found.setdefault(e.id(), e)
        except RuntimeError:  # not a class of this schema
            pass
    out = []
    for e in found.values():
        if not e.is_a("IfcObject") or renovation.status_of(e) == "demolished":
            continue
        level = Q._level(e)
        if level is not None and A._is_model(level):
            continue  # the content of a drawn-once model
        out.append(e)
    return out


def _message(rule: dict, value, label: str = "") -> str:
    reference = f" ({rule['reference'].strip()})" if rule.get("reference", "").strip() else ""
    who = f"{label}: " if label else ""
    if value is None and rule["op"] not in ("is_empty", "is_not_empty"):
        return f"{who}{field_label(rule['field'])} could not be measured; the rule asks for {_asked(rule)}{reference}"
    has = "no value" if value is None or value == "" else _text(value, _kind(rule["field"]))
    return f"{who}{field_label(rule['field'])}: {has}; the rule asks for {_asked(rule)}{reference}"


def _scopes(per: str, elements: list) -> list[tuple[str, str, list]]:
    """[(key, name, elements)]: where a rule counts. Only the levels with such elements."""
    from . import authoring as A
    from . import rooms

    if per == "level":
        levels: dict = {}
        for e in elements:
            if (level := Q._level(e)) is not None:
                levels.setdefault(level.id(), (level, []))[1].append(e)
        return [(level.GlobalId, level.Name or "Level", found) for level, found in
                sorted(levels.values(), key=lambda x: A._elevation(x[0]))]
    if per == "dwelling" and (zones := rooms.dwellings()):
        out = []
        for zone in zones:
            mine = {s.id() for s in rooms.rooms_of(zone)}
            out.append((zone.GlobalId, zone.Name or "Dwelling", [e for e in elements if e.id() in mine]))
        return out
    return [("", "", elements)]


def _count_message(rule: dict, name: str, met: int, unknown: int) -> str:
    count = rule["count"]
    what = rule["subject"] if isinstance(rule["subject"], str) else "elements"
    asked = ", ".join(f"{field_label(c['field'])}: {_asked(c)}" for c in [*rule.get("when", []), rule]
                      if c["op"] != "not_contains")
    reference = f" ({rule['reference'].strip()})" if rule.get("reference", "").strip() else ""
    more = f", {unknown} could not be measured" if unknown else ""
    return (f"{name + ': ' if name else ''}{met} {what} with {asked}{more}; "
            f"the rule asks for {WORDS[count['op']] or 'exactly'} {count['value']}{reference}")


def _run(rules: dict, only: set[int] | None = None, building: bool = True,
         shapes: _Shapes | None = None, met_before: set | None = None) -> tuple[list[dict], list[dict]]:
    """(issues, groups). `only`: just these elements (ids); a rule that counts still looks at all of them, with `building`.
    `met_before` (while drawing): the counts that were right, kept up to date. One that asks for more is only a finding
    when it was right before: a new project does not have its rooms yet."""
    from . import checks

    shapes = shapes or _Shapes(B._model)
    issues, groups = [], []
    kinds: dict[str, list] = {}
    whole: dict | None = None
    active = {n: r for n, r in rules.items() if is_active(r)}
    measures: dict[int, dict] = {}
    done: dict[str, set] = {}
    for name, rule in active.items():
        checks._poll()
        subject, before = rule["subject"], len(issues)
        severity = rule.get("severity", "error")
        if subject == "building":
            if not building:
                continue
            if whole is None:
                asked = {r["field"]["name"] for r in active.values() if r["subject"] == "building"}
                whole = building_measures(asked, shapes)
            value = whole.get(rule["field"]["name"])
            if value is None or not _holds(value, rule):
                issues.append(checks._issue("info" if value is None else severity, _message(rule, value), group=name))
        else:
            counting = "count" in rule
            if counting and not building:
                continue
            partial = only is not None and not counting
            key = json.dumps([subject, partial])
            if key not in kinds:
                kinds[key] = _elements(subject, only if partial else None)
            elements = kinds[key]
            conditions = [*rule.get("when", []), rule]
            fields = [c["field"] for c in conditions]
            plain = [f for f in fields if f["source"] != "measure"]
            records = Q.collect_elements(elements, plain) if plain else [{"values": {}} for _e in elements]
            wanted = {f["name"] for f in fields if f["source"] == "measure"}
            if wanted - done.get(key, set()):  # each subject once, for all of its rules
                asked = {c["field"]["name"] for r in active.values()
                         if r["subject"] == subject and (only is None or ("count" in r) == counting)
                         for c in [*r.get("when", []), r] if c["field"]["source"] == "measure"}
                for i, found in _measure(asked, elements, shapes).items():
                    measures.setdefault(i, {}).update(found)
                done[key] = asked
            met, unknown = [], []
            for e, record in zip(elements, records):
                def value_of(field):
                    if field["source"] == "measure":
                        return measures.get(e.id(), {}).get(field["name"])
                    return record["values"].get(Q.field_key(field))

                if not all(_holds(value_of(c["field"]), c) for c in rule.get("when", [])):
                    continue
                value = value_of(rule["field"])
                missing = value is None and rule["op"] not in ("is_empty", "is_not_empty")
                if counting:
                    if missing:
                        unknown.append(e.id())
                    elif _holds(value, rule):
                        met.append(e.id())
                elif missing or not _holds(value, rule):
                    issues.append(checks._issue("info" if missing else severity, _message(rule, value, checks._label(e)),
                                                [e], name))
            if counting:
                issues += _counted(name, rule, elements, set(met), set(unknown), met_before)
        found = issues[before:]
        bad = sum(1 for i in found if i["severity"] != "info")
        groups.append({"name": name, "status": "fail" if bad else "info" if found else "pass", "detail": str(len(found))})
    return issues, groups


def _counted(name: str, rule: dict, elements: list, met: set, unknown: set, met_before: set | None) -> list[dict]:
    from . import checks

    count, issues = rule["count"], []
    right = {"gte": lambda n: n >= count["value"], "lte": lambda n: n <= count["value"],
             "eq": lambda n: n == count["value"]}[count["op"]]
    for key, label, mine in _scopes(count["per"], elements):
        yes, maybe = [e for e in mine if e.id() in met], [e for e in mine if e.id() in unknown]
        answers = {right(n) for n in range(len(yes), len(yes) + len(maybe) + 1)}
        if answers == {True}:
            if met_before is not None:
                met_before.add((name, key))
            continue
        few = len(yes) < count["value"]
        if met_before is not None and few and (name, key) not in met_before:
            continue
        shown = [*yes, *maybe] if not few else mine if key else maybe  # what to look at: the ones too many, or where one is missing
        issue = checks._issue("info" if True in answers else rule.get("severity", "error"),
                              _count_message(rule, label, len(yes), len(maybe)), shown, name)
        issues.append({**issue, "scope": key})
    return issues


def check_rules(model, options: dict) -> dict:
    """checks.RUNNERS' entry."""
    rules = options.get("rules") if isinstance(options.get("rules"), dict) else _stored()
    if (err := validate(rules)) is not None:
        raise ValueError(err)
    if not rules:
        return {"issues": [], "groups": [], "detail": "no rules: add one in the Checks panel", "empty": "no_rules"}
    was = B._model
    B._model = model  # the measures read the open model
    try:
        issues, groups = _run(rules)
    finally:
        B._model = was
    return {"issues": issues, "groups": groups}


# ---------------------------------------------------------------- while drawing

MAX_LIVE = 500  # elements of one edit: a bigger one is for the Checks panel
MAX_LIVE_BUILDING = 400  # walls, slabs and roofs: the rules for the whole building are checked up to here
LIVE_SLICE = 0.15  # seconds of shapes in one call
_live: dict = {}


def _live_start() -> None:
    _live.update(model=B._model, issues={}, definitions={}, shapes=_Shapes(B._model), changed={}, gone=set(), near=set(), met=set())


def _rooms_of(touched: dict, shapes: _Shapes) -> dict:
    """The rooms of a level next to the elements an edit touched there: a wall, a window or a slab changes them."""
    levels: dict = {}
    for e in touched.values():
        if not e.is_a("IfcSpace") and (level := Q._level(e)) is not None:
            levels.setdefault(level.id(), []).append(e)
    out = {}
    if not levels:
        return out
    boxes = {k: [_flat_box(m) for m in shapes.get(es).values()] for k, es in levels.items()}
    for space in B._model.by_type("IfcSpace"):
        level = Q._level(space)
        if level is not None and boxes.get(level.id()) and (p := _plan(space, shapes)) is not None \
                and any(_near(box, p.bounds) for box in boxes[level.id()]):
            out[space.id()] = space
    return out


def _key(issue: dict) -> tuple:
    return issue["group"], (issue["scope"],) if "scope" in issue else tuple(sorted(issue["guids"]))


def live_check(changed_json: str = "[]", removed_json: str = "[]", near_json: str = "[]") -> str:
    """After an edit: the rules and the clash sets for the elements it changed and the rooms next to them. The clashes are
    against the elements in `near` (from the 3D view's boxes). {issues: what is wrong with what was edited since the file
    was opened, new: what this edit brought, more}. `more`: the first check of a model makes many shapes, in slices; call
    again (with nothing, or with what was edited meanwhile) for the rest. A finding goes when its element is right again."""
    import time

    from . import checks
    from . import settings

    def answer(new=(), **more):
        return B._dump({"ok": True, "issues": list(_live["issues"].values()), "new": list(new), "more": False, **more})

    if _live.get("model") is not B._model or not _live:
        _live_start()
    if B._model is None:
        return answer()
    shapes, changed, gone, near = (_live[k] for k in ("shapes", "changed", "gone", "near"))
    try:
        current = settings.current()
        rules, sets = _stored(), current.get("clash_sets") or {}
        if not current.get("live_checks", True) or not (rules or sets):
            _live_start()
            return answer()
        checks._cancel = False
        definitions = {n: json.dumps(d, sort_keys=True) for n, d in {**sets, **rules}.items() if is_active(d)}
        _live["issues"] = before = {  # what an edited rule said is out of date
            k: i for k, i in _live["issues"].items()
            if k[0] in definitions and _live["definitions"].get(k[0]) == definitions[k[0]]}
        _live["met"] = {m for m in _live["met"] if m[0] in definitions
                        and _live["definitions"].get(m[0]) == definitions[m[0]]}
        _live["definitions"] = definitions
        near |= set(json.loads(near_json or "[]"))
        now_changed, now_gone = json.loads(changed_json or "[]"), json.loads(removed_json or "[]")
        shapes.drop([*now_changed, *now_gone])
        gone |= set(now_gone)
        gone -= set(now_changed)  # undone
        changed.update(dict.fromkeys(now_changed))
        touched = {}
        for guid in changed:
            e = _by_guid(guid)
            if e is None:
                gone.add(guid)
            while e is not None and e.id() not in touched:  # a flight changed: the stair did
                touched[e.id()] = e
                e = ifcopenshell.util.element.get_aggregate(e)
                if e is not None and not e.is_a("IfcElement"):
                    e = None
        if len(touched) > MAX_LIVE:
            touched = {}
        shapes.deadline = time.perf_counter() + LIVE_SLICE
        active = [r for r in rules.values() if is_active(r)]
        scope = dict(touched)
        if any(r["subject"] == "rooms" for r in active):
            scope.update(_rooms_of(touched, shapes))
        building = sum(len(B._model.by_type(c)) for c in ("IfcWall", "IfcSlab", "IfcRoof")) <= MAX_LIVE_BUILDING
        found, _groups = _run(rules, set(scope), building=building, shapes=shapes,
                               met_before=_live["met"])
        close = {e.id() for g in near if (e := _by_guid(g)) is not None}
        for name, clash_set in sets.items():
            if checks._clash_set_error(clash_set) is None:
                found += checks.clash(B._model, clash_set, name, focus=set(touched), near=close)
    except _More:
        return answer(more=True)
    except Exception as ex:  # noqa: BLE001 - a check never stops the drawing
        for waiting in (changed, gone, near):
            waiting.clear()
        return answer(ok=False, error=f"{type(ex).__name__}: {ex}")
    again = {e.GlobalId for e in scope.values()} | gone
    kept = {k: i for k, i in before.items() if i["guids"] and "scope" not in i and not again & set(i["guids"])}
    _live["issues"] = {**kept, **{_key(i): i for i in found if i["severity"] != "info"}}
    for waiting in (changed, gone, near):
        waiting.clear()
    return answer([i for k, i in _live["issues"].items() if k not in before])


def _by_guid(guid: str):
    try:
        return B._model.by_guid(guid)
    except RuntimeError:
        return None


# ---------------------------------------------------------------- bridge

def rule_choices() -> str:
    """For the rule dialog: {subjects: [{key, fields: [{field, label, kind}]}], ops}."""
    subjects = []
    for key in (*SUBJECTS, "building"):
        fields = [{"field": {"source": "measure", "name": n}, "label": LABELS[n], "kind": kind}
                  for n, (kind, subject) in MEASURES.items() if subject == key]
        if key != "building":
            fields = [{"field": f, "label": Q._label(f), "kind": Q._kind_of(f)} for f in
                      [Q._field("quantity", q) for q in QUANTITIES.get(key, ())]] + fields
            names = ["Name", "LongName", "ObjectType", "Description"] if key == "rooms" else ["Name", "Tag", "Description"]
            fields += [{"field": f, "label": Q._label(f), "kind": "text"} for f in
                       [*(Q._field("attribute", n) for n in names), Q._field("info", "type"), Q._field("info", "level"),
                        Q._field("info", "material")]]
        subjects.append({"key": key, "fields": fields})
    general = [Q._field("quantity", q) for q in ("length", "width", "height", "thickness", "area", "volume")] + [
        *(Q._field("attribute", n) for n in ("Name", "Tag", "Description")), *(Q._field("info", n) for n in ("type", "level", "material"))]
    subjects.append({"key": "other",  # any IFC class
                     "fields": [{"field": f, "label": Q._label(f), "kind": Q._kind_of(f)} for f in general]})
    return B._dump({"ok": True, "subjects": subjects, "ops": list(OPS), "count_ops": list(COUNT_OPS), "per": list(PER)})


def rule_list() -> str:
    return B._dump({"ok": True, "rules": _stored()})


def save_rule(name: str, rule_json: str, replaces: str = "") -> str:
    """Add or change a rule. One undo step."""
    from . import costing

    name = (name or "").strip()
    if not name:
        return B._dump({"ok": False, "error": "a rule needs a name"})
    try:
        rule = json.loads(rule_json)
    except ValueError as ex:
        return B._dump({"ok": False, "error": f"bad rule: {ex}"})
    if (err := rule_error(rule)) is not None:
        return B._dump({"ok": False, "error": err})
    old = _stored()
    if name in old and name != replaces:
        return B._dump({"ok": False, "error": f"there is already a rule called {name}"})
    table = {(name if k == replaces else k): (rule if k == replaces else v) for k, v in old.items()}
    table[name] = rule
    return costing._save({KEY: table})


def change_rules(names_json: str, action: str) -> str:
    """"enable" (which approves a proposed rule), "disable" or "delete" rules, as one undo step."""
    from . import costing

    table, names = dict(_stored()), json.loads(names_json)
    for name in names:
        if name not in table:
            return B._dump({"ok": False, "error": f"there is no rule called {name}"})
        if action == "delete":
            del table[name]
        elif action in ("enable", "disable"):
            table[name] = {**{k: v for k, v in table[name].items() if action == "disable" or k != "proposed"},
                           "enabled": action == "enable"}
        else:
            return B._dump({"ok": False, "error": f"unknown action {action}"})
    return costing._save({KEY: table})


def propose_rules(set_name: str, source: str, rules_json: str) -> str:
    """Add rules read in a regulation: all of them or, with one that is wrong, none. Each needs its reference and the words
    it comes from, and waits for the user's approval. One with the name of a rule there is replaces it if that one is
    still a proposal."""
    from . import costing

    set_name = (set_name or "").strip()
    entries = json.loads(rules_json)
    if not set_name or not isinstance(entries, list) or not entries:
        return B._dump({"ok": False, "error": "a proposal needs the regulation's name and its rules"})
    table, wrong = dict(_stored()), []
    for i, entry in enumerate(entries):
        rule = dict(entry) if isinstance(entry, dict) else {}
        name = str(rule.pop("name", "")).strip()
        rule.update(set=set_name, source=source or "", proposed=True, enabled=True)
        err = "it needs a name" if not name else rule_error(rule)
        if err is None and not (rule.get("reference", "").strip() and rule.get("quote", "").strip()):
            err = "it needs the article (reference) and its words (quote)"
        if err is None and name in table and not table[name].get("proposed"):
            err = "there is already a rule with this name, and it is approved"
        if err is not None:
            wrong.append(f"{name or i + 1}: {err}")
        table[name] = rule
    if wrong:
        return B._dump({"ok": False, "error": "; ".join(wrong)})
    return costing._save({KEY: table})


def read_text(path: str, first: int = 1, count: int = 10) -> str:
    """The text of a regulation: a PDF's pages, or a text or HTML file (one page). {pages, first, text: [{page, text}]}."""
    import html
    import re
    from pathlib import Path

    file = Path(path).expanduser()
    if file.suffix.lower() not in (".pdf", ".txt", ".md", ".html", ".htm"):
        return B._dump({"ok": False, "error": "the regulation must be a PDF, text, Markdown or HTML file"})
    try:
        if file.suffix.lower() == ".pdf":
            import pypdfium2 as pdfium

            pdf = pdfium.PdfDocument(str(file))
            total = len(pdf)
            chosen = range(max(1, first), min(total, max(1, first) + max(1, count) - 1) + 1)
            text = [{"page": n, "text": pdf[n - 1].get_textpage().get_text_bounded().replace("\r\n", "\n")} for n in chosen]
            pdf.close()
        else:
            whole = file.read_text(encoding="utf-8", errors="replace")
            if file.suffix.lower() in (".html", ".htm"):
                whole = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", whole)
                whole = html.unescape(re.sub(r"<[^>]+>", " ", whole))
            size = 8000
            total = max(1, -(-len(whole) // size))
            chosen = range(max(1, first), min(total, max(1, first) + max(1, count) - 1) + 1)
            text = [{"page": n, "text": whole[(n - 1) * size:n * size]} for n in chosen]
    except Exception as ex:  # noqa: BLE001 - a damaged or protected file is an answer
        return B._dump({"ok": False, "error": f"cannot read {file.name}: {ex}"})
    out = {"ok": True, "pages": total, "text": text}
    if text and not any(t["text"].strip() for t in text):
        out["note"] = "these pages have no text: they are scanned images"
    return B._dump(out)


def export_rules(path: str) -> str:
    """The project's rules as a file, for another project."""
    if not _stored():
        return B._dump({"ok": False, "error": "the project has no rules"})
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"format": "nicbim-rules/1", "rules": _stored()}, f, ensure_ascii=False, indent=2)
    except OSError as ex:
        return B._dump({"ok": False, "error": str(ex)})
    return B._dump({"ok": True, "path": path, "rules": len(_stored())})


def import_rules(path: str) -> str:
    """Add the rules of a file; one with the name of a rule there is takes its place."""
    from . import costing

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as ex:
        return B._dump({"ok": False, "error": f"cannot read {path}: {ex}"})
    if not isinstance(data, dict) or data.get("format") != "nicbim-rules/1" or not isinstance(data.get("rules"), dict):
        return B._dump({"ok": False, "error": "this is not a file of NicBim rules"})
    if (err := validate(data["rules"])) is not None:
        return B._dump({"ok": False, "error": err})
    r = json.loads(costing._save({KEY: {**_stored(), **data["rules"]}}))
    return B._dump({**r, "rules": len(data["rules"])} if r.get("ok") else r)
