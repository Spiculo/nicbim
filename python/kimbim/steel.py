# SPDX-License-Identifier: GPL-3.0-or-later
"""Steel connections (W3.6): a plate with bolts or a weld bead, as an ``IfcElementAssembly``.

A connection is placed at a point: a vertical plate, four or more bolts through it, or a weld bead
along its edge. The parts are aggregated to the assembly and keep ``KIMBIM_SteelConnection`` values.
Same protocol as app_bridge.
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

PSET = "KIMBIM_SteelConnection"
KINDS = ("bolted", "welded")


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _matrix(origin, x_axis=(1.0, 0.0, 0.0), y_axis=(0.0, 1.0, 0.0), z_axis=(0.0, 0.0, 1.0)):
    m = np.eye(4)
    m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = (np.array(x_axis, float), np.array(y_axis, float),
                                               np.array(z_axis, float), np.array(origin, float))
    return m


def create_connection(storey_guid: str, x, y, z, kind="bolted", plate_width=0.2, plate_height=0.2,
                      plate_thickness=0.01, bolts=4, material="Steel") -> str:
    """A bolted or welded plate connection centred at (x, y, z). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    kind = str(kind or "bolted").strip().lower()
    if kind not in KINDS:
        return _fail("a steel connection is bolted or welded")
    try:
        x, y, z, width, height, thickness = (float(v) for v in
                                             (x, y, z, plate_width, plate_height, plate_thickness))
        bolts = int(bolts)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.05 <= width <= 2.0 or not 0.05 <= height <= 2.0:
        return _fail("the plate must be between 5 cm and 2 m")
    if not 0.004 <= thickness <= 0.1:
        return _fail("the plate thickness must be between 4 mm and 10 cm")
    if not 0 <= bolts <= 12 or (kind == "bolted" and bolts < 1):
        return _fail("the connection needs 1 to 12 bolts")
    material = (material or "").strip()
    made = []

    def action():
        f = B._model
        assembly = ifcopenshell.api.root.create_entity(f, ifc_class="IfcElementAssembly",
                                                       name=f"{kind.title()} connection")
        assembly.ObjectType = kind.title()
        if hasattr(assembly, "PredefinedType"):
            try:
                assembly.PredefinedType = "USERDEFINED"
            except Exception:
                pass
        ifcopenshell.api.geometry.edit_object_placement(
            f, product=assembly, matrix=_matrix((x, y, z)), is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[assembly], relating_structure=storey)
        edge_material = materials.ensure(material, f) if material else None

        def finish(part):
            if part.ObjectPlacement is not None:
                part.ObjectPlacement.PlacementRelTo = assembly.ObjectPlacement
            ifcopenshell.api.aggregate.assign_object(f, products=[part], relating_object=assembly)
            if edge_material is not None:
                ifcopenshell.api.material.assign_material(f, products=[part], material=edge_material)
            layers.assign_active(part)
            renovation.stamp_new(part)
            made.append(part.GlobalId)
            return part

        plate = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate", name="Connection plate")
        rep = ifcopenshell.api.geometry.add_wall_representation(
            f, context=A._body_context(), length=width, height=height, thickness=thickness)
        ifcopenshell.api.geometry.assign_representation(f, product=plate, representation=rep)
        ifcopenshell.api.geometry.edit_object_placement(
            f, product=plate, matrix=_matrix((-width / 2.0, -thickness / 2.0, -height / 2.0)), is_si=True)
        finish(plate)

        if kind == "bolted":
            rows = max(1, math.ceil(bolts / 2))
            bolt_length = thickness * 3.0
            margin = 0.03
            for index in range(bolts):
                column = index % 2
                row = index // 2
                bx = -width / 4.0 if column == 0 else width / 4.0
                tz = 0.0 if rows == 1 else (row / (rows - 1)) - 0.5
                bz = max(-height / 2.0 + margin, min(height / 2.0 - margin, tz * (height - 2 * margin)))
                bolt = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMechanicalFastener",
                                                           name=f"Bolt {index + 1}")
                try:
                    bolt.PredefinedType = "BOLT"
                except Exception:
                    bolt.ObjectType = "BOLT"
                for attr, value in (("NominalDiameter", 0.012), ("NominalLength", bolt_length)):
                    if hasattr(bolt, attr):
                        try:
                            setattr(bolt, attr, value)
                        except Exception:
                            pass
                origin = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None)
                circle = f.createIfcCircleProfileDef("AREA", None, origin, 0.006)
                brep = ifcopenshell.api.geometry.add_profile_representation(
                    f, context=A._body_context(), profile=circle, depth=bolt_length)
                ifcopenshell.api.geometry.assign_representation(f, product=bolt, representation=brep)
                ifcopenshell.api.geometry.edit_object_placement(
                    f, product=bolt, matrix=_matrix((bx, -bolt_length / 2.0, bz),
                                                    x_axis=(1, 0, 0), y_axis=(0, 0, 1),
                                                    z_axis=(0, 1, 0)), is_si=True)
                finish(bolt)
        else:
            weld = ifcopenshell.api.root.create_entity(f, ifc_class="IfcMember", name="Weld")
            rep = ifcopenshell.api.geometry.add_wall_representation(
                f, context=A._body_context(), length=width, height=0.006, thickness=0.006)
            ifcopenshell.api.geometry.assign_representation(f, product=weld, representation=rep)
            ifcopenshell.api.geometry.edit_object_placement(
                f, product=weld, matrix=_matrix((-width / 2.0, -thickness / 2.0 - 0.003,
                                                 -height / 2.0 - 0.003)), is_si=True)
            finish(weld)

        pset = ifcopenshell.api.pset.add_pset(f, product=assembly, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Kind": kind, "PlateWidth": width, "PlateHeight": height,
            "PlateThickness": thickness, "Bolts": bolts if kind == "bolted" else 0,
            "Material": material})
        layers.assign_active(assembly)
        renovation.stamp_new(assembly)
        made.append(assembly.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made[-1] if made else "", "kind": kind,
                    "parts": len(made) - 1, "bolts": bolts if kind == "bolted" else 0})


def connections(storey_guid: str = "") -> str:
    """Every steel connection, or the connections on one level."""
    if B._model is None:
        return B._dump({"ok": True, "connections": []})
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
        try:
            check = json.loads(data.get("Check") or "null")
        except ValueError:
            check = None
        out.append({"guid": assembly.GlobalId, "name": assembly.Name or "",
                    "kind": data.get("Kind") or "", "plate_width": data.get("PlateWidth"),
                    "plate_height": data.get("PlateHeight"), "plate_thickness": data.get("PlateThickness"),
                    "bolts": data.get("Bolts") or 0, "material": data.get("Material") or "",
                    "check": check})
    return B._dump({"ok": True, "connections": out})


BOLT_DIAMETER = 0.012  # m, the fasteners create_connection makes
BOLT_FU = 800.0e6  # Pa, grade 8.8
PLATE_FU = 430.0e6  # Pa, S275
GAMMA_M2 = 1.25
WELD_SIZE = 0.006  # m
WELD_BETA = 0.9


def check_connection(guid: str, fx=0.0, fy=0.0, fz=0.0) -> str:
    """Check a connection against a force (kN): bolt shear and plate bearing for a bolted plate, or
    the weld throat for a welded one. Stores the result and is one undo step."""
    import ifcopenshell.api.pset

    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a steel connection")
    try:
        fx, fy, fz = float(fx), float(fy), float(fz)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    kind = str(data.get("Kind") or "bolted")
    try:
        width = float(data.get("PlateWidth") or 0.2)
        thickness = float(data.get("PlateThickness") or 0.01)
        bolts = int(data.get("Bolts") or 0)
    except (TypeError, ValueError):
        return _fail("the connection has no usable dimensions")
    area = math.pi * (BOLT_DIAMETER / 2.0) ** 2
    if kind == "bolted":
        shear = 0.6 * BOLT_FU * area / GAMMA_M2  # N per bolt
        bearing = 2.5 * PLATE_FU * BOLT_DIAMETER * thickness / GAMMA_M2  # N per bolt
        shear_total, bearing_total = bolts * shear, bolts * bearing
        capacity = min(shear_total, bearing_total)
        governing = "bolt shear" if shear_total <= bearing_total else "plate bearing"
        details = {"bolt_shear_kN": round(shear_total / 1000.0, 3),
                   "plate_bearing_kN": round(bearing_total / 1000.0, 3)}
    elif kind == "welded":
        throat = 0.7 * WELD_SIZE
        stress = PLATE_FU / (math.sqrt(3.0) * WELD_BETA * GAMMA_M2)  # Pa
        capacity = stress * throat * width
        governing = "weld"
        details = {"throat_mm": round(throat * 1000.0, 3),
                   "weld_stress_MPa": round(stress / 1.0e6, 3)}
    else:
        return _fail("not a steel connection")
    demand = math.sqrt(fx * fx + fy * fy + fz * fz)  # kN
    utilization = demand / (capacity / 1000.0) if capacity > 0 else float("inf")
    result = {"kind": kind, "governing": governing, "capacity_kN": round(capacity / 1000.0, 3),
              "demand_kN": round(demand, 3), "utilization": round(utilization, 4),
              "pass": utilization <= 1.0, "details": details}

    def action():
        pset = B._model.by_id(data["id"])
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={"Check": json.dumps(result)})
        return 1, [assembly.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, **result})


def delete_connection(guid: str) -> str:
    """Remove a connection and its parts. One undo step."""
    assembly = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(assembly, PSET) if assembly is not None else {}
    if not data:
        return _fail("not a steel connection")

    def action():
        A._remove_products([assembly])
        return 1, [assembly.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
