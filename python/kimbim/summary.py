# SPDX-License-Identifier: GPL-3.0-or-later
"""What the Properties panel says first about the selection (D391): its type and level, and its measured
quantities (length, perimeter, areas, volume), added up over the selected elements.

The numbers are the schedules' (kimbim.schedules), so the panel and a schedule never disagree: the element's
quantity set, else its parameters, else its shape. Values are in metres, m² and m³; the app shows them in the
project's units.
"""
from __future__ import annotations

import math

import ifcopenshell.util.element

from . import queries, schedules

# Per kind of element, the quantities in the order shown. Lengths the Dimensions group has are not repeated.
SHOWN = {
    "IfcWall": ("net_side_area", "gross_side_area", "opening_area", "volume"),
    "IfcSlab": ("area", "gross_area", "opening_area", "perimeter", "volume"),
    "IfcSpace": ("area", "perimeter", "height", "volume"),
    "IfcCovering": ("area", "perimeter", "thickness", "volume"),
    "IfcDoor": ("area", "perimeter"),
    "IfcWindow": ("area", "perimeter"),
    "IfcColumn": ("section_area", "surface_area", "volume"),
    "IfcBeam": ("section_area", "surface_area", "volume"),
    "": ("height", "surface_area", "volume"),
}
KINDS = {"section_area": ("area", False), "surface_area": ("area", True)}  # beside schedules.QUANTITIES
ALIASES = {"section_area": "area"}  # a column's `area` is its section
MAX_SHAPES = 60  # larger selections are not tessellated: only what the parameters give
MAX_ELEMENTS = 3000  # a larger selection shows no quantities (the schedules do)


def _drafting(e) -> dict | None:
    """Length, area and perimeter of a 2D shape; None when `e` is not one."""
    from . import annotations as N
    from . import drafting as D

    data = N._read(e)
    if data is None or data[0] not in D.KINDS:
        return None
    extra = N.extra_of(e)
    kind, closed = data[0], bool(extra.get("Closed"))
    points, bulges = data[2], D._bulges(extra)
    length = sum(math.dist(a, b) for curve in D.outline(kind, points, closed, bulges) for a, b in zip(curve, curve[1:]))
    ring = D.closed_polygon(kind, points, closed, bulges)
    return {"area": D.area(ring), "perimeter": length} if ring else {"length": length}


def _kind(name: str) -> tuple[str, bool]:
    return KINDS.get(name) or schedules.QUANTITIES[name]


def _surface_areas(elements) -> dict:
    """{guid: m²} of the faces of these elements' bodies."""
    import ifcopenshell.geom
    import ifcopenshell.util.shape as S

    out = {}
    settings = ifcopenshell.geom.settings()
    for e in elements:
        if getattr(e, "Representation", None) is None:
            continue
        try:
            out[e.GlobalId] = float(S.get_area(ifcopenshell.geom.create_shape(settings, e).geometry))
        except Exception:  # noqa: BLE001  (no body, or one the kernel refuses: no area)
            pass
    return out


def quantities(elements) -> list[dict]:
    """[{key, kind, value, varies, total}]: `total` when the value is the sum of several elements. A quantity
    only some of the elements have is left out, so a total never hides a missing part."""
    if not elements or len(elements) > MAX_ELEMENTS:
        return []
    per: list[dict] = []
    order: list[str] = []
    solid = []
    for e in elements:
        flat = _drafting(e) if e.is_a("IfcAnnotation") else None
        if e.is_a("IfcAnnotation") and flat is None:
            return []  # text, dimensions, markers: nothing to measure
        per.append(flat or {})
        if flat is None:
            solid.append(e)
        order += [k for k in (flat or SHOWN[schedules._family(e)]) if k not in order]
    if solid:
        names = {ALIASES.get(k, k) for e in solid for k in SHOWN[schedules._family(e)]} - {"surface_area"}
        shapes = len(solid) <= MAX_SHAPES
        records = schedules.collect_elements(solid, [schedules._field("quantity", n) for n in sorted(names)],
                                             geometry=shapes)
        wanted = [e for e in solid if "surface_area" in SHOWN[schedules._family(e)]]
        faces = _surface_areas(wanted) if shapes else {}
        found = {r["guid"]: r["values"] for r in records}
        for e, values in zip(elements, per):
            if e.GlobalId not in found:
                continue
            for k in SHOWN[schedules._family(e)]:
                v = faces.get(e.GlobalId) if k == "surface_area" else found[e.GlobalId].get(
                    f"quantity:{ALIASES.get(k, k)}")
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    values[k] = float(v)
    out = []
    for key in order:
        values = [v.get(key) for v in per]
        if any(v is None for v in values):
            continue
        if key == "opening_area" and not any(values):
            continue  # no openings: net and gross say it all
        kind, summed = _kind(key)
        same = all(abs(v - values[0]) < 1e-6 for v in values)
        total = summed and len(values) > 1
        out.append({"key": key, "kind": kind, "value": round(sum(values), 6) if total else round(values[0], 6) if same
                    else None, "varies": not total and not same, "total": total})
    keys = {r["key"]: r["value"] for r in out}
    for net, gross in (("net_side_area", "gross_side_area"), ("area", "gross_area")):
        if gross in keys and keys.get(net) == keys[gross] and "opening_area" not in keys:
            out = [r for r in out if r["key"] != gross]  # the same number twice
    return out


def _shared(values: list) -> dict:
    same = all(v == values[0] for v in values)
    return {"value": values[0] if same else None, "varies": not same}


def heading(elements) -> dict:
    """{type, level}: each {value, varies}; an empty value when the elements have none."""
    types, levels = [], []
    for e in elements:
        t = ifcopenshell.util.element.get_type(e)
        types.append((t.Name or "") if t is not None else (getattr(e, "ObjectType", None) or ""))
        host = queries._filled_host(e) if e.is_a("IfcDoor") or e.is_a("IfcWindow") else None
        storey = schedules._level(e) or (schedules._level(host) if host is not None else None)
        levels.append((storey.Name or "") if storey is not None else "")
    return {"type_name": _shared(types), "level": _shared(levels)}
