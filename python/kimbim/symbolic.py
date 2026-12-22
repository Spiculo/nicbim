# SPDX-License-Identifier: GPL-3.0-or-later
"""Symbolic lines (W12.4): view-only 2D lines attached to a host element.

Unlike model lines (3D, shown in every view) a symbolic line belongs to an element and appears only
in plan and detail drawings, following the host. Points are stored in the host's local frame, in
metres, so moving the host moves the line. Same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import numpy as np

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_Symbolic"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _matrix(element):
    if element is None or element.ObjectPlacement is None:
        return np.eye(4)
    return np.array(ifcopenshell.util.placement.get_local_placement(element.ObjectPlacement), dtype=float)


def _storey(element):
    node = ifcopenshell.util.element.get_container(element) or \
        ifcopenshell.util.element.get_aggregate(element)
    for _ in range(8):
        if node is None or node.is_a("IfcBuildingStorey"):
            return node
        node = ifcopenshell.util.element.get_container(node) or \
            ifcopenshell.util.element.get_aggregate(node)
    return None


def create_symbolic_line(host_guid: str, points_json: str, pen=None) -> str:
    """A view-only line attached to an element; [x, y, z] points in world metres. One undo step."""
    if B._model is None:
        return _fail("no model open")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("the symbolic line needs a host element")
    try:
        points = json.loads(points_json)
        parsed = []
        for point in points:
            values = [float(v) for v in point]
            if len(values) == 2:
                values.append(0.0)
            if len(values) != 3:
                raise ValueError
            parsed.append(values)
        if len(parsed) < 2:
            raise ValueError
    except (TypeError, ValueError):
        return _fail("a symbolic line needs at least two [x, y, z] points")
    if any(np.linalg.norm(np.array(b) - np.array(a)) < 1e-9 for a, b in zip(parsed, parsed[1:])):
        return _fail("the symbolic line has a zero-length segment")
    storey = _storey(host)
    if storey is None:
        return _fail("the host has no level")
    unit = ifcopenshell.util.unit.calculate_unit_scale(B._model) or 1.0
    inverse = np.linalg.inv(_matrix(host))
    local = []
    for x, y, z in parsed:
        point = inverse @ np.array([x / unit, y / unit, z / unit, 1.0])
        local.append([round(float(v) * unit, 9) for v in point[:3]])
    made = {}

    def action():
        f = B._model
        annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name="Symbolic line")
        annotation.ObjectType = "SYMBOLICLINE"
        ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=np.eye(4), is_si=True)
        pset = ifcopenshell.api.pset.add_pset(f, product=annotation, name=PSET)
        properties = {"IsSymbolicLine": True, "Host": host.GlobalId, "Points": json.dumps(local)}
        if pen is not None:
            properties["Pen"] = int(pen)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=properties)
        made["guid"] = annotation.GlobalId
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "host": host.GlobalId, "points": len(parsed)})


def symbolic_lines(host_guid: str = "") -> str:
    """Every symbolic line, or the lines of one host, with their world points."""
    if B._model is None:
        return B._dump({"ok": True, "lines": []})
    unit = ifcopenshell.util.unit.calculate_unit_scale(B._model) or 1.0
    out = []
    for annotation in B._model.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
        if not data.get("IsSymbolicLine"):
            continue
        host = A._by_guid(data.get("Host") or "")
        if host is None or (host_guid and host.GlobalId != host_guid):
            continue
        try:
            local = [[float(v) for v in point] for point in json.loads(data.get("Points") or "[]")]
        except (TypeError, ValueError):
            continue
        if len(local) < 2:
            continue
        matrix = _matrix(host)
        points = []
        for lx, ly, lz in local:
            point = matrix @ np.array([lx / unit, ly / unit, lz / unit, 1.0]) * unit
            points.append([round(float(v), 6) for v in point[:3]])
        out.append({"guid": annotation.GlobalId, "host": host.GlobalId,
                    "pen": data.get("Pen"), "points": points})
    return B._dump({"ok": True, "lines": out})


def delete_symbolic_line(guid: str) -> str:
    """Remove a symbolic line. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(annotation, PSET) if annotation is not None else {}
    if not data or not data.get("IsSymbolicLine"):
        return _fail("not a symbolic line")

    def action():
        A._remove_products([annotation])
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def symbolic_line_from_shape(shape_guid: str, host_guid: str) -> str:
    """Turn a selected 2D line or polyline into a symbolic line of an element. One undo step."""
    if B._model is None:
        return _fail("no model open")
    from . import annotations as N
    from . import console

    shape = A._by_guid(shape_guid)
    data = N._read(shape) if shape is not None and shape.is_a("IfcAnnotation") else None
    if data is None or data[0] not in ("line", "polyline", "spline"):
        return _fail("select a line, polyline or spline")
    host = A._by_guid(host_guid)
    if host is None or not host.is_a("IfcElement") or host.is_a("IfcOpeningElement"):
        return _fail("select the host element")
    points = N.world_points(shape)
    if len(points) < 2:
        return _fail("the shape needs at least two points")
    made = {}
    try:
        with console.edit():
            r = json.loads(create_symbolic_line(host.GlobalId, json.dumps(points)))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the symbolic line")
            made["guid"] = r["guid"]
            A._remove_products([shape])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "host": host.GlobalId})
