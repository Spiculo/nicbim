# SPDX-License-Identifier: GPL-3.0-or-later
"""Cost estimating (5D, D213, D412): a bill of quantities priced by type, its cost over the construction schedule, and
its export as IFC cost items.

A price belongs to a type name and has a unit (m3, m2, m or pcs) and up to four parts: labour, material, equipment and
other. Prices are in the project's ``cost_rates`` setting, so they travel and version with the model; ``rate`` there is
always the sum of the parts (a D213 price has only ``rate``: it is read as "other").

Quantities are the ones schedules show (schedules.collect_elements), except areas that a schedule takes from the plan (wall
tiles, sloped slabs, roofs, curtain walls): here they are the area of the face. An element that can't be measured in its price's unit is reported (``unmeasured``) and never guessed; a type without a price is too
(``unpriced``). Existing and demolished elements are not billed. The bill is worked out each time and is not kept in the
model: export_cost_ifc writes it into a copy.
"""
from __future__ import annotations

import collections
import dataclasses
import datetime as dt
import json
import math
import os
import shutil
import tempfile

import ifcopenshell
import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

KEY = "cost_rates"
UNITS = ("m3", "m2", "m", "pcs")
PARTS = ("labour", "material", "equipment", "other")
PERIODS = ("day", "week", "month")
VOLUMES = ("IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcFooting", "IfcPile")
AREAS = ("IfcCovering", "IfcCurtainWall", "IfcPlate")
LENGTHS = ("IfcRailing", "IfcMember", "IfcFlowSegment")


# ---------------------------------------------------------------- prices

def _stored() -> dict:
    from . import settings as S

    data = S.current().get(KEY, {})
    return dict(data) if isinstance(data, dict) else {}


def _parts(entry: dict) -> dict[str, float]:
    """The price's parts; what `rate` has over the named ones is "other"."""
    named = {p: float(entry.get(p) or 0.0) for p in PARTS[:3]}
    return {**named, "other": max(0.0, round(float(entry.get("rate") or 0.0) - sum(named.values()), 6))}


def _currency() -> str:
    from . import settings as S

    return str(S.current().get("currency") or "")


def _save(changes: dict) -> str:
    """Change project settings as one undo step."""
    from . import settings as S

    result: dict = {}

    def action():
        result.update(json.loads(S.set_project_settings(json.dumps(changes))))
        if not result.get("ok"):
            raise ValueError(result.get("error", "the prices could not be saved"))
        return 1, [], []

    try:
        if B._model is not None and B._step is None:
            B._run_settings(action)
        else:
            action()
    except Exception as ex:  # noqa: BLE001
        return A._fail(str(ex))
    return B._dump(result)


def set_cost_currency(code: str) -> str:
    """The currency of the prices: a three-letter code, or a sign; "" for none."""
    code = str(code).strip()
    return _save({"currency": code.upper() if len(code) == 3 else code})


def set_cost_rates(changes_json: str) -> str:
    """Set prices from [{type, unit, labour, material, equipment, other}]: the fields that are given change, the others
    stay. {type, rate, unit} sets a price that is not split. A price of zero without a unit removes the entry."""
    try:
        changes = json.loads(changes_json)
    except ValueError as ex:
        return A._fail(f"bad rates: {ex}")
    if not isinstance(changes, list):
        return A._fail("rates are a list of {type, rate, unit}")
    data = _stored()
    for row in changes:
        if not isinstance(row, dict) or not isinstance(row.get("type"), str) or not row["type"].strip():
            return A._fail("every rate needs a type name")
        name = row["type"].strip()
        numbers = {}
        for key in ("rate", *PARTS):
            if row.get(key) is None:
                continue
            try:
                numbers[key] = float(row[key])
            except (TypeError, ValueError):
                return A._fail(f"{name}: the {key} is a number")
            if not math.isfinite(numbers[key]):
                return A._fail(f"{name}: the {key} is a number")
            if numbers[key] < 0:
                return A._fail(f"{name}: the {key} can't be negative")
        old = data.get(name) or {}
        unit = row.get("unit") or old.get("unit") or "pcs"
        if unit not in UNITS:
            return A._fail(f"{name}: unknown unit {unit}")
        if "rate" in numbers:
            parts = {p: numbers.get(p, 0.0) for p in PARTS[:3]}
            rate = numbers["rate"]
            if sum(parts.values()) > rate + 1e-6:
                return A._fail(f"{name}: the parts are more than the rate")
        else:
            parts = {**_parts(old), **numbers}
            rate = sum(parts.values())
        if rate == 0 and not row.get("unit"):
            data.pop(name, None)
        else:
            data[name] = {"rate": round(rate, 6), "unit": unit, **{p: parts[p] for p in PARTS[:3] if parts[p]}}
    return _save({KEY: data})


# ---------------------------------------------------------------- quantities

def _default_unit(element) -> str:
    for unit, classes in (("m3", VOLUMES), ("m2", AREAS), ("m", LENGTHS)):
        if any(element.is_a(c) for c in classes):
            return unit
    return "pcs"


def _type_name(element) -> str:
    t = ifcopenshell.util.element.get_type(element)
    return (t.Name if t is not None and t.Name else getattr(element, "ObjectType", None)) or element.is_a()


def _has_body(element) -> bool:
    shape = getattr(element, "Representation", None)
    return shape is not None and any(r.RepresentationIdentifier == "Body" for r in shape.Representations)


def _pieces(element) -> list:
    """What an element is measured by: its own shape, or its parts, at any depth, when it has none."""
    if _has_body(element) and not element.is_a("IfcElementAssembly"):
        return [element]
    parts = [p for rel in element.IsDecomposedBy or () for p in rel.RelatedObjects
             if p.is_a("IfcElement") and not p.is_a("IfcFeatureElement")]
    return [x for p in parts for x in _pieces(p)] if parts else [element]


def _billed() -> list:
    """What is paid for: the new elements. A stair, a roof or a curtain wall is one element; an assembly is its members."""
    from . import renovation
    from . import sequencing

    out = []
    for e, _storey in sequencing._building_elements():
        if renovation.status_of(e) in ("existing", "demolished"):
            continue
        out += _pieces(e) if e.is_a("IfcElementAssembly") else [e]
    return out


_faces_cache: dict = {"key": None, "values": {}}


def _faces(elements) -> dict[str, dict]:
    """{GlobalId: {flat, top}} in m2 from the shape: its largest flat side (a panel's face, however it is turned) and all
    that looks up (a roof's slopes)."""
    import multiprocessing

    import ifcopenshell.geom
    import numpy as np

    key = (B._model, B._current_id())
    old = _faces_cache["key"]
    if old is None or old[0] is not key[0] or old[1] != key[1]:
        _faces_cache.update(key=key, values={})
    cache = _faces_cache["values"]
    todo = [e for e in elements if e.GlobalId not in cache and getattr(e, "Representation", None)]
    if todo:
        st = ifcopenshell.geom.settings()
        st.set("use-world-coords", True)
        it = ifcopenshell.geom.iterator(st, B._model, max(1, min(8, multiprocessing.cpu_count())), include=todo)
        if it.initialize():
            while True:
                shape = it.get()
                v = np.array(shape.geometry.verts, dtype=float).reshape(-1, 3)
                t = np.array(shape.geometry.faces, dtype=int).reshape(-1, 3)
                n = np.cross(v[t[:, 1]] - v[t[:, 0]], v[t[:, 2]] - v[t[:, 0]]) / 2 if len(t) else np.zeros((0, 3))
                size = np.linalg.norm(n, axis=1)
                n, size = n[size > 1e-12], size[size > 1e-12]
                sides: dict = collections.defaultdict(float)
                for direction, a in zip(map(tuple, np.round(n / size[:, None], 2) + 0.0), size):
                    sides[direction] += float(a)
                cache[shape.guid] = {"flat": max(sides.values(), default=0.0),
                                     "top": float(size[n[:, 2] > 0.05 * size].sum()) if len(size) else 0.0}
                if not it.next():
                    break
        for e in todo:
            cache.setdefault(e.GlobalId, {})
    return cache


def _length(element) -> float | None:
    """The length in m of an element schedules have none for: its own quantity set's, a pipe's or a railing's path."""
    import ifcopenshell.util.unit

    from . import stairs

    for quantities in ifcopenshell.util.element.get_psets(element, qtos_only=True).values():
        if isinstance(value := quantities.get("Length"), (int, float)) and value > 0:
            return float(value) * ifcopenshell.util.unit.calculate_unit_scale(B._model)
    run = ifcopenshell.util.element.get_pset(element, "KIMBIM_MEP", "Length")
    if isinstance(run, (int, float)) and run > 0:
        return float(run)
    try:
        path = json.loads(ifcopenshell.util.element.get_pset(element, stairs.RAILING_PSET, "Path") or "[]")
        return sum(math.dist(a, b) for a, b in zip(path, path[1:])) or None
    except (TypeError, ValueError):
        return None


def _measure(elements: list, unit: str) -> dict[int, float | None]:
    """{entity id: quantity in metres}; None when the element has no such quantity."""
    from . import schedules as Q

    if unit == "pcs":
        return {e.id(): 1.0 for e in elements}
    pieces = {e.id(): _pieces(e) for e in elements}
    flat = {p.id(): p for ps in pieces.values() for p in ps}
    if unit == "m2":  # a curtain wall is billed by its panels; mullions have no area of their own
        for e in elements:
            if e.is_a("IfcCurtainWall"):
                pieces[e.id()] = [p for p in pieces[e.id()] if not p.is_a("IfcMember")] or pieces[e.id()]
    wanted = {"m3": ("volume",), "m2": ("net_side_area", "surface_area", "area"), "m": ("length",)}[unit]
    every = list(flat.values())
    values = {}
    for e, rec in zip(every, Q.collect_elements(every, [Q._field("quantity", n) for n in wanted])):
        name = wanted[-1]
        if unit == "m2" and e.is_a("IfcWall"):
            name = "net_side_area"
        elif unit == "m2" and any(e.is_a(c) for c in ("IfcColumn", "IfcBeam", "IfcMember")):
            name = "surface_area"  # a schedule's area is their cross-section
        v = rec["values"].get(f"quantity:{name}")
        values[e.id()] = float(v) if isinstance(v, (int, float)) and v > 0 else _length(e) if unit == "m" else None
    if unit == "m2":
        roofs = {p.id() for e in elements if e.is_a("IfcRoof") for p in pieces[e.id()]}
        panels = {p.id() for e in elements if e.is_a("IfcCurtainWall") for p in pieces[e.id()]}
        thin = [e for e in every if e.id() in roofs or e.id() in panels or any(
            e.is_a(c) for c in ("IfcCovering", "IfcPlate", "IfcSlab"))]
        faces = _faces(thin) if thin else {}
        for e in thin:
            face = faces.get(e.GlobalId, {}).get("top" if e.id() in roofs else "flat") or None
            old = values[e.id()]
            # A schedule has the footprint of a floor finish or a slab: nearly nothing for wall tiles, too little for a
            # slope. Then the face is right; else the schedule's number stays.
            if face is not None and (old is None or e.id() in roofs or e.id() in panels or face > 1.05 * old):
                values[e.id()] = face
    out: dict[int, float | None] = {}
    for i, ps in pieces.items():
        found = [values[p.id()] for p in ps]
        out[i] = None if any(v is None for v in found) else sum(found)
    return out


def _quantity(element) -> tuple[float, str]:
    """(quantity, unit) of one element in its usual unit; a count when it can't be measured (assemblies use it)."""
    unit = _default_unit(element)
    value = _measure([element], unit)[element.id()]
    if value is None and unit != "m3":
        value, unit = _measure([element], "m3")[element.id()], "m3"
    return (value, unit) if value is not None else (1.0, "pcs")


# ---------------------------------------------------------------- the bill

@dataclasses.dataclass
class Line:
    type: str
    unit: str
    parts: dict[str, float]
    ifc_class: str
    elements: list  # [(element, quantity or None)]
    quantity: float = 0.0
    costs: dict[str, float] = dataclasses.field(default_factory=dict)

    @property
    def cost(self) -> float:
        return round(sum(self.costs.values()), 2)


def _bill() -> list[Line]:
    table = _stored()
    by_type: dict[str, list] = {}
    for e in _billed():
        by_type.setdefault(_type_name(e), []).append(e)
    units = {}
    for name, elements in by_type.items():
        most = collections.Counter(_default_unit(e) for e in elements).most_common(1)[0][0]
        unit = (table.get(name) or {}).get("unit")
        units[name] = unit if unit in UNITS else most
    measured: dict[int, float | None] = {}
    for unit in UNITS:  # each unit in one go: one pass over the shapes
        measured |= _measure([e for n, es in by_type.items() if units[n] == unit for e in es], unit)
    out = []
    for name in sorted(by_type, key=str.lower):
        elements = [(e, measured[e.id()]) for e in by_type[name]]
        line = Line(name, units[name], _parts(table.get(name) or {}),
                    collections.Counter(e.is_a() for e, _q in elements).most_common(1)[0][0], elements)
        line.quantity = round(sum(q for _e, q in elements if q is not None), 3)
        line.costs = {p: round(line.quantity * v, 2) for p, v in line.parts.items()}  # the table adds up as printed
        out.append(line)
    return out


def prices(elements) -> dict[int, tuple]:
    """{entity id: (unit, price, amount)} for a schedule's price columns (D400), as in the bill: so a schedule's cost and
    the estimate are the same. No amount: it is not billed (existing, demolished, a part of another element) or it has no
    such quantity. An element whose type has no price is left out."""
    table = _stored()
    priced: dict[str, list] = collections.defaultdict(list)
    out: dict[int, tuple] = {}
    billed = {e.id() for e in _billed()} if table else set()
    for e in elements:
        entry = table.get(_type_name(e)) or {}
        rate = sum(_parts(entry).values()) if entry else 0.0
        if rate <= 0:
            continue
        out[e.id()] = (entry["unit"], rate, None)
        if e.id() in billed:
            priced[entry["unit"]].append(e)
    for unit, group in priced.items():
        for i, amount in _measure(group, unit).items():
            out[i] = (*out[i][:2], amount)
    return {i: ({"m3": "m³", "m2": "m²"}.get(unit, unit), rate, amount) for i, (unit, rate, amount) in out.items()}


def _sum(lines: list[Line]) -> dict[str, float]:
    return {p: round(sum(x.costs[p] for x in lines), 2) for p in PARTS}


def cost_estimate() -> str:
    """{rows: [{type, class, unit, quantity, labour, material, equipment, other (prices), rate, cost, costs, elements,
    unmeasured}], total, totals (by part), unpriced (types without a price), unmeasured, currency}."""
    if B._model is None:
        return A._fail("no model open")
    try:
        lines = _bill()
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    rows = [{"type": x.type, "class": x.ifc_class, "unit": x.unit, "quantity": x.quantity, **x.parts,
             "rate": round(sum(x.parts.values()), 6), "cost": x.cost, "costs": x.costs,
             "elements": [e.GlobalId for e, _q in x.elements],
             "unmeasured": [e.GlobalId for e, q in x.elements if q is None]} for x in lines]
    totals = _sum(lines)
    return B._dump({"ok": True, "rows": rows, "total": round(sum(totals.values()), 2), "totals": totals,
                    "unpriced": [r["type"] for r in rows if r["rate"] == 0],
                    "unmeasured": sum(len(r["unmeasured"]) for r in rows), "currency": _currency()})


# ---------------------------------------------------------------- cost over time

def _next(day: dt.date, period: str) -> dt.date:
    if period == "day":
        return day + dt.timedelta(days=1)
    if period == "week":
        return day + dt.timedelta(days=8 - day.isoweekday())
    return dt.date(day.year + day.month // 12, day.month % 12 + 1, 1)


def cost_over_time(period: str = "month") -> str:
    """The cost of the works in each period of the construction schedule (D411): an element's cost is spread evenly over
    the working days of the task that builds it. {periods: [{start, finish, cost, costs, cumulative}], total, unscheduled
    (the cost of elements that no task builds), currency}."""
    from . import sequencing

    if B._model is None:
        return A._fail("no model open")
    if period not in PERIODS:
        return A._fail(f"the period is one of {', '.join(PERIODS)}")
    try:
        lines = _bill()
        _schedule, calendar, rows = sequencing._load()
        spans = sequencing._spans(rows, sequencing._solve(rows, calendar)) if rows else {}
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    works: dict[tuple, dict] = {}
    unscheduled = 0.0
    for x in lines:
        if not x.quantity or not x.cost:
            continue
        for e, q in x.elements:
            if not q:
                continue
            share = {p: c * q / x.quantity for p, c in x.costs.items()}
            mine = spans.get(e.GlobalId, ())
            span = next((s for kind in ("construct", "temporary", "work") for s in mine if s[0] == kind), None)
            if span is None:
                unscheduled += sum(share.values())
                continue
            sums = works.setdefault((span[1], span[2]), dict.fromkeys(PARTS, 0.0))
            for p, c in share.items():
                sums[p] += c
    periods = []
    if works:
        first, last = min(s for s, _f in works), max(f for _s, f in works)
        day, so_far = first, 0.0
        while day <= last:
            after = _next(day, period)
            end = min(after - dt.timedelta(days=1), last)
            costs = dict.fromkeys(PARTS, 0.0)
            for (start, finish), sums in works.items():
                if finish < day or start > end:
                    continue
                whole = calendar.count(start, finish)
                part = calendar.count(max(start, day), min(finish, end)) / whole if whole else float(day <= start <= end)
                for p, c in sums.items():
                    costs[p] += c * part
            so_far += sum(costs.values())
            periods.append({"start": day, "finish": end, "cost": round(sum(costs.values()), 2),
                            "costs": {p: round(c, 2) for p, c in costs.items()}, "cumulative": round(so_far, 2)})
            day = after
    return B._dump({"ok": True, "period": period, "total": round(sum(x.cost for x in lines), 2),
                    "periods": [{**p, "start": p["start"].isoformat(), "finish": p["finish"].isoformat()} for p in periods],
                    "unscheduled": round(unscheduled, 2), "currency": _currency()})


# ---------------------------------------------------------------- IFC

_IFC_UNITS = {"m3": ("VOLUMEUNIT", "CUBIC_METRE", "IfcVolumeMeasure", "IfcQuantityVolume"),
              "m2": ("AREAUNIT", "SQUARE_METRE", "IfcAreaMeasure", "IfcQuantityArea"),
              "m": ("LENGTHUNIT", "METRE", "IfcLengthMeasure", "IfcQuantityLength")}
_CATEGORIES = {"labour": "Labor", "material": "Material", "equipment": "Equipment", "other": "Other"}


def _write_bill(f, lines: list[Line], name: str) -> None:
    import ifcopenshell.api.control
    import ifcopenshell.api.project
    import ifcopenshell.api.root

    project = f.by_type("IfcProject")[0]
    currency = _currency()
    if len(currency) == 3 and currency.isascii() and currency.isalpha() and project.UnitsInContext is not None:  # IFC asks for a code
        units = [u for u in project.UnitsInContext.Units if not u.is_a("IfcMonetaryUnit")]
        project.UnitsInContext.Units = [*units, f.create_entity("IfcMonetaryUnit", currency)]
    schedule = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCostSchedule", name=name)
    schedule.PredefinedType = "ESTIMATE"
    schedule.UpdateDate = dt.datetime.now().replace(microsecond=0).isoformat()
    ifcopenshell.api.project.assign_declaration(f, definitions=[schedule], relating_context=project)
    si: dict[str, object] = {}
    items = []
    for number, x in enumerate(lines, start=1):
        item = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCostItem", name=x.type)
        item.Identification = str(number)
        basis = None
        if x.unit == "pcs":
            quantity = f.create_entity("IfcQuantityCount", Name="Count")
            quantity[3] = int(x.quantity) if f.schema.startswith("IFC4X3") else float(x.quantity)
        else:
            kind, unit_name, measure, cls = _IFC_UNITS[x.unit]
            unit = si.get(x.unit) or f.create_entity("IfcSIUnit", UnitType=kind, Name=unit_name)
            si[x.unit] = unit
            # its own unit: the file's may be another one (cubic feet)
            quantity = f.create_entity(cls, Name=cls[len("IfcQuantity"):], Unit=unit)
            quantity[3] = x.quantity
            basis = (measure, unit)
        item.CostQuantities = [quantity]

        def value(amount: float, category: str | None = None):
            v = f.create_entity("IfcCostValue", Category=category, AppliedValue=f.create_entity("IfcMonetaryMeasure", amount))
            if basis is not None:
                v.UnitBasis = f.create_entity("IfcMeasureWithUnit", f.create_entity(basis[0], 1.0), basis[1])
            return v

        whole = value(round(sum(x.parts.values()), 6))
        split = [value(v, _CATEGORIES[p]) for p, v in x.parts.items() if v]
        if split:
            whole.ArithmeticOperator = "ADD"
            whole.Components = split
        item.CostValues = [whole]
        ifcopenshell.api.control.assign_control(f, relating_control=item,
                                                related_objects=[f.by_guid(e.GlobalId) for e, _q in x.elements])
        items.append(item)
    if items:
        ifcopenshell.api.control.assign_control(f, relating_control=schedule, related_objects=items)


def export_cost_ifc(path: str, name: str = "") -> str:
    """Write a copy of the model with the bill in it: an IfcCostSchedule with an IfcCostItem for each type (its quantity,
    its price with the parts, and its elements). The open model does not change."""
    if B._model is None:
        return A._fail("no model open")
    if not isinstance(path, str) or not path.strip():
        return A._fail("no export path given")
    if B._model.schema == "IFC2X3":
        return A._fail("IFC2X3 has no place for quantities and prices on a cost item: the cost export needs an IFC4 model")
    folder = tempfile.mkdtemp(prefix="kimbim-cost-")
    try:
        lines = _bill()
        if not lines:
            return A._fail("there is nothing to price in the model")
        copy = os.path.join(folder, "model.ifc")
        B._model.write(copy)
        f = ifcopenshell.open(copy)
        _write_bill(f, lines, name or "Cost estimate")
        f.write(path)
    except Exception as ex:  # noqa: BLE001
        return A._fail(f"{type(ex).__name__}: {ex}")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return B._dump({"ok": True, "path": path, "items": len(lines), "total": round(sum(x.cost for x in lines), 2),
                    "unpriced": [x.type for x in lines if not sum(x.parts.values())],
                    "unmeasured": sum(q is None for x in lines for _e, q in x.elements)})
