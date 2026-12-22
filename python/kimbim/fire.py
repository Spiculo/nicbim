# SPDX-License-Identifier: GPL-3.0-or-later
"""Fire protection (W6.3 first part): sprinkler heads and a hydraulic demand.

A sprinkler head is an ``IfcFireSuppressionTerminal`` (``SPRINKLER``) with a body, a fire port and
``KIMBIM_Fire`` values. The demand uses the design density, area of operation, head flow and
pressure from ``fire_settings``. Same protocol as app_bridge.
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.geometry
import ifcopenshell.api.group
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import engsettings
from . import mep

PSET = "KIMBIM_Fire"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def place_sprinkler(storey_guid: str, x, y, z=2.7) -> str:
    """A sprinkler head at (x, y, z above the level). One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        x, y, z = float(x), float(y), float(z)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    if not 0.0 <= z <= 50.0:
        return _fail("the sprinkler height must be between 0 and 50 m")
    cfg = engsettings.get("fire_settings")
    made = {}

    def action():
        f = B._model
        head = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFireSuppressionTerminal", name="Sprinkler")
        head.PredefinedType = "SPRINKLER"
        s = A._scale()
        profile = f.createIfcCircleProfileDef(
            "AREA", None, f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)), None), 0.05 / s)
        representation = ifcopenshell.api.geometry.add_profile_representation(
            f, context=A._body_context(), profile=profile, depth=0.1)
        ifcopenshell.api.geometry.assign_representation(f, product=head, representation=representation)
        matrix = np.eye(4)
        matrix[2][3] = A._elevation(storey) + z
        ifcopenshell.api.geometry.edit_object_placement(f, product=head, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[head], relating_structure=storey)
        mep.add_ports(head, [{"point": (x, y, A._elevation(storey) + z + 0.1),
                              "direction": "SINK", "system": "fire"}])
        pset = ifcopenshell.api.pset.add_pset(f, product=head, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "HeadFlow": float(cfg["head_flow"]), "Coverage": float(cfg["coverage"])})
        made["guid"] = head.GlobalId
        return 1, [head.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def connect_sprinklers(guids_json: str, diameter="0.05", name: str = "Sprinklers") -> str:
    """Connect selected sprinkler heads with pipe rows, a fire system and a zone. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        guids = json.loads(guids_json)
        if not isinstance(guids, list) or not guids:
            raise ValueError
        diameter = float(diameter)
    except (TypeError, ValueError):
        return _fail("select at least one sprinkler head")
    if not 0.02 <= diameter <= 0.3:
        return _fail("the sprinkler pipe diameter must be between 2 and 30 cm")
    name = (name or "").strip() or "Sprinklers"
    heads = []
    for guid in guids:
        element = A._by_guid(str(guid))
        if element is None or not element.is_a("IfcFireSuppressionTerminal") \
                or getattr(element, "PredefinedType", None) != "SPRINKLER":
            return _fail(f"{guid} is not a sprinkler head")
        heads.append(element)
    storey = ifcopenshell.util.element.get_container(heads[0])
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the sprinkler heads have no level")
    if any(ifcopenshell.util.element.get_container(head) != storey for head in heads):
        return _fail("connect sprinkler heads on one level at a time")
    level = A._elevation(storey)

    def port_point(head):
        points = mep.port_points(head)
        return points[0][1] if points else None

    rows = []
    for head in heads:
        point = port_point(head)
        if point is None:
            return _fail("a sprinkler head has no port")
        for row in rows:
            if abs(row["y"] - float(point[1])) <= 0.5:
                row["heads"].append((head, point))
                break
        else:
            rows.append({"y": float(point[1]), "heads": [(head, point)]})
    for row in rows:
        row["heads"].sort(key=lambda pair: float(pair[1][0]))
    from . import console

    made = {"pipes": [], "rows": 0}
    try:
        with console.edit():
            system = mep._find_system(name) or mep._make_system(name, "fire")
            for row in rows:
                points = row["heads"]
                if len(points) < 2:
                    continue
                run_points = json.dumps([[float(p[0]), float(p[1]), float(p[2]) - level]
                                         for _head, p in points])
                result = json.loads(mep._run3d(storey.GlobalId, "pipe", run_points,
                                               diameter, diameter, name, "fire"))
                if not result.get("ok"):
                    raise ValueError(result.get("error") or "could not create a sprinkler pipe run")
                made["pipes"] += result.get("segments") or []
                made["rows"] += 1
            mep._join(system, heads)
            zone = ifcopenshell.api.root.create_entity(B._model, ifc_class="IfcZone",
                                                       name=f"{name} Zone")
            pipes = [A._by_guid(guid) for guid in made["pipes"]]
            ifcopenshell.api.group.assign_group(B._model, products=heads + pipes, group=zone)
            made.update({"system": system.GlobalId, "zone": zone.GlobalId})
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, **made, "heads": len(heads), "diameter": diameter})


def sprinkler_demand(system: str = "") -> str:
    """Heads, design area, flow and pressure for the sprinkler system (or the whole model)."""
    if B._model is None:
        return _fail("no model open")
    heads = [e for e in B._model.by_type("IfcFireSuppressionTerminal")
             if getattr(e, "PredefinedType", None) == "SPRINKLER"]
    if system:
        group = mep._find_system(system)
        if group is None:
            return _fail(f"unknown system {system}")
        members = set(mep.network(group)["elements"].values())
        heads = [head for head in heads if head in members]
    if not heads:
        return _fail("the model has no sprinkler heads")
    cfg = engsettings.get("fire_settings")
    density = float(cfg["density"])
    area = float(cfg["area"])
    head_flow = float(cfg["head_flow"])
    pressure = float(cfg["pressure"])
    coverage = float(cfg["coverage"])
    if coverage <= 0:
        return _fail("the sprinkler coverage must be positive")
    design_area = min(area, len(heads) * coverage)
    flow = max(density * design_area, math.ceil(design_area / coverage) * head_flow)
    return B._dump({"ok": True, "heads": len(heads), "design_area": round(design_area, 2),
                    "flow_l_min": round(flow, 1), "flow_l_s": round(flow / 60.0, 2),
                    "pressure_bar": pressure})
