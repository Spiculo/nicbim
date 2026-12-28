# SPDX-License-Identifier: GPL-3.0-or-later
"""Cost estimating (5D, D213): rates per type name and a bill of quantities.

Quantities are the schedules' (the element's Qto_ sets, else its parameters, else its geometry), in the unit of
the type's rate: m³, m², m or pieces (D400). Rates are kept in the project's `cost_rates` setting, so the
estimate travels with the model and versions with it.
"""
from __future__ import annotations

import json

import ifcopenshell.util.element

from . import app_bridge as B
from . import authoring as A

KEY = "cost_rates"
UNITS = ("m3", "m2", "m", "pcs")
COUNTED = ("IfcDoor", "IfcWindow", "IfcFurniture", "IfcFurnishingElement", "IfcSanitaryTerminal",
           "IfcElectricAppliance", "IfcLightFixture", "IfcBuildingElementProxy", "IfcGeographicElement")


def _stored() -> dict:
    from . import settings as S

    data = S.current().get(KEY, {})
    return dict(data) if isinstance(data, dict) else {}


def _unit_for(element) -> str:
    if element.is_a() in COUNTED:
        return "pcs"
    if element.is_a("IfcSpace"):
        return "m2"
    if element.is_a() in ("IfcWall", "IfcSlab", "IfcRoof", "IfcColumn", "IfcBeam", "IfcStair",
                          "IfcRamp", "IfcCurtainWall"):
        return "m3"
    return "pcs"


FIELDS = [{"source": "quantity", "name": n} for n in ("volume", "area", "net_side_area", "surface_area", "length")]


def _amount(element, unit: str, values: dict) -> float | None:
    """How much of `unit` an element is, from its schedule quantities (metres): the side of a wall, the plan of
    a slab, the slope of a roof, the faces of a column or beam."""
    def first(*names):
        return next((float(v) for n in names if isinstance(v := values.get(f"quantity:{n}"), (int, float)) and v > 0), None)

    if unit == "pcs":
        return 1.0
    if unit == "m3":
        return first("volume")
    if unit == "m":
        return first("length") or _mep_length(element)
    if element.is_a("IfcWall"):
        return first("net_side_area")
    if element.is_a("IfcColumn") or element.is_a("IfcBeam") or element.is_a("IfcMember"):
        return first("surface_area")  # their "area" is the section's
    return first("area", "surface_area")


def _mep_length(element) -> float | None:
    v = (ifcopenshell.util.element.get_pset(element, "KIMBIM_MEP") or {}).get("Length")
    return float(v) if isinstance(v, (int, float)) and v > 0 else None


def rate_name(element, element_type=None) -> str:
    """The name an element's rate goes by: its type's, else its class."""
    t = element_type if element_type is not None else ifcopenshell.util.element.get_type(element)
    return t.Name if t is not None and t.Name else element.is_a()


def priced(element, values: dict, element_type=None) -> tuple:
    """(unit, price, amount) of an element with a rate, from its schedule quantities; (None, None, None) without."""
    entry = _stored().get(rate_name(element, element_type)) or {}
    rate = float(entry.get("rate") or 0.0)
    if rate <= 0:
        return None, None, None
    unit = entry.get("unit") or "pcs"
    return {"m3": "m³", "m2": "m²"}.get(unit, unit), rate, _amount(element, unit, values)


def cost_estimate(units_json: str = "") -> str:
    """{rows: [{type, unit, quantity, rate, cost}], total, types: [{name, unit, rate}]}. A type is measured in
    its rate's unit, or in the one `units_json` ({type: unit}) gives."""
    from . import schedules as Sch

    if B._model is None:
        return A._fail("no model open")
    try:
        asked = json.loads(units_json) if units_json else {}
    except ValueError:
        asked = None
    if not isinstance(asked, dict) or any(u not in UNITS for u in asked.values()):
        return A._fail("bad units")
    table = _stored()
    elements = [e for e in B._model.by_type("IfcProduct")
                if e.is_a() not in ("IfcOpeningElement", "IfcAnnotation", "IfcGrid") and not e.is_a("IfcSpatialElement")
                and not e.is_a("IfcSpatialStructureElement") and not e.is_a("IfcPort") and not e.is_a("IfcStructuralItem")
                and not e.is_a("IfcStructuralActivity")]
    grouped: dict[tuple[str, str], float] = {}
    for element, rec in zip(elements, Sch.collect_elements(elements, FIELDS)):
        name = rate_name(element)
        unit = asked.get(name) or (table.get(name) or {}).get("unit") or _unit_for(element)
        amount = _amount(element, unit, rec["values"])
        if amount is None:
            if name in asked or name in table:
                amount = 0.0  # it has no such quantity: the price would be wrong with another
            else:
                unit, amount = "pcs", 1.0
        grouped[(name, unit)] = grouped.get((name, unit), 0.0) + amount
    rows, types, total = [], [], 0.0
    for (name, unit), quantity in sorted(grouped.items()):
        rate = float((table.get(name) or {}).get("rate") or 0.0)
        cost = quantity * rate
        rows.append({"type": name, "unit": unit, "quantity": round(quantity, 3), "rate": rate,
                     "cost": round(cost, 2)})
        types.append({"name": name, "unit": unit, "rate": rate})
        total += cost
    return B._dump({"ok": True, "rows": rows, "types": types, "total": round(total, 2)})


def set_cost_rates(changes_json: str) -> str:
    """Set rates from [{type, rate, unit}]; a zero rate removes the entry."""
    from . import settings as S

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
        try:
            rate = float(row.get("rate") or 0.0)
        except (TypeError, ValueError):
            return A._fail(f"{name}: the rate is a number")
        if rate < 0:
            return A._fail(f"{name}: the rate can't be negative")
        unit = row.get("unit") or "pcs"
        if unit not in UNITS:
            return A._fail(f"{name}: unknown unit {unit}")
        if rate == 0:
            data.pop(name, None)
        else:
            data[name] = {"rate": rate, "unit": unit}
    return S.set_project_settings(json.dumps({KEY: data}))
