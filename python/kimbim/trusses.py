# SPDX-License-Identifier: GPL-3.0-or-later
"""Trusses (W3.5): a parametric parallel-chord truss as an ``IfcElementAssembly``.

The truss spans two points with a height, a number of panels and a member width. It has top and bottom
chords, a vertical at every internal panel point and one diagonal per panel, all ``IfcMember`` parts
aggregated to the assembly with ``KIMBIM_Truss`` values. Same protocol as app_bridge.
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
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import layers
from . import materials
from . import renovation

PSET = "KIMBIM_Truss"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def create_truss(storey_guid: str, x1, y1, x2, y2, height=2.0, panels=6, width=0.12,
                 material="Steel") -> str:
    """A parallel-chord truss from (x1, y1) to (x2, y2). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x1, y1, x2, y2 = (float(v) for v in (x1, y1, x2, y2))
        height, width = float(height), float(width)
        panels = int(panels)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    span = math.dist((x1, y1), (x2, y2))
    if span < 0.5:
        return _fail("the truss needs a span of at least 50 cm")
    if not 0.2 <= height <= 10.0:
        return _fail("the truss height must be between 20 cm and 10 m")
    if not 2 <= panels <= 40:
        return _fail("the truss needs 2 to 40 panels")
    if not 0.02 <= width <= 0.5:
        return _fail("the member width must be between 2 and 50 cm")
    if span / panels < 0.2:
        return _fail("the panels are too short")
    material = (material or "").strip()
    ux, uy = (x2 - x1) / span, (y2 - y1) / span
    made = []

    def action():
        f = B._model
        assembly = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElementAssembly", name="Truss")
        try:
            assembly.PredefinedType = "TRUSS"
        except Exception:
            assembly.ObjectType = "TRUSS"
        matrix = np.eye(4)
        matrix[:3, 0] = [ux, uy, 0.0]
        matrix[:3, 1] = [-uy, ux, 0.0]
        matrix[:3, 2] = [0.0, 0.0, 1.0]
        matrix[:3, 3] = [x1, y1, A._elevation(storey)]
        ifcopenshell.api.geometry.edit_object_placement(f, product=assembly, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[assembly], relating_structure=storey)

        def member(name, length, member_height, member_thickness, local_matrix, predefined):
            m = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name=name)
            try:
                m.PredefinedType = predefined
            except Exception:
                m.ObjectType = predefined
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=A._body_context(), length=length, height=member_height,
                thickness=member_thickness)
            ifcopenshell.api.geometry.assign_representation(f, product=m, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(f, product=m, matrix=local_matrix, is_si=True)
            if m.ObjectPlacement is not None:
                m.ObjectPlacement.PlacementRelTo = assembly.ObjectPlacement
            ifcopenshell.api.aggregate.assign_object(f, products=[m], relating_object=assembly)
            if material:
                ifcopenshell.api.material.assign_material(
                    f, products=[m], material=materials.ensure(material, f))
            layers.assign_active(m)
            renovation.stamp_new(m)
            made.append(m.GlobalId)
            return m

        def local(origin, x_axis=None):
            m = np.eye(4)
            x_axis = np.array([1.0, 0.0, 0.0]) if x_axis is None else np.asarray(x_axis, dtype=float)
            x_axis = x_axis / np.linalg.norm(x_axis)
            y_axis = np.array([0.0, 1.0, 0.0])
            z_axis = np.cross(x_axis, y_axis)
            m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = x_axis, y_axis, z_axis, origin
            return m

        member("Bottom chord", span, width, width, local([0.0, 0.0, 0.0]), "CHORD")
        member("Top chord", span, width, width, local([0.0, 0.0, height - width]), "CHORD")
        step = span / panels
        for i in range(1, panels):
            member(f"Vertical {i}", width, height, width,
                   local([i * step - width / 2.0, 0.0, 0.0]), "BRACE")
        for i in range(panels):
            x0, x1p = i * step, (i + 1) * step
            run = x1p - x0
            length = math.hypot(run, height - width)
            x_axis = [run / length, 0.0, (height - width) / length]
            member(f"Diagonal {i + 1}", length, width, width,
                   local([x0, 0.0, 0.0], x_axis), "BRACE")

        pset = ifcopenshell.api.pset.add_pset(f, product=assembly, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Span": span, "Height": height, "Panels": panels, "Width": width, "Material": material})
        layers.assign_active(assembly)
        renovation.stamp_new(assembly)
        made.append(assembly.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made[-1] if made else "", "span": span, "height": height,
                    "panels": panels, "members": len(made) - 1})


def trusses(storey_guid: str = "") -> str:
    """Every truss, or the trusses on one level, with span, height and panel count."""
    if B._model is None:
        return B._dump({"ok": True, "trusses": []})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    out = []
    for assembly in B._model.by_type("IfcElementAssembly"):
        data = ifcopenshell.util.element.get_pset(assembly, PSET) or {}
        if not data:
            continue
        container = ifcopenshell.util.element.get_container(assembly)
        if storey is not None and container != storey:
            continue
        out.append({"guid": assembly.GlobalId, "name": assembly.Name or "",
                    "span": data.get("Span"), "height": data.get("Height"),
                    "panels": data.get("Panels"), "width": data.get("Width"),
                    "material": data.get("Material") or ""})
    return B._dump({"ok": True, "trusses": out})


def _joints(assembly, data) -> list:
    """The bottom and top chord joints in world metres, bottom then top at each panel point."""
    import ifcopenshell.util.placement

    try:
        span = float(data.get("Span") or 0.0)
        height = float(data.get("Height") or 0.0)
        panels = int(data.get("Panels") or 0)
    except (TypeError, ValueError):
        return []
    if span <= 0.0 or panels <= 0 or height <= 0.0:
        return []
    matrix = ifcopenshell.util.placement.get_local_placement(assembly.ObjectPlacement)
    scale = A._scale()
    step = span / panels
    out = []
    for i in range(panels + 1):
        for z in (0.0, height):
            local = np.array([i * step, 0.0, z])
            world = matrix[:3, :3] @ local + matrix[:3, 3] / scale
            out.append({"index": len(out), "x": round(float(world[0]), 6),
                        "y": round(float(world[1]), 6), "z": round(float(world[2]), 6)})
    return out


def _loads(data) -> list:
    try:
        loads = json.loads(data.get("Loads") or "[]")
    except ValueError:
        return []
    return [load for load in loads if isinstance(load, dict)] if isinstance(loads, list) else []


def truss_joints(guid: str) -> str:
    """The truss joints with their world coordinates, bottom and top at each panel point."""
    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a truss")
    joints = _joints(assembly, data)
    return B._dump({"ok": True, "joints": joints, "count": len(joints)})


def add_truss_load(guid: str, joint, fx=0.0, fy=0.0, fz=0.0, case="") -> str:
    """A point load at a truss joint (forces in kN). One undo step."""
    import ifcopenshell.api.pset

    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a truss")
    joints = _joints(assembly, data)
    try:
        joint, fx, fy, fz = int(joint), float(fx), float(fy), float(fz)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0 <= joint < len(joints):
        return _fail("unknown truss joint")
    loads = _loads(data) + [{"joint": joint, "fx": fx, "fy": fy, "fz": fz,
                             "case": str(case or "")}]

    def action():
        pset = B._model.by_id(data["id"])
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Loads": json.dumps(loads)})
        return 1, [assembly.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "index": len(loads) - 1, "load": loads[-1]})


def truss_loads(guid: str) -> str:
    """The point loads on a truss, with the joint's world position."""
    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a truss")
    joints = _joints(assembly, data)
    out = []
    for index, load in enumerate(_loads(data)):
        joint = joints[load["joint"]] if isinstance(load.get("joint"), int) and 0 <= load["joint"] < len(joints) else None
        out.append({"index": index, "joint": load.get("joint"), "fx": load.get("fx"),
                    "fy": load.get("fy"), "fz": load.get("fz"), "case": load.get("case") or "",
                    "x": joint["x"] if joint else None, "y": joint["y"] if joint else None,
                    "z": joint["z"] if joint else None})
    return B._dump({"ok": True, "loads": out, "count": len(out)})


def delete_truss_load(guid: str, index) -> str:
    """Remove a truss point load. One undo step."""
    import ifcopenshell.api.pset

    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a truss")
    try:
        index = int(index)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    loads = _loads(data)
    if not 0 <= index < len(loads):
        return _fail("no such truss load")
    removed = loads.pop(index)

    def action():
        pset = B._model.by_id(data["id"])
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Loads": json.dumps(loads)})
        return 1, [assembly.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "removed": removed})


def delete_truss(guid: str) -> str:
    """Remove a truss and its members. One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a truss")

    def action():
        A._remove_products([assembly])
        return 1, [assembly.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
