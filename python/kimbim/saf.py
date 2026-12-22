# SPDX-License-Identifier: GPL-3.0-or-later
"""SAF export (W9.3): structural members as nodes, materials, sections and elements.

The Structural Analysis Format is JSON in SI units. Each column, beam or member becomes a
``STRUCTURAL_ELEMENTS`` row between its placement origin and its extrusion end; sections come from
the type profile and materials from the element. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.material
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.representation
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import materials


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _body_depth(element) -> float:
    body = ifcopenshell.util.representation.get_representation(element, "Model", "Body", "MODEL_VIEW")
    if body is None:
        return 0.0
    for item in body.Items or ():
        if item.is_a("IfcExtrudedAreaSolid"):
            return float(item.Depth) * A._scale()
    return 0.0


def _section(type_object) -> dict:
    profile = A._profile(type_object) if type_object is not None else None
    name = (type_object.Name if type_object is not None and type_object.Name else "Section")
    out = {"NAME": name, "TYPE": "RECTANGULAR", "WIDTH": 0.0, "HEIGHT": 0.0}
    if profile is not None:
        if profile.is_a("IfcRectangleProfileDef"):
            out.update({"TYPE": "RECTANGULAR", "WIDTH": float(profile.XDim) * A._scale(),
                        "HEIGHT": float(profile.YDim) * A._scale()})
        elif profile.is_a("IfcCircleProfileDef"):
            out.update({"TYPE": "CIRCULAR", "DIAMETER": 2.0 * float(profile.Radius) * A._scale()})
    return out


def export_saf(path: str) -> str:
    """Write the model's columns, beams and members as SAF JSON. One file write."""
    if B._model is None:
        return _fail("no model open")
    model = B._model
    elements = [e for e in model.by_type("IfcElement")
                if e.is_a("IfcColumn") or e.is_a("IfcBeam") or e.is_a("IfcMember")]
    if not elements:
        return _fail("the model has no structural members")
    project = next(iter(model.by_type("IfcProject")), None)
    s = A._scale()
    nodes, node_list = {}, []
    material_ids, material_list = {}, []
    section_ids, section_list = {}, []
    members = []

    def node(point):
        key = (round(float(point[0]), 6), round(float(point[1]), 6), round(float(point[2]), 6))
        if key not in nodes:
            nodes[key] = len(node_list) + 1
            node_list.append({"ID": nodes[key], "X": key[0], "Y": key[1], "Z": key[2]})
        return nodes[key]

    def material_id(element):
        material = materials.main_material(element)
        name = (material.Name if material is not None and material.Name else "Generic")
        if name not in material_ids:
            material_ids[name] = len(material_list) + 1
            material_list.append({"ID": material_ids[name], "NAME": name})
        return material_ids[name]

    def section_id(element):
        type_object = ifcopenshell.util.element.get_type(element)
        section = _section(type_object)
        name = section["NAME"]
        if name not in section_ids:
            section_ids[name] = len(section_list) + 1
            section_list.append({"ID": section_ids[name], **section})
        return section_ids[name]

    for element in elements:
        placement = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
        depth = _body_depth(element) or 1.0
        start = (placement[:3, 3] * s).tolist()
        end = ((placement[:3, 3] + placement[:3, 2] * (depth / s)) * s).tolist()
        members.append({"ID": len(members) + 1,
                        "TYPE": "COLUMN" if element.is_a("IfcColumn") else "BEAM",
                        "NODE_START": node(start), "NODE_END": node(end),
                        "SECTION": section_id(element), "MATERIAL": material_id(element)})
    payload = {
        "PROJECT": {"NAME": (project.Name if project is not None and project.Name else "NicBim model"),
                    "AUTHOR": "NicBim", "VERSION": "1.0"},
        "NODES": node_list,
        "MATERIALS": material_list,
        "SECTIONS": section_list,
        "STRUCTURAL_ELEMENTS": members,
    }
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
    except OSError as ex:
        return _fail(str(ex))
    return B._dump({"ok": True, "path": path, "members": len(members), "nodes": len(node_list),
                    "materials": len(material_list), "sections": len(section_list)})


def _material(f, name: str):
    if not name:
        return None
    found = next((m for m in f.by_type("IfcMaterial") if m.Name == name), None)
    return found if found is not None else ifcopenshell.api.material.add_material(f, name=name)


def import_saf(path: str, storey_guid: str = "") -> str:
    """Create columns and beams from a SAF file's structural elements. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as ex:
        return _fail(f"cannot read {path}: {ex}")
    nodes = {}
    for node in data.get("NODES") or []:
        try:
            nodes[node["ID"]] = (float(node["X"]), float(node["Y"]), float(node["Z"]))
        except (KeyError, TypeError, ValueError):
            continue
    materials = {m.get("ID"): m.get("NAME") or "" for m in data.get("MATERIALS") or []}
    sections = {s.get("ID"): s for s in data.get("SECTIONS") or []}
    rows = data.get("STRUCTURAL_ELEMENTS") or []
    if not rows:
        return _fail("the file has no structural elements")
    storey = A._by_guid(storey_guid) if storey_guid else next(iter(B._model.by_type("IfcBuildingStorey")), None)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the model has no level")
    s = A._scale()
    plan = []
    for row in rows:
        start, end = nodes.get(row.get("NODE_START")), nodes.get(row.get("NODE_END"))
        if start is None or end is None:
            continue
        start, end = np.array(start, dtype=float), np.array(end, dtype=float)
        axis = end - start
        length = float(np.linalg.norm(axis))
        if length < 0.01:
            continue
        section = sections.get(row.get("SECTION"), {})
        kind = str(row.get("TYPE") or "BEAM").upper()
        section_type = str(section.get("TYPE") or "").upper()
        width = float(section.get("WIDTH") or section.get("DIAMETER") or 0.3)
        height = float(section.get("HEIGHT") or section.get("DIAMETER") or 0.3)
        plan.append((kind, start, axis, length, width, height,
                     materials.get(row.get("MATERIAL"), ""), section_type))
    if not plan:
        return _fail("the file has no usable structural elements")
    made = []

    def action():
        f = B._model
        for kind, start, axis, length, width, height, material_name, section_type in plan:
            if kind == "COLUMN":
                element = ifcopenshell.api.root.create_entity(f, ifc_class="IfcColumn", name="Column")
                cardinal = 5
            else:
                element = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBeam", name="Beam")
                cardinal = 8
            placement = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
            if section_type == "CIRCULAR":
                profile = f.createIfcCircleProfileDef("AREA", None, placement, width / 2.0 / s)
            else:
                profile = f.createIfcRectangleProfileDef("AREA", None, placement, width / s, height / s)
            representation = A._member_representation(f, profile, length, 1.0, 1.0, cardinal)
            ifcopenshell.api.geometry.assign_representation(f, product=element, representation=representation)
            matrix = A._member_matrix(start, axis)
            ifcopenshell.api.geometry.edit_object_placement(f, product=element, matrix=matrix, is_si=True)
            ifcopenshell.api.spatial.assign_container(f, products=[element], relating_structure=storey)
            material = _material(f, material_name)
            if material is not None:
                ifcopenshell.api.material.assign_material(f, products=[element], type="IfcMaterial",
                                                          material=material)
            made.append(element.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "count": len(made), "elements": made})
