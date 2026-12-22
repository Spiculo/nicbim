# SPDX-License-Identifier: GPL-3.0-or-later
"""Reinforcing bars (W3.1-W3.3): straight, hooked and stirrup bars with a diameter, mark,
bar schedule and bending schedule.

A bar is an ``IfcReinforcingBar`` aggregated to its host element, with a round body and
``KIMBIM_Rebar`` values (host, mark, diameter, cover, shape, length). The schedule groups bars by
mark, diameter and shape and reports count, total length and weight. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import layers
from . import materials
from . import renovation

PSET = "KIMBIM_Rebar"
STEEL_DENSITY = 7850.0  # kg/m3


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _set_bar_attributes(bar, diameter, length):
    area = math.pi * (diameter / 2.0) ** 2
    for attr, value in (("SteelGrade", "B500B"), ("NominalDiameter", diameter),
                        ("CrossSectionArea", area), ("BarLength", length),
                        ("PredefinedType", "MAIN"), ("BarSurface", "TEXTURED")):
        if hasattr(bar, attr):
            try:
                setattr(bar, attr, value)
            except Exception:  # an enum this schema does not have
                pass


def _add_bar(f, host, points, matrix, diameter, cover, shape, mark, material, bends, segments):
    """Create one bar: a straight one as an extruded circle, a bent one or stirrup as a swept tube
    along `points` (local coordinates). Adds the pset, material, layer and renovation stamp."""
    bar = ifcopenshell.api.root.create_entity(f, ifc_class="IfcReinforcingBar",
                                              name=f"Rebar {mark}".strip())
    length = float(sum(segments))
    _set_bar_attributes(bar, diameter, length)
    if shape == "straight":
        origin = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
        circle = f.createIfcCircleProfileDef("AREA", None, origin, diameter / 2.0)
        representation = ifcopenshell.api.geometry.add_profile_representation(
            f, context=A._body_context(), profile=circle, depth=length)
    else:  # one extruded cylinder per segment: the iterator handles these, not swept disks
        origin = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
        circle = f.createIfcCircleProfileDef("AREA", None, origin, diameter / 2.0)
        items = []
        for a, b in zip(points, points[1:]):
            a, b = np.array(a, dtype=float), np.array(b, dtype=float)
            span = float(np.linalg.norm(b - a))
            if span < 1e-9:
                continue
            z_axis = (b - a) / span
            reference = (np.array([0.0, 0.0, 1.0]) if abs(z_axis[2]) < 0.9
                         else np.array([1.0, 0.0, 0.0]))
            x_axis = np.cross(reference, z_axis)
            x_axis /= np.linalg.norm(x_axis)
            position = f.createIfcAxis2Placement3D(
                f.createIfcCartesianPoint(tuple(float(v) for v in a)),
                f.createIfcDirection(tuple(float(v) for v in z_axis)),
                f.createIfcDirection(tuple(float(v) for v in x_axis)))
            items.append(f.createIfcExtrudedAreaSolid(
                circle, position, f.createIfcDirection((0.0, 0.0, 1.0)), span))
        representation = f.createIfcShapeRepresentation(
            A._body_context(), "Body", "SweptSolid", items)
    ifcopenshell.api.geometry.assign_representation(f, product=bar, representation=representation)
    ifcopenshell.api.geometry.edit_object_placement(f, product=bar, matrix=matrix, is_si=True)
    ifcopenshell.api.aggregate.assign_object(f, products=[bar], relating_object=host)
    pset = ifcopenshell.api.pset.add_pset(f, product=bar, name=PSET)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
        "Host": host.GlobalId, "Mark": mark, "Diameter": diameter, "Cover": cover,
        "Shape": shape, "Length": length, "Material": material, "Bends": bends,
        "Segments": json.dumps([round(float(s), 6) for s in segments])})
    if material:
        ifcopenshell.api.material.assign_material(
            f, products=[bar], material=materials.ensure(material, f))
    layers.assign_active(bar)
    renovation.stamp_new(bar)
    return bar


def create_rebar(host_guid: str, x1, y1, z1, x2, y2, z2, diameter=0.016, cover=0.03,
                 shape="straight", mark="", material="Steel", bend=None) -> str:
    """A reinforcing bar between two world points, aggregated to its host. `shape` is straight,
    L (one end hook) or U (both end hooks); `bend` is the hook direction (default up). One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the bar needs a host element")
    try:
        start = np.array([float(x1), float(y1), float(z1)])
        end = np.array([float(x2), float(y2), float(z2)])
        diameter, cover = float(diameter), float(cover)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    main = float(np.linalg.norm(end - start))
    if main < 0.05:
        return _fail("the bar is too short")
    if not 0.004 <= diameter <= 0.1:
        return _fail("the bar diameter must be between 4 mm and 10 cm")
    if not 0.0 <= cover <= 0.2:
        return _fail("the cover must be between 0 and 20 cm")
    shape = str(shape or "straight").strip()
    if shape not in ("straight", "L", "U"):
        return _fail("the bar shape is straight, L or U")
    material = (material or "").strip()
    axis = (end - start) / main
    reference = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    x_axis = np.cross(reference, axis)
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.cross(axis, x_axis)
    matrix = np.eye(4)
    matrix[:3, 0], matrix[:3, 1], matrix[:3, 2], matrix[:3, 3] = x_axis, y_axis, axis, start
    hook = max(12.0 * diameter, 0.06)
    if shape == "straight":
        points = [(0.0, 0.0, 0.0), (0.0, 0.0, main)]
        segments = [main]
        bends = 0
    else:
        try:
            direction = np.array([float(v) for v in (bend if bend is not None else (0.0, 0.0, 1.0))])
        except (TypeError, ValueError) as ex:
            return _fail(f"bad bend direction: {ex}")
        length = float(np.linalg.norm(direction))
        if length < 1e-9:
            return _fail("the bend direction has no length")
        side = float(np.dot(direction / length, y_axis))
        if abs(side) < 0.2:
            return _fail("the bend direction must not run along the bar")
        hook *= 1.0 if side > 0 else -1.0
        if shape == "L":
            points = [(0.0, 0.0, 0.0), (0.0, 0.0, main), (0.0, hook, main)]
            segments = [main, abs(hook)]
            bends = 1
        else:
            points = [(0.0, hook, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, main), (0.0, hook, main)]
            segments = [abs(hook), main, abs(hook)]
            bends = 2
    made = {}

    def action():
        made["bar"] = _add_bar(B._model, host, points, matrix, diameter, cover, shape, mark,
                               material, bends, segments)
        return 1, [made["bar"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["bar"].GlobalId, "length": round(sum(segments), 3),
                    "diameter": diameter, "mark": mark, "shape": shape, "bends": bends})


def create_stirrup(host_guid: str, x, y, z, width, height, diameter=0.012, cover=0.03,
                   mark="", material="Steel", plane="xy") -> str:
    """A closed rectangular stirrup centred at (x, y, z) in the xy, xz or yz plane. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the stirrup needs a host element")
    try:
        x, y, z = float(x), float(y), float(z)
        width, height = float(width), float(height)
        diameter, cover = float(diameter), float(cover)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.05 <= width <= 20.0 or not 0.05 <= height <= 20.0:
        return _fail("a stirrup is between 5 cm and 20 m each way")
    if not 0.004 <= diameter <= 0.1:
        return _fail("the bar diameter must be between 4 mm and 10 cm")
    if not 0.0 <= cover <= 0.2:
        return _fail("the cover must be between 0 and 20 cm")
    plane = str(plane or "xy").strip().lower()
    axes = {"xy": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            "xz": ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0)),
            "yz": ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))}
    if plane not in axes:
        return _fail("the stirrup plane is xy, xz or yz")
    x_axis, y_axis, z_axis = (np.array(v, dtype=float) for v in axes[plane])
    matrix = np.eye(4)
    matrix[:3, 0], matrix[:3, 1], matrix[:3, 2], matrix[:3, 3] = x_axis, y_axis, z_axis, [x, y, z]
    hw, hh = width / 2.0, height / 2.0
    points = [(-hw, -hh, 0.0), (hw, -hh, 0.0), (hw, hh, 0.0), (-hw, hh, 0.0), (-hw, -hh, 0.0)]
    segments = [width, height, width, height]
    made = {}

    def action():
        made["bar"] = _add_bar(B._model, host, points, matrix, diameter, cover, "stirrup", mark,
                               (material or "").strip(), 4, segments)
        return 1, [made["bar"].GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["bar"].GlobalId, "length": round(sum(segments), 3),
                    "width": width, "height": height, "mark": mark, "plane": plane})


def create_rebar_set(host_guid: str, x1, y1, z1, x2, y2, z2, dx, dy, dz,
                     count=0, spacing=0.0, diameter=0.016, cover=0.03,
                     shape="straight", mark="", material="Steel") -> str:
    """A set of parallel straight bars. Each bar is offset from the first by (dx, dy, dz).
    Give a count, or a spacing to fit the offset length. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the bars need a host element")
    try:
        values = [float(v) for v in (x1, y1, z1, x2, y2, z2, dx, dy, dz, spacing or 0.0)]
        count = int(count or 0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    x1, y1, z1, x2, y2, z2, dx, dy, dz, spacing = values
    offset = math.sqrt(dx * dx + dy * dy + dz * dz)
    if count <= 0:
        if spacing <= 0.0 or offset <= 1e-9:
            return _fail("give a bar count, or a spacing and a set offset")
        count = int(offset / spacing + 1e-6) + 1
    if not 1 <= count <= 200:
        return _fail("a set needs 1 to 200 bars")
    if count > 1 and offset < 1e-9:
        return _fail("a set of more than one bar needs an offset")
    if spacing and not 0.02 <= spacing <= 5.0:
        return _fail("the spacing must be between 2 cm and 5 m")
    from . import console

    guids = []
    try:
        with console.edit():
            for index in range(count):
                step = index
                result = json.loads(create_rebar(
                    host_guid, x1 + dx * step, y1 + dy * step, z1 + dz * step,
                    x2 + dx * step, y2 + dy * step, z2 + dz * step,
                    diameter, cover, shape, mark, material))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the bar")
                guids.append(result["guid"])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": guids, "count": len(guids), "mark": mark,
                    "spacing": spacing})


def create_area_reinforcement(host_guid: str, x, y, z, width, depth, spacing_x=0.2,
                              spacing_y=0.2, diameter=0.012, cover=0.03, angle=0.0,
                              mark="", material="Steel") -> str:
    """Two orthogonal sets of straight bars over a rectangular area. The bars run along the
    width and the depth, clipped to the rectangle. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the reinforcement needs a host element")
    try:
        x, y, z, width, depth, spacing_x, spacing_y, angle = (
            float(v) for v in (x, y, z, width, depth, spacing_x, spacing_y, angle or 0.0))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.1 <= width <= 100.0 or not 0.1 <= depth <= 100.0:
        return _fail("the reinforced area must be between 10 cm and 100 m each way")
    if not 0.05 <= spacing_x <= 2.0 or not 0.05 <= spacing_y <= 2.0:
        return _fail("the bar spacing must be between 5 cm and 2 m")
    count_x = int(width / spacing_x + 1e-6) + 1
    count_y = int(depth / spacing_y + 1e-6) + 1
    if count_x + count_y > 400:
        return _fail("that spacing needs more than 400 bars; use a wider spacing")
    c, s = math.cos(angle), math.sin(angle)

    def world(u, v):
        return x + u * c - v * s, y + u * s + v * c

    from . import console

    guids = []
    try:
        with console.edit():
            for index in range(count_y):
                u0, v0 = world(0.0, index * spacing_y)
                u1, v1 = world(width, index * spacing_y)
                result = json.loads(create_rebar(host_guid, u0, v0, z, u1, v1, z,
                                                 diameter, cover, "straight", mark, material))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the bar")
                guids.append(result["guid"])
            for index in range(count_x):
                u0, v0 = world(index * spacing_x, 0.0)
                u1, v1 = world(index * spacing_x, depth)
                result = json.loads(create_rebar(host_guid, u0, v0, z, u1, v1, z,
                                                 diameter, cover, "straight", mark, material))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the bar")
                guids.append(result["guid"])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": guids, "count": len(guids), "mark": mark,
                    "bars_x": count_y, "bars_y": count_x})


def create_path_reinforcement(host_guid: str, points_json: str, diameter=0.016, cover=0.03,
                              mark="", material="Steel") -> str:
    """Straight bars along each segment of a 3D path. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the reinforcement needs a host element")
    try:
        points = [[float(v) for v in point[:3]] for point in json.loads(points_json)]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if len(points) < 2 or any(len(point) < 3 for point in points):
        return _fail("a path needs at least two 3D points")
    from . import console

    guids, total = [], 0.0
    try:
        with console.edit():
            for start, end in zip(points, points[1:]):
                result = json.loads(create_rebar(host_guid, *start, *end,
                                                 diameter, cover, "straight", mark, material))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the bar")
                guids.append(result["guid"])
                total += float(result.get("length") or 0.0)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": guids, "count": len(guids), "mark": mark,
                    "length": round(total, 3)})


def rebar(host_guid: str = "") -> str:
    """Every bar, or the bars of one host."""
    if B._model is None:
        return B._dump({"ok": True, "bars": []})
    out = []
    for bar in B._model.by_type("IfcReinforcingBar"):
        data = ifcopenshell.util.element.get_pset(bar, PSET) or {}
        if not data or (host_guid and data.get("Host") != host_guid):
            continue
        try:
            segments = json.loads(data.get("Segments") or "[]")
        except ValueError:
            segments = []
        out.append({"guid": bar.GlobalId, "host": data.get("Host") or "", "mark": data.get("Mark") or "",
                    "diameter": data.get("Diameter"), "cover": data.get("Cover"),
                    "shape": data.get("Shape") or "straight", "length": data.get("Length"),
                    "bends": int(data.get("Bends") or 0), "segments": segments,
                    "material": data.get("Material") or ""})
    return B._dump({"ok": True, "bars": out})


def rebar_schedule(host_guid: str = "") -> str:
    """Bars grouped by mark, diameter and shape with count, total length and weight."""
    data = json.loads(rebar(host_guid))
    if not data.get("ok"):
        return B._dump(data)
    groups, bending = {}, {}
    for bar in data.get("bars", []):
        key = (bar.get("mark") or "", float(bar.get("diameter") or 0.0), bar.get("shape") or "straight")
        row = groups.setdefault(key, {"mark": key[0], "diameter": key[1], "shape": key[2],
                                      "bends": int(bar.get("bends") or 0),
                                      "count": 0, "length": 0.0, "weight": 0.0})
        length = float(bar.get("length") or 0.0)
        area = math.pi * (key[1] / 2.0) ** 2
        row["count"] += 1
        row["length"] += length
        row["weight"] += area * length * STEEL_DENSITY
        segments = [round(float(v), 3) for v in bar.get("segments") or []]
        bend_key = (bar.get("shape") or "straight", tuple(segments))
        bent = bending.setdefault(bend_key, {"shape": bend_key[0], "segments": segments,
                                             "bends": int(bar.get("bends") or 0), "count": 0})
        bent["count"] += 1
    rows = sorted(groups.values(), key=lambda row: (row["mark"], row["diameter"]))
    bent_rows = sorted(bending.values(), key=lambda row: (row["shape"], row["segments"]))
    totals = {"count": sum(row["count"] for row in rows),
              "length": round(sum(row["length"] for row in rows), 3),
              "weight": round(sum(row["weight"] for row in rows), 3),
              "bends": sum(row["bends"] * row["count"] for row in bent_rows)}
    return B._dump({"ok": True, "rows": [{**row, "length": round(row["length"], 3),
                                          "weight": round(row["weight"], 3)} for row in rows],
                    "bending": bent_rows, "totals": totals})


def delete_rebar(guid: str) -> str:
    """Remove a bar. One undo step."""
    bar = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(bar, PSET) if bar is not None else {}
    if not data:
        return _fail("not a reinforcing bar")

    def action():
        A._remove_products([bar])
        return 1, [bar.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
