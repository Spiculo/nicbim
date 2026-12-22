# SPDX-License-Identifier: GPL-3.0-or-later
"""Fabrication and spools (W6.6): generic parts, spool assemblies, a BOM and a spool drawing.

A fabrication part is an ``IfcBuildingElementProxy`` with a round or rectangular body and
``KIMBIM_Fabrication`` values. A spool is an ``IfcElementAssembly`` that aggregates parts from one
level. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.material
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.geom
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import layers
from . import materials
from . import renovation

PART_PSET = "KIMBIM_Fabrication"
SPOOL_PSET = "KIMBIM_Spool"
KINDS = ("duct", "pipe", "tray", "generic")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _part_data(part) -> dict:
    return (ifcopenshell.util.element.get_pset(part, PART_PSET) or {}) if part is not None else {}


def _spool_data(spool) -> dict:
    return (ifcopenshell.util.element.get_pset(spool, SPOOL_PSET) or {}) if spool is not None else {}


def _parts(spool) -> list:
    return [o for rel in (getattr(spool, "IsDecomposedBy", ()) or ())
            for o in (rel.RelatedObjects or ()) if o.is_a("IfcElement")]


def _segment_matrix(start, end):
    axis = (end - start) / float(np.linalg.norm(end - start))
    reference = np.array([0.0, 0.0, 1.0]) if abs(axis[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    x_axis = np.cross(reference, axis)
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.cross(axis, x_axis)
    matrix = np.eye(4)
    matrix[:3, 0], matrix[:3, 1], matrix[:3, 2], matrix[:3, 3] = x_axis, y_axis, axis, start
    return matrix


def create_fabrication_part(storey_guid: str, kind: str, x1, y1, z1, x2, y2, z2,
                            width=0.3, height=0.2, material="") -> str:
    """A generic fabrication part from (x1, y1, z1) to (x2, y2, z2). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    kind = str(kind or "generic").strip().lower()
    if kind not in KINDS:
        return _fail("a fabrication part is duct, pipe, tray or generic")
    try:
        start = np.array([float(x1), float(y1), float(z1)])
        end = np.array([float(x2), float(y2), float(z2)])
        width, height = float(width), float(height)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    length = float(np.linalg.norm(end - start))
    if length < 0.05:
        return _fail("the part is too short")
    if not 0.02 <= width <= 2.0 or not 0.02 <= height <= 2.0:
        return _fail("the part size must be between 2 cm and 2 m")
    material = (material or "").strip()
    made = {}

    def action():
        f = B._model
        part = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingElementProxy",
                                                   name=f"{kind.title()} fabrication part")
        placement = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
        if kind == "pipe":
            profile = f.createIfcCircleProfileDef("AREA", None, placement, width / 2.0)
        else:
            profile = f.createIfcRectangleProfileDef("AREA", None, placement, width, height)
        representation = ifcopenshell.api.geometry.add_profile_representation(
            f, context=A._body_context(), profile=profile, depth=length)
        ifcopenshell.api.geometry.assign_representation(f, product=part, representation=representation)
        ifcopenshell.api.geometry.edit_object_placement(
            f, product=part, matrix=_segment_matrix(start, end), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[part], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=part, name=PART_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Kind": kind, "Length": length, "Width": width, "Height": height,
            "Material": material})
        if material:
            ifcopenshell.api.material.assign_material(
                f, products=[part], material=materials.ensure(material, f))
        layers.assign_active(part)
        renovation.stamp_new(part)
        made["guid"] = part.GlobalId
        return 1, [part.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "kind": kind, "length": round(length, 3)})


def create_spool(name: str, guids_json: str) -> str:
    """An assembly of fabrication parts from one level. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        parts = [e for e in B._elements(guids_json) if e is not None and e.is_a("IfcElement")]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not parts:
        return _fail("select fabrication parts")
    if any(not _part_data(part) for part in parts):
        return _fail("every spool member must be a fabrication part")
    storeys = {ifcopenshell.util.element.get_container(part) for part in parts}
    if len(storeys) != 1 or None in storeys:
        return _fail("the spool parts must be on one level")
    storey = next(iter(storeys))
    name = (name or "").strip() or "Spool"
    total = sum(float(_part_data(part).get("Length") or 0.0) for part in parts)
    made = {}

    def action():
        f = B._model
        spool = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElementAssembly", name=name)
        try:
            spool.PredefinedType = "USERDEFINED"
        except Exception:
            pass
        spool.ObjectType = "Spool"
        ifcopenshell.api.spatial.assign_container(f, products=[spool], relating_structure=storey)
        ifcopenshell.api.aggregate.assign_object(f, products=parts, relating_object=spool)
        pset = ifcopenshell.api.pset.add_pset(f, product=spool, name=SPOOL_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Name": name, "Parts": len(parts), "Length": round(total, 3)})
        layers.assign_active(spool)
        renovation.stamp_new(spool)
        made["spool"] = spool
        return 1, [spool.GlobalId, *[part.GlobalId for part in parts]], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["spool"].GlobalId, "parts": len(parts),
                    "length": round(total, 3)})


def spools(storey_guid: str = "") -> str:
    """Every spool, or the spools on one level."""
    if B._model is None:
        return B._dump({"ok": True, "spools": []})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    out = []
    for assembly in B._model.by_type("IfcElementAssembly"):
        data = _spool_data(assembly)
        if not data:
            continue
        container = ifcopenshell.util.element.get_container(assembly)
        if storey is not None and container != storey:
            continue
        out.append({"guid": assembly.GlobalId, "name": assembly.Name or "",
                    "parts": data.get("Parts") or 0, "length": data.get("Length") or 0.0,
                    "level": container.Name if container is not None else ""})
    return B._dump({"ok": True, "spools": out})


def spool_bom(guid: str) -> str:
    """A spool's parts grouped by kind, size and material with count and total length."""
    spool = A._by_guid(guid) if B._model is not None else None
    if spool is None or not _spool_data(spool):
        return _fail("not a spool")
    parts = _parts(spool)
    groups = {}
    for part in parts:
        data = _part_data(part)
        key = (data.get("Kind") or "generic", round(float(data.get("Width") or 0.0), 3),
               round(float(data.get("Height") or 0.0), 3), data.get("Material") or "")
        row = groups.setdefault(key, {"kind": key[0], "width": key[1], "height": key[2],
                                      "material": key[3], "count": 0, "length": 0.0})
        row["count"] += 1
        row["length"] += float(data.get("Length") or 0.0)
    rows = [{**row, "length": round(row["length"], 3)}
            for row in sorted(groups.values(), key=lambda r: (r["kind"], r["width"], r["height"]))]
    totals = {"count": sum(row["count"] for row in rows),
              "length": round(sum(row["length"] for row in rows), 3)}
    return B._dump({"ok": True, "spool": spool.GlobalId, "name": spool.Name or "",
                    "rows": rows, "totals": totals})


def spool_drawing(guid: str, paper: str = "A3") -> str:
    """A spool sheet with a detail view and the bill of materials. One undo step."""
    spool = A._by_guid(guid) if B._model is not None else None
    if spool is None or not _spool_data(spool):
        return _fail("not a spool")
    parts = _parts(spool)
    if not parts:
        return _fail("the spool has no parts")
    storey = ifcopenshell.util.element.get_container(parts[0])
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the spool's level is unknown")
    bounds = _bounds(parts)
    if bounds is None:
        return _fail("the spool has no geometry")
    x0, y0, _z0, x1, y1, _z1 = bounds
    pad = 1.0
    region = [[x0 - pad, y0 - pad], [x1 + pad, y0 - pad], [x1 + pad, y1 + pad], [x0 - pad, y1 + pad]]
    name = spool.Name or "Spool"
    from . import console, drawings, sheets

    made = {}
    try:
        with console.edit():
            detail = json.loads(drawings.create_detail(storey.GlobalId, json.dumps(region), 20,
                                                       f"{name} Plan"))
            if not detail.get("ok"):
                raise ValueError(detail.get("error") or "could not create the detail")
            sheet = json.loads(sheets.add_sheet(paper, f"{name} Spool"))
            if not sheet.get("ok"):
                raise ValueError(sheet.get("error") or "could not create the sheet")
            number = sheet["number"]
            placed = json.loads(sheets.place_drawing(number, detail["guid"], -1, -1, 20))
            if not placed.get("ok"):
                raise ValueError(placed.get("error") or "could not place the detail")
            bom = json.loads(spool_bom(guid))
            rows = [[row["kind"], f'{row["width"] * 1000:.0f}', f'{row["height"] * 1000:.0f}',
                     row["count"], f'{row["length"]:.2f}', row["material"]]
                    for row in bom.get("rows") or []]
            table = json.loads(sheets.place_table(
                number, f"{name} Bill of materials",
                json.dumps(["Kind", "Width (mm)", "Height (mm)", "Count", "Length (m)", "Material"]),
                json.dumps(rows)))
            if not table.get("ok"):
                raise ValueError(table.get("error") or "could not place the bill of materials")
            titled = json.loads(sheets.set_title_block(
                number, json.dumps({"fields": {"title": f"{name} Spool"}})))
            if not titled.get("ok"):
                raise ValueError(titled.get("error") or "could not set the title block")
            made.update({"sheet": number, "paper": paper, "views": 1, "tables": 1})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})


def _bounds(elements):
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    xs, ys, zs = [], [], []
    for element in elements:
        try:
            shape = ifcopenshell.geom.create_shape(settings, element)
            verts = shape.geometry.verts
        except Exception:
            continue
        xs += verts[0::3]
        ys += verts[1::3]
        zs += verts[2::3]
    if not xs:
        return None
    return min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)


def delete_spool(guid: str, keep_parts="true") -> str:
    """Remove a spool; keep or delete its parts. One undo step."""
    spool = A._by_guid(guid) if B._model is not None else None
    if spool is None or not _spool_data(spool):
        return _fail("not a spool")
    parts = _parts(spool)
    keep = A._truthy(keep_parts)
    made = {}

    def action():
        if keep:
            for rel in list(getattr(spool, "IsDecomposedBy", ()) or ()):
                B._model.remove(rel)
        A._remove_products([spool] + ([] if keep else parts))
        made["parts"] = [part.GlobalId for part in parts]
        return 1, [spool.GlobalId, *([] if keep else made["parts"])], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "kept_parts": keep, "parts": len(parts)})
