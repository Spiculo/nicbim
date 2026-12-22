# SPDX-License-Identifier: GPL-3.0-or-later
"""Foundations (W3.4): pad, strip and raft footings as ``IfcFooting`` elements.

A pad is a rectangle at a point, a strip a rectangle along a line, and a raft a closed polygon. Each
footing is a slab of constant thickness whose top sits on the level; the kind, sizes and material are
kept in ``KIMBIM_Foundation``. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import layers
from . import materials
from . import renovation

PSET = "KIMBIM_Foundation"
KINDS = ("pad", "strip", "raft")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _area(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1]
                   - points[(i + 1) % n][0] * points[i][1] for i in range(n))) / 2


def _storey(storey_guid: str):
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return None
    return storey


def _make(storey, points, kind: str, predefined: str, thickness: float, material: str,
          width=None, depth=None, length=None) -> str:
    made = {}

    def action():
        f = B._model
        footing = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFooting",
                                                      name=f"{kind.title()} foundation")
        try:
            footing.PredefinedType = predefined
        except Exception:  # IFC2X3 has no raft value
            footing.ObjectType = kind.title()
        if kind == "raft":
            footing.ObjectType = "Raft foundation"
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=A._body_context(), depth=thickness,
            polyline=[(float(x), float(y)) for x, y in points])
        ifcopenshell.api.geometry.assign_representation(f, product=footing, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = A._elevation(storey) - thickness
        ifcopenshell.api.geometry.edit_object_placement(f, product=footing, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[footing], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=footing, name=PSET)
        properties = {"Kind": kind, "Thickness": thickness, "Material": material,
                      "Area": round(_area(points), 3),
                      "Footprint": json.dumps([[round(float(x), 6), round(float(y), 6)]
                                               for x, y in points])}
        if width is not None:
            properties["Width"] = width
        if depth is not None:
            properties["Depth"] = depth
        if length is not None:
            properties["Length"] = length
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=properties)
        if material:
            ifcopenshell.api.material.assign_material(
                f, products=[footing], material=materials.ensure(material, f))
        layers.assign_active(footing)
        renovation.stamp_new(footing)
        made["guid"] = footing.GlobalId
        return 1, [footing.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "kind": kind,
                    "area": round(_area(points), 3), "thickness": thickness})


def create_pad_foundation(storey_guid: str, x, y, width=1.5, depth=1.5, thickness=0.4,
                          material="") -> str:
    """A rectangular pad footing centred on (x, y). One undo step."""
    storey = _storey(storey_guid)
    if storey is None:
        return _fail("unknown level")
    try:
        x, y, width, depth, thickness = (float(v) for v in (x, y, width, depth, thickness))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.1 <= width <= 20.0 or not 0.1 <= depth <= 20.0:
        return _fail("the pad is between 10 cm and 20 m")
    if not 0.05 <= thickness <= 3.0:
        return _fail("the footing thickness is between 5 cm and 3 m")
    points = [(x - width / 2, y - depth / 2), (x + width / 2, y - depth / 2),
              (x + width / 2, y + depth / 2), (x - width / 2, y + depth / 2)]
    return _make(storey, points, "pad", "PAD_FOOTING", thickness, (material or "").strip(),
                 width=width, depth=depth)


def create_strip_foundation(storey_guid: str, x1, y1, x2, y2, width=0.6, thickness=0.4,
                            material="") -> str:
    """A strip footing along a line. One undo step."""
    storey = _storey(storey_guid)
    if storey is None:
        return _fail("unknown level")
    try:
        x1, y1, x2, y2, width, thickness = (float(v) for v in (x1, y1, x2, y2, width, thickness))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    length = math.dist((x1, y1), (x2, y2))
    if length < 0.1:
        return _fail("the strip is too short")
    if not 0.1 <= width <= 5.0:
        return _fail("the strip width is between 10 cm and 5 m")
    if not 0.05 <= thickness <= 3.0:
        return _fail("the footing thickness is between 5 cm and 3 m")
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    nx, ny = -uy * width / 2.0, ux * width / 2.0
    points = [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)]
    return _make(storey, points, "strip", "STRIP_FOOTING", thickness, (material or "").strip(),
                 width=width, length=length)


def create_raft_foundation(storey_guid: str, points_json: str, thickness=0.4, material="") -> str:
    """A raft footing from a closed polygon. One undo step."""
    storey = _storey(storey_guid)
    if storey is None:
        return _fail("unknown level")
    try:
        points = [(float(p[0]), float(p[1])) for p in json.loads(points_json)]
        thickness = float(thickness)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if len(points) < 3:
        return _fail("a raft needs at least three points")
    if not 0.05 <= thickness <= 3.0:
        return _fail("the footing thickness is between 5 cm and 3 m")
    if _area(points) < 1e-6:
        return _fail("the raft has no area")
    return _make(storey, points, "raft", "PAD_FOOTING", thickness, (material or "").strip())


def foundations(storey_guid: str = "") -> str:
    """Every footing, or the footings on one level, with their kind, sizes and material."""
    if B._model is None:
        return B._dump({"ok": True, "foundations": []})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    out = []
    for footing in B._model.by_type("IfcFooting"):
        data = ifcopenshell.util.element.get_pset(footing, PSET) or {}
        if not data:
            continue
        container = ifcopenshell.util.element.get_container(footing)
        if storey is not None and container != storey:
            continue
        out.append({"guid": footing.GlobalId, "kind": data.get("Kind") or "",
                    "area": data.get("Area"), "thickness": data.get("Thickness"),
                    "width": data.get("Width"), "depth": data.get("Depth"),
                    "length": data.get("Length"), "material": data.get("Material") or "",
                    "level": container.Name if container is not None else ""})
    return B._dump({"ok": True, "foundations": out})


def foundation_schedule(storey_guid: str = "") -> str:
    """Footings grouped by kind, size and material with count, plan area and concrete volume."""
    data = json.loads(foundations(storey_guid))
    if not data.get("ok"):
        return B._dump(data)
    groups = {}
    for row in data.get("foundations", []):
        key = (row.get("kind") or "", round(float(row.get("width") or 0.0), 3),
               round(float(row.get("depth") or 0.0), 3), round(float(row.get("length") or 0.0), 3),
               round(float(row.get("thickness") or 0.0), 3), row.get("material") or "")
        group = groups.setdefault(key, {"kind": key[0], "width": key[1], "depth": key[2],
                                       "length": key[3], "thickness": key[4], "material": key[5],
                                       "count": 0, "area": 0.0, "volume": 0.0})
        area = float(row.get("area") or 0.0)
        group["count"] += 1
        group["area"] += area
        group["volume"] += area * float(row.get("thickness") or 0.0)
    rows = [{**group, "area": round(group["area"], 3), "volume": round(group["volume"], 3)}
            for group in sorted(groups.values(), key=lambda r: (r["kind"], r["width"], r["depth"],
                                                               r["length"], r["thickness"],
                                                               r["material"]))]
    totals = {"count": sum(row["count"] for row in rows),
              "area": round(sum(row["area"] for row in rows), 3),
              "volume": round(sum(row["volume"] for row in rows), 3)}
    return B._dump({"ok": True, "rows": rows, "totals": totals})


def reinforce_foundation(host_guid: str, cover=0.05, diameter=0.016, spacing=0.2,
                         mark="", material="Steel", direction="bottom") -> str:
    """A bottom, top or both-face bar mesh over the footing footprint. One undo step."""
    if B._model is None:
        return _fail("no model open")
    footing = A._by_guid(host_guid)
    data = ifcopenshell.util.element.get_pset(footing, PSET) if footing is not None else {}
    if not data:
        return _fail("not a foundation")
    try:
        cover, diameter, spacing = float(cover), float(diameter), float(spacing)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    direction = str(direction or "bottom").strip().lower()
    if direction not in ("bottom", "top", "both"):
        return _fail("the reinforcement is bottom, top or both")
    try:
        points = [(float(p[0]), float(p[1])) for p in json.loads(data.get("Footprint") or "[]")]
    except (TypeError, ValueError):
        points = []
    if len(points) < 3:
        return _fail("the footing has no footprint")
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    width, depth = max(xs) - min(xs), max(ys) - min(ys)
    if width < 0.1 or depth < 0.1:
        return _fail("the footing is too small for reinforcement")
    storey = ifcopenshell.util.element.get_container(footing)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the footing's level is unknown")
    top = A._elevation(storey)
    bottom = top - float(data.get("Thickness") or 0.4)
    heights = []
    if direction in ("bottom", "both"):
        heights.append(bottom + cover + diameter / 2.0)
    if direction in ("top", "both"):
        heights.append(top - cover - diameter / 2.0)
    from . import console, rebar

    guids = []
    try:
        with console.edit():
            for z in heights:
                result = json.loads(rebar.create_area_reinforcement(
                    host_guid, min(xs), min(ys), z, width, depth, spacing, spacing,
                    diameter, cover, 0.0, mark, material))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not place the reinforcement")
                guids.extend(result["guids"])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": guids, "count": len(guids), "mark": mark,
                    "direction": direction})


def delete_foundation(guid: str) -> str:
    """Remove a footing. One undo step."""
    footing = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(footing, PSET) if footing is not None else {}
    if not data:
        return _fail("not a foundation")

    def action():
        A._remove_products([footing])
        return 1, [footing.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
