# SPDX-License-Identifier: GPL-3.0-or-later
"""Model lines (W12.4): 3D polylines in the model, stored as an ``IfcAnnotation`` with a Curve3D body.

Unlike drafting lines (view-only), a model line has real 3D coordinates and shows in every view that
draws the model. The line is one undo step; same protocol as app_bridge.
"""
from __future__ import annotations

import json

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.representation
import numpy as np

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_ModelLine"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def create_model_line(storey_guid: str, points_json: str, pen=None) -> str:
    """A 3D model line on a level: [x, y, z] points in world metres. One undo step."""
    if B._model is None:
        return _fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("unknown level")
    try:
        points = [[float(v) for v in p] for p in json.loads(points_json)]
        if len(points) < 2 or any(len(p) != 3 for p in points):
            raise ValueError
    except (TypeError, ValueError):
        return _fail("a model line needs at least two [x, y, z] points")
    if any(np.linalg.norm(np.array(b) - np.array(a)) < 1e-9 for a, b in zip(points, points[1:])):
        return _fail("the model line has a zero-length segment")
    s = A._scale()
    made = {}

    def action():
        f = B._model
        annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name="Model line")
        annotation.ObjectType = "MODELLINE"
        ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=storey)
        ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=np.eye(4), is_si=True)
        curve = f.createIfcPolyline([f.createIfcCartesianPoint((x / s, y / s, z / s)) for x, y, z in points])
        representation = f.createIfcShapeRepresentation(A._body_context(), "Body", "Curve3D", [curve])
        ifcopenshell.api.geometry.assign_representation(f, product=annotation, representation=representation)
        pset = ifcopenshell.api.pset.add_pset(f, product=annotation, name=PSET)
        properties = {"IsModelLine": True}
        if pen is not None:
            properties["Pen"] = int(pen)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=properties)
        made["guid"] = annotation.GlobalId
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"]})


def _points(annotation) -> list:
    representation = ifcopenshell.util.representation.get_representation(
        annotation, "Model", "Body", "MODEL_VIEW")
    if representation is None:
        return []
    s = A._scale()
    for item in representation.Items or ():
        if item.is_a("IfcPolyline"):
            return [[round(float(c) * s, 6)
                     for c in (list(p.Coordinates) + [0.0] * (3 - len(p.Coordinates)))]
                    for p in item.Points]
    return []


def model_line_from_shape(guid: str) -> str:
    """Turn a selected 2D line, polyline or spline into a 3D model line at its level. One undo step."""
    if B._model is None:
        return _fail("no model open")
    from . import annotations as N

    annotation = A._by_guid(guid)
    data = N._read(annotation) if annotation is not None and annotation.is_a("IfcAnnotation") else None
    if data is None or data[0] not in ("line", "polyline", "spline"):
        return _fail("select a line, polyline or spline")
    container = ifcopenshell.util.element.get_container(annotation)
    if container is None or not container.is_a("IfcBuildingStorey"):
        return _fail("the shape is not on a level")
    z = A._elevation(container)
    points = [[float(p[0]), float(p[1]), z] for p in N.world_points(annotation)]
    from . import console

    made = {}
    try:
        with console.edit():
            r = json.loads(create_model_line(container.GlobalId, json.dumps(points)))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not create the model line")
            made["guid"] = r["guid"]
            A._remove_products([annotation])
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "points": len(points)})


def model_lines(storey_guid: str = "") -> str:
    """Every model line, or the lines on one level, with their 3D points."""
    if B._model is None:
        return B._dump({"ok": True, "lines": []})
    storey = A._by_guid(storey_guid) if storey_guid else None
    if storey_guid and (storey is None or not storey.is_a("IfcBuildingStorey")):
        return _fail("unknown level")
    out = []
    for annotation in B._model.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
        if not data.get("IsModelLine"):
            continue
        container = ifcopenshell.util.element.get_container(annotation)
        if storey is not None and container != storey:
            continue
        points = _points(annotation)
        if len(points) < 2:
            continue
        out.append({"guid": annotation.GlobalId, "level": container.GlobalId if container else "",
                    "pen": data.get("Pen"), "points": points})
    return B._dump({"ok": True, "lines": out})


def delete_model_line(guid: str) -> str:
    """Remove a model line. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(annotation, PSET) if annotation is not None else {}
    if not data or not data.get("IsModelLine"):
        return _fail("not a model line")

    def action():
        A._remove_products([annotation])
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
