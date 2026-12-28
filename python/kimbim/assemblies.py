# SPDX-License-Identifier: GPL-3.0-or-later
"""Assemblies (W4.1): an ``IfcElementAssembly`` grouping selected elements of one level, with its
members and quantities. The members keep their own geometry and placement; the assembly is the
IFC aggregate (``IfcRelAggregates``), so it round-trips to every IFC tool.

Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_Assembly"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _members(assembly) -> list:
    return [o for rel in (getattr(assembly, "IsDecomposedBy", ()) or ())
            for o in rel.RelatedObjects]


def create_assembly(name: str, guids_json: str) -> str:
    """Group selected elements of one level into an IfcElementAssembly. One undo step."""
    if B._model is None:
        return _fail("no model open")
    name = (name or "").strip()
    if not name:
        return _fail("an assembly needs a name")
    try:
        guids = json.loads(guids_json)
        if not isinstance(guids, list) or not guids:
            raise ValueError
    except (TypeError, ValueError):
        return _fail("choose at least one element")
    elements = []
    for guid in guids:
        element = A._by_guid(str(guid))
        if element is None or not element.is_a("IfcElement") or element.is_a("IfcOpeningElement"):
            return _fail(f"{guid} is not a building element")
        if element.is_a("IfcElementAssembly"):
            return _fail("an assembly cannot contain another assembly")
        elements.append(element)
    storeys = {ifcopenshell.util.element.get_container(e) for e in elements}
    storeys.discard(None)
    if len(storeys) != 1:
        return _fail("the elements must be on one level")
    storey = storeys.pop()
    made = {}

    def action():
        f = B._model
        assembly = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElementAssembly", name=name)
        assembly.PredefinedType = "USERDEFINED"
        assembly.ObjectType = "Assembly"
        ifcopenshell.api.spatial.assign_container(f, products=[assembly], relating_structure=storey)
        matrix = np.eye(4)
        matrix[2][3] = A._elevation(storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=assembly, matrix=matrix, is_si=True)
        ifcopenshell.api.aggregate.assign_object(f, products=elements, relating_object=assembly)
        pset = ifcopenshell.api.pset.add_pset(f, product=assembly, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"IsAssembly": True})
        for member in elements:  # W4.2: members carry their assembly for schedules and tags
            member_pset = ifcopenshell.api.pset.add_pset(f, product=member, name=PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=member_pset,
                                            properties={"Assembly": assembly.GlobalId, "Name": name})
        made["guid"] = assembly.GlobalId
        return 1, [assembly.GlobalId, *[e.GlobalId for e in elements]], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def _quantity(element) -> tuple[float, str]:
    """(quantity, unit) of one element: Qto volume, geometry volume or a count."""
    import ifcopenshell.geom
    import ifcopenshell.util.shape

    from . import costing

    if element.is_a() in costing.COUNTED:
        return 1.0, "pcs"
    psets = ifcopenshell.util.element.get_psets(element, qtos_only=True)
    if element.is_a("IfcSpace"):
        for qto in psets.values():
            for key in ("NetArea", "GrossArea"):
                value = qto.get(key)
                if isinstance(value, (int, float)) and value > 0:
                    return float(value), "m2"
    for qto in psets.values():
        for key in ("NetVolume", "GrossVolume"):
            value = qto.get(key)
            if isinstance(value, (int, float)) and value > 0:
                return float(value), "m3"
    try:
        shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(), element)
        volume = float(ifcopenshell.util.shape.get_volume(shape.geometry))
        if volume > 1e-9:
            return volume, "m3"
    except Exception:
        pass
    for qto in psets.values():
        for key in ("NetArea", "GrossArea"):
            value = qto.get(key)
            if isinstance(value, (int, float)) and value > 0:
                return float(value), "m2"
    return 1.0, costing._unit_for(element)


def assemblies() -> str:
    """Every assembly with its members, count and total volume."""
    if B._model is None:
        return B._dump({"ok": True, "assemblies": []})
    out = []
    for assembly in B._model.by_type("IfcElementAssembly"):
        rows, volume = [], 0.0
        for member in _members(assembly):
            quantity, unit = _quantity(member)
            if unit == "m3":
                volume += quantity
            rows.append({"guid": member.GlobalId, "class": member.is_a(), "name": member.Name or "",
                         "quantity": round(quantity, 3), "unit": unit})
        out.append({"guid": assembly.GlobalId, "name": assembly.Name or "", "members": rows,
                    "count": len(rows), "volume": round(volume, 3)})
    out.sort(key=lambda a: a["name"].lower())
    return B._dump({"ok": True, "assemblies": out})


def assembly_info(guid: str) -> str:
    """One assembly with its members and quantities."""
    data = json.loads(assemblies())
    for assembly in data.get("assemblies", []):
        if assembly["guid"] == guid:
            return B._dump({"ok": True, **assembly})
    return _fail("unknown assembly")


def delete_assembly(guid: str, keep_members="true") -> str:
    """Remove an assembly; its members stay (default) or go with it. One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    keep = str(keep_members).strip().lower() in ("1", "true", "yes", "on")
    members = _members(assembly)
    member_guids = [m.GlobalId for m in members]

    def action():
        f = B._model
        if keep:
            for rel in list(getattr(assembly, "IsDecomposedBy", ()) or ()):
                f.remove(rel)
            ifcopenshell.api.root.remove_product(f, product=assembly)
        else:
            A._remove_products(members)
            ifcopenshell.api.root.remove_product(f, product=assembly)
        return 1, [assembly.GlobalId, *member_guids], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": assembly.GlobalId, "kept": keep})


# ---------------------------------------------------------------- assembly views (W4.2)

def _bounds(members) -> tuple | None:
    import ifcopenshell.geom

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    xs, ys, zs = [], [], []
    for member in members:
        try:
            shape = ifcopenshell.geom.create_shape(settings, member)
            verts = shape.geometry.verts
        except Exception:
            continue
        xs += verts[0::3]
        ys += verts[1::3]
        zs += verts[2::3]
    if not xs:
        return None
    return min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)


def create_assembly_views(guid: str) -> str:
    """Create a plan detail, a section, an elevation and a 3D view for an assembly. One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    members = _members(assembly)
    if not members:
        return _fail("the assembly has no members")
    storey = ifcopenshell.util.element.get_container(members[0])
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the assembly's level is unknown")
    bounds = _bounds(members)
    if bounds is None:
        return _fail("the assembly has no geometry")
    x0, y0, _z0, x1, y1, _z1 = bounds
    pad = 1.0
    region = [[x0 - pad, y0 - pad], [x1 + pad, y0 - pad], [x1 + pad, y1 + pad], [x0 - pad, y1 + pad]]
    name = assembly.Name or "Assembly"
    from . import console, drawings

    made = []
    try:
        with console.edit():
            plan = json.loads(drawings.create_detail(storey.GlobalId, json.dumps(region), 50,
                                                     f"{name} Plan"))
            if not plan.get("ok"):
                raise ValueError(plan.get("error") or "could not create the plan")
            made.append(plan["guid"])
            section = json.loads(drawings.create_section((x0 + x1) / 2, y0 - pad, (x0 + x1) / 2,
                                                         y1 + pad, 1, 0, (y1 - y0) + 2 * pad))
            if not section.get("ok"):
                raise ValueError(section.get("error") or "could not create the section")
            drawings.rename_drawing(section["guid"], f"{name} Section")
            made.append(section["guid"])
            elevation = json.loads(drawings.create_elevation(
                x0 - pad, y0 - pad, x1 + pad, y0 - pad, 0, 1, (y1 - y0) + 2 * pad))
            if not elevation.get("ok"):
                raise ValueError(elevation.get("error") or "could not create the elevation")
            drawings.rename_drawing(elevation["guid"], f"{name} Elevation")
            made.append(elevation["guid"])
            three_d = json.loads(drawings.create_3d(json.dumps([1, -1, 1]), json.dumps([0, 0, 1]),
                                                    f"{name} 3D"))
            if not three_d.get("ok"):
                raise ValueError(three_d.get("error") or "could not create the 3D view")
            made.append(three_d["guid"])
            data = ifcopenshell.util.element.get_pset(assembly, PSET) or {}
            pset = B._model.by_id(data["id"]) if data else ifcopenshell.api.pset.add_pset(
                B._model, product=assembly, name=PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Views": json.dumps(made)})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "views": made, "count": len(made)})


def create_assembly_sheet(guid: str, paper: str = "A2") -> str:
    """A sheet with the assembly's plan, section, elevation and 3D views, its bill of materials and
    its title block. One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    name = assembly.Name or "Assembly"
    from . import console, sheets

    made = {}
    try:
        with console.edit():
            views = json.loads(assembly_views(guid)).get("views") or []
            if len(views) < 4:
                created = json.loads(create_assembly_views(guid))
                if not created.get("ok"):
                    raise ValueError(created.get("error") or "could not create the assembly views")
                views = json.loads(assembly_views(guid)).get("views") or []
            if len(views) < 4:
                raise ValueError("the assembly has fewer than four views")
            sheet = json.loads(sheets.add_sheet(paper, f"{name} Assembly"))
            if not sheet.get("ok"):
                raise ValueError(sheet.get("error") or "could not create the sheet")
            number = sheet["number"]
            for view, scale in zip(views[:4], (50, 50, 50, 100)):
                placed = json.loads(sheets.place_drawing(number, view["guid"], -1, -1, scale))
                if not placed.get("ok"):
                    raise ValueError(placed.get("error") or "could not place the assembly view")
            bom = json.loads(assembly_bom(guid))
            if not bom.get("ok"):
                raise ValueError(bom.get("error") or "could not compute the bill of materials")
            rows = [[row["type"], str(row["count"]), f'{row["quantity"]:g}', row["unit"]]
                    for row in bom.get("rows") or []]
            table = json.loads(sheets.place_table(
                number, f"{name} Bill of materials",
                json.dumps(["Type", "Count", "Quantity", "Unit"]), json.dumps(rows)))
            if not table.get("ok"):
                raise ValueError(table.get("error") or "could not place the bill of materials")
            titled = json.loads(sheets.set_title_block(
                number, json.dumps({"fields": {"title": f"{name} Assembly"}})))
            if not titled.get("ok"):
                raise ValueError(titled.get("error") or "could not set the title block")
            made.update({"sheet": number, "paper": paper, "views": len(views[:4]), "tables": 1})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})


def assembly_views(guid: str) -> str:
    """The views created for an assembly."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    data = ifcopenshell.util.element.get_pset(assembly, PSET) or {}
    try:
        views = json.loads(data.get("Views") or "[]")
        if not isinstance(views, list):
            views = []
    except ValueError:
        views = []
    out = []
    for view_guid in views:
        drawing = A._by_guid(str(view_guid))
        if drawing is not None:
            out.append({"guid": view_guid, "name": drawing.Name or ""})
    return B._dump({"ok": True, "views": out})


# ---------------------------------------------------------------- shop drawings (W4.5)

def _type_name(element) -> str:
    t = ifcopenshell.util.element.get_type(element)
    if t is not None and t.Name:
        return t.Name
    return element.ObjectType or element.is_a()


def assembly_bom(guid: str) -> str:
    """A bill of materials for an assembly: one row per type with count and quantity."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    members = _members(assembly)
    if not members:
        return _fail("the assembly has no members")
    grouped: dict[tuple[str, str], dict] = {}
    for member in members:
        quantity, unit = _quantity(member)
        key = (_type_name(member), unit)
        row = grouped.setdefault(key, {"type": key[0], "unit": unit, "count": 0, "quantity": 0.0})
        row["count"] += 1
        row["quantity"] += quantity
    rows = sorted(grouped.values(), key=lambda r: (r["type"].lower(), r["unit"]))
    for row in rows:
        row["quantity"] = round(row["quantity"], 3)
    totals: dict[str, float] = {}
    for row in rows:
        totals[row["unit"]] = round(totals.get(row["unit"], 0.0) + row["quantity"], 3)
    return B._dump({"ok": True, "assembly": assembly.GlobalId, "name": assembly.Name or "",
                    "rows": rows, "totals": totals, "count": len(members)})


def _member_parts(member) -> list:
    return [o for rel in (getattr(member, "IsDecomposedBy", ()) or ())
            for o in rel.RelatedObjects if o.is_a("IfcBuildingElementPart")]


def mark_parts(guid: str, prefix: str = "P") -> str:
    """Mark every part of an assembly's members in order (P1, P2...). One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    if assembly is None or not assembly.is_a("IfcElementAssembly"):
        return _fail("not an assembly")
    prefix = (prefix or "P").strip() or "P"
    parts = [part for member in _members(assembly) for part in _member_parts(member)]
    if not parts:
        return _fail("the assembly has no parts; divide its members first")
    marks = {}

    def action():
        for index, part in enumerate(parts, start=1):
            part.Tag = f"{prefix}{index}"
            marks[part.GlobalId] = part.Tag
        return 1, [p.GlobalId for p in parts], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "marks": marks, "count": len(parts)})
