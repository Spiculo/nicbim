# SPDX-License-Identifier: GPL-3.0-or-later
"""Precast concrete (W3.7): erection marks, segmented columns, joints and a precast schedule.

An element marked as precast gets an erection mark (its Tag and ``KIMBIM_Precast.Mark``). A precast
column is a column built in stacked segments, each with its own mark. Joints are thin plates between
segments. Same protocol as app_bridge.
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
from . import console
from . import layers
from . import materials
from . import renovation

PSET = "KIMBIM_Precast"
JOINT_PSET = "KIMBIM_PrecastJoint"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def set_erection_mark(guids_json: str, prefix: str = "PC") -> str:
    """Give elements sequential erection marks (Tag and KIMBIM_Precast.Mark). One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        elements = [e for e in B._elements(guids_json)
                    if e is not None and e.is_a("IfcElement") and not e.is_a("IfcOpeningElement")]
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not elements:
        return _fail("select precast elements")
    prefix = (prefix or "PC").strip() or "PC"
    made = []

    def action():
        f = B._model
        for index, element in enumerate(elements, start=1):
            mark = f"{prefix}{index}"
            element.Tag = mark
            pset = ifcopenshell.api.pset.add_pset(f, product=element, name=PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Mark": mark, "IsPrecast": True})
            made.append({"guid": element.GlobalId, "mark": mark})
        return len(made), [row["guid"] for row in made], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "marks": made})


def precast_schedule(storey_guid: str = "") -> str:
    """Marked precast elements grouped by mark with type, class, level and volume where known."""
    if B._model is None:
        return B._dump({"ok": True, "rows": [], "count": 0})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    rows = []
    for element in B._model.by_type("IfcElement"):
        data = ifcopenshell.util.element.get_pset(element, PSET) or {}
        if not data.get("IsPrecast"):
            continue
        container = ifcopenshell.util.element.get_container(element)
        if storey is not None and container != storey:
            continue
        element_type = ifcopenshell.util.element.get_type(element)
        volume = 0.0
        for pset_name, props in (ifcopenshell.util.element.get_psets(element) or {}).items():
            if pset_name.startswith("Qto_") and isinstance(props.get("NetVolume"), (int, float)):
                volume = float(props["NetVolume"])
                break
        rows.append({"guid": element.GlobalId, "mark": data.get("Mark") or element.Tag or "",
                     "name": element.Name or "", "class": element.is_a(),
                     "type": (element_type.Name if element_type is not None else "") or "",
                     "level": container.Name if container is not None else "",
                     "volume": round(volume, 3)})
    rows.sort(key=lambda row: row["mark"])
    return B._dump({"ok": True, "rows": rows, "count": len(rows)})


def create_precast_column(storey_guid: str, type_guid: str, x, y, height, segments=2,
                          mark_prefix="PC") -> str:
    """A column built as stacked precast segments, each with an erection mark. One undo step."""
    made = {}
    try:
        with console.edit():
            r = json.loads(A.create_column(storey_guid, type_guid, x, y, height, 0.0, 0.0, 0.0, 1.0, segments))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the column")
            guids = r.get("guids") or [r["guid"]]
            marked = json.loads(set_erection_mark(json.dumps(guids), mark_prefix))
            if not marked.get("ok"):
                raise ValueError(marked.get("error") or "could not mark the segments")
            made["guids"] = guids
            made["marks"] = [row["mark"] for row in marked.get("marks", [])]
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": made["guids"], "marks": made["marks"],
                    "segments": len(made["guids"])})


def create_precast_joint(storey_guid: str, x, y, z, width=0.3, depth=0.3, thickness=0.02,
                         material="Grout") -> str:
    """A thin joint plate at (x, y, z). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x, y, z, width, depth, thickness = (float(v) for v in (x, y, z, width, depth, thickness))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.05 <= width <= 2.0 or not 0.05 <= depth <= 2.0:
        return _fail("the joint must be between 5 cm and 2 m")
    if not 0.004 <= thickness <= 0.2:
        return _fail("the joint thickness must be between 4 mm and 20 cm")
    material = (material or "").strip()
    made = {}

    def action():
        f = B._model
        joint = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate", name="Precast joint")
        if hasattr(joint, "PredefinedType"):
            try:
                joint.PredefinedType = "USERDEFINED"
            except Exception:
                pass
        points = [(x - width / 2, y - depth / 2), (x + width / 2, y - depth / 2),
                  (x + width / 2, y + depth / 2), (x - width / 2, y + depth / 2)]
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=A._body_context(), depth=thickness, polyline=points)
        ifcopenshell.api.geometry.assign_representation(f, product=joint, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = z
        ifcopenshell.api.geometry.edit_object_placement(f, product=joint, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[joint], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=joint, name=JOINT_PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Width": width, "Depth": depth, "Thickness": thickness, "Material": material})
        if material:
            ifcopenshell.api.material.assign_material(
                f, products=[joint], material=materials.ensure(material, f))
        layers.assign_active(joint)
        renovation.stamp_new(joint)
        made["guid"] = joint.GlobalId
        return 1, [joint.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def _precast_data(element) -> dict:
    return (ifcopenshell.util.element.get_pset(element, PSET) or {}) if element is not None else {}


def _lifts(data) -> list:
    try:
        rows = json.loads(data.get("Lifts") or "[]")
    except ValueError:
        return []
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def add_lift(guid: str, x, y, z, capacity=0.0) -> str:
    """A lifting point on a precast element (capacity in kN). One undo step."""
    element = A._by_guid(guid) if B._model is not None else None
    data = _precast_data(element)
    if not data.get("IsPrecast"):
        return _fail("not a precast element")
    try:
        x, y, z, capacity = float(x), float(y), float(z), float(capacity or 0.0)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if capacity < 0.0:
        return _fail("the lift capacity cannot be negative")
    rows = _lifts(data) + [{"x": x, "y": y, "z": z, "capacity": capacity}]

    def action():
        pset = B._model.by_id(data["id"])
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Lifts": json.dumps(rows)})
        return 1, [element.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "index": len(rows) - 1, "lift": rows[-1]})


def lifts(guid: str) -> str:
    """The lifting points on a precast element."""
    element = A._by_guid(guid) if B._model is not None else None
    data = _precast_data(element)
    if not data.get("IsPrecast"):
        return _fail("not a precast element")
    rows = [{"index": index, **lift} for index, lift in enumerate(_lifts(data))]
    return B._dump({"ok": True, "lifts": rows, "count": len(rows)})


def delete_lift(guid: str, index) -> str:
    """Remove a lifting point. One undo step."""
    element = A._by_guid(guid) if B._model is not None else None
    data = _precast_data(element)
    if not data.get("IsPrecast"):
        return _fail("not a precast element")
    try:
        index = int(index)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    rows = _lifts(data)
    if not 0 <= index < len(rows):
        return _fail("no such lift")
    removed = rows.pop(index)

    def action():
        pset = B._model.by_id(data["id"])
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Lifts": json.dumps(rows)})
        return 1, [element.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "removed": removed})


def _world_bounds(element):
    import ifcopenshell.geom

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, element)
    verts = shape.geometry.verts
    if not verts:
        return None
    # create_shape with world coordinates already returns metres
    return (min(verts[0::3]), min(verts[1::3]), min(verts[2::3]),
            max(verts[0::3]), max(verts[1::3]), max(verts[2::3]))


def split_precast(guid: str, x, y, z=0.0) -> str:
    """Split a placed precast element: a column at height z into two stacked columns, or a wall or
    beam at plan (x, y). Both pieces get precast marks. One undo step."""
    import ifcopenshell.util.placement

    element = A._by_guid(guid) if B._model is not None else None
    data = _precast_data(element)
    if not data.get("IsPrecast"):
        return _fail("not a precast element")
    storey = ifcopenshell.util.element.get_container(element)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the element's level is unknown")
    mark = data.get("Mark") or element.Tag or "PC"
    prefix = f"{mark}-"
    made = {}
    try:
        with console.edit():
            if element.is_a("IfcColumn"):
                column_type = ifcopenshell.util.element.get_type(element)
                if column_type is None or not column_type.is_a("IfcColumnType"):
                    raise ValueError("the column has no type")
                matrix = ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement)
                scale = A._scale()
                base_z = float(matrix[2][3]) * scale
                cx, cy = float(matrix[0][3]) * scale, float(matrix[1][3]) * scale
                rotation = math.atan2(float(matrix[1][0]), float(matrix[0][0]))
                bounds = _world_bounds(element)
                if bounds is None:
                    raise ValueError("the column has no geometry")
                max_z = bounds[5]
                at = float(z)
                if not base_z + 0.2 <= at <= max_z - 0.2:
                    raise ValueError("split the column 20 cm or more from its ends")
                height1, height2 = at - base_z, max_z - at
                lower = json.loads(A.create_column(storey.GlobalId, column_type.GlobalId,
                                                   cx, cy, height1, rotation))
                if not lower.get("ok"):
                    raise ValueError(lower.get("error") or "could not create the lower column")
                upper = json.loads(A.create_column(storey.GlobalId, column_type.GlobalId,
                                                   cx, cy, height2, rotation))
                if not upper.get("ok"):
                    raise ValueError(upper.get("error") or "could not create the upper column")
                lower_guid = (lower.get("guids") or [lower["guid"]])[0]
                upper_guid = (upper.get("guids") or [upper["guid"]])[0]
                offset = base_z - A._elevation(storey)
                if abs(offset) > 1e-9:
                    moved = json.loads(A.move_elements(json.dumps([lower_guid, upper_guid]), 0, 0, offset))
                    if not moved.get("ok"):
                        raise ValueError(moved.get("error") or "could not place the pieces")
                if height1 > 1e-9:
                    raised = json.loads(A.move_elements(json.dumps([upper_guid]), 0, 0, height1))
                    if not raised.get("ok"):
                        raise ValueError(raised.get("error") or "could not raise the upper piece")
                A._remove_products([element])
                marks = json.loads(set_erection_mark(json.dumps([lower_guid, upper_guid]), prefix))
                if not marks.get("ok"):
                    raise ValueError(marks.get("error") or "could not mark the pieces")
                made.update({"guids": [lower_guid, upper_guid],
                             "marks": [row["mark"] for row in marks["marks"]],
                             "heights": [round(height1, 3), round(height2, 3)]})
            elif element.is_a("IfcWall") or element.is_a("IfcBeam"):
                from . import modify

                split = json.loads(modify.split_element(guid, x, y))
                if not split.get("ok"):
                    raise ValueError(split.get("error") or "could not split the element")
                piece = split.get("piece")
                marks = json.loads(set_erection_mark(json.dumps([piece]), prefix))
                if not marks.get("ok"):
                    raise ValueError(marks.get("error") or "could not mark the new piece")
                made.update({"guids": [guid, piece], "marks": [marks["marks"][0]["mark"]]})
            else:
                raise ValueError("a precast column, wall or beam can be split")
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})


def create_precast_sheet(guid: str, paper: str = "A3") -> str:
    """A shop-drawing sheet with plan, section and elevation views and the precast schedule.
    One undo step."""
    element = A._by_guid(guid) if B._model is not None else None
    data = _precast_data(element)
    if not data.get("IsPrecast"):
        return _fail("not a precast element")
    storey = ifcopenshell.util.element.get_container(element)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the element's level is unknown")
    bounds = _world_bounds(element)
    if bounds is None:
        return _fail("the element has no geometry")
    x0, y0, _z0, x1, y1, _z1 = bounds
    pad = 1.0
    region = [[x0 - pad, y0 - pad], [x1 + pad, y0 - pad], [x1 + pad, y1 + pad], [x0 - pad, y1 + pad]]
    name = element.Name or element.Tag or "Precast"
    from . import drawings, sheets

    made = {}
    try:
        with console.edit():
            plan = json.loads(drawings.create_detail(storey.GlobalId, json.dumps(region), 20,
                                                     f"{name} Plan"))
            if not plan.get("ok"):
                raise ValueError(plan.get("error") or "could not create the plan")
            section = json.loads(drawings.create_section(
                (x0 + x1) / 2, y0 - pad, (x0 + x1) / 2, y1 + pad, 1, 0, (y1 - y0) + 2 * pad))
            if not section.get("ok"):
                raise ValueError(section.get("error") or "could not create the section")
            drawings.rename_drawing(section["guid"], f"{name} Section")
            elevation = json.loads(drawings.create_elevation(
                x0 - pad, y0 - pad, x1 + pad, y0 - pad, 0, 1, (y1 - y0) + 2 * pad))
            if not elevation.get("ok"):
                raise ValueError(elevation.get("error") or "could not create the elevation")
            drawings.rename_drawing(elevation["guid"], f"{name} Elevation")
            sheet = json.loads(sheets.add_sheet(paper, f"{name} Shop drawing"))
            if not sheet.get("ok"):
                raise ValueError(sheet.get("error") or "could not create the sheet")
            number = sheet["number"]
            for view in (plan, section, elevation):
                placed = json.loads(sheets.place_drawing(number, view["guid"], -1, -1, 20))
                if not placed.get("ok"):
                    raise ValueError(placed.get("error") or "could not place the view")
            schedule = json.loads(precast_schedule(storey.GlobalId))
            rows = [[row["mark"], row["name"], row["class"], row["type"], f'{row["volume"]:g}']
                    for row in schedule.get("rows") or []]
            table = json.loads(sheets.place_table(
                number, f"{name} Precast schedule",
                json.dumps(["Mark", "Name", "Class", "Type", "Volume (m3)"]), json.dumps(rows)))
            if not table.get("ok"):
                raise ValueError(table.get("error") or "could not place the schedule")
            titled = json.loads(sheets.set_title_block(
                number, json.dumps({"fields": {"title": f"{name} Shop drawing"}})))
            if not titled.get("ok"):
                raise ValueError(titled.get("error") or "could not set the title block")
            made.update({"sheet": number, "paper": paper, "views": 3, "table": 1})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made})


def delete_precast_joint(guid: str) -> str:
    """Remove a precast joint. One undo step."""
    joint = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(joint, JOINT_PSET) if joint is not None else {}
    if not data:
        return _fail("not a precast joint")

    def action():
        A._remove_products([joint])
        return 1, [joint.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
