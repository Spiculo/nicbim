# SPDX-License-Identifier: GPL-3.0-or-later
"""Property lines (W7.1): closed parcels with bearings, distances and area on the site.

A parcel is an ``IfcAnnotation`` (``ObjectType=PARCEL``) with a closed 3D polyline, contained in the
``IfcSite``; ``KIMBIM_Parcel`` keeps its name and area. Bearings are degrees clockwise from north.
Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import math

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.representation
import numpy as np

from . import app_bridge as B
from . import authoring as A

PSET = "KIMBIM_Parcel"


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _area(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1]
                   - points[(i + 1) % n][0] * points[i][1] for i in range(n))) / 2


def _bearing(a, b) -> float:
    """Degrees clockwise from north (+Y)."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360.0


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


def create_parcel(points_json: str, name: str = "Parcel", site_guid: str = "") -> str:
    """A closed property line on the site. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        points = [[float(v) for v in p] for p in json.loads(points_json)]
        if len(points) < 3 or any(len(p) != 3 for p in points):
            raise ValueError
    except (TypeError, ValueError):
        return _fail("a parcel needs at least three [x, y, z] points")
    site = A._by_guid(site_guid) if site_guid else next(iter(B._model.by_type("IfcSite")), None)
    if site is None or not site.is_a("IfcSite"):
        return _fail("the model has no site")
    s = A._scale()
    area = _area(points)
    made = {}

    def action():
        f = B._model
        annotation = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=name)
        annotation.ObjectType = "PARCEL"
        ifcopenshell.api.spatial.assign_container(f, products=[annotation], relating_structure=site)
        ifcopenshell.api.geometry.edit_object_placement(f, product=annotation, matrix=np.eye(4), is_si=True)
        curve = f.createIfcPolyline([f.createIfcCartesianPoint((x / s, y / s, z / s)) for x, y, z in points])
        representation = f.createIfcShapeRepresentation(A._body_context(), "Body", "Curve3D", [curve])
        ifcopenshell.api.geometry.assign_representation(f, product=annotation, representation=representation)
        pset = ifcopenshell.api.pset.add_pset(f, product=annotation, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Name": (name or "").strip(), "Area": area})
        made["guid"] = annotation.GlobalId
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "area": round(area, 3)})


def parcels() -> str:
    """Every parcel with its points, area, perimeter and segment bearings."""
    if B._model is None:
        return B._dump({"ok": True, "parcels": []})
    out = []
    for annotation in B._model.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, PSET) or {}
        if not data:
            continue
        points = _points(annotation)
        if len(points) < 3:
            continue
        segments = []
        perimeter = 0.0
        for i, a in enumerate(points):
            b = points[(i + 1) % len(points)]
            distance = math.dist(a[:2], b[:2])
            perimeter += distance
            segments.append({"bearing": round(_bearing(a, b), 2), "distance": round(distance, 3)})
        out.append({"guid": annotation.GlobalId, "name": data.get("Name") or annotation.Name or "",
                    "area": round(_area(points), 3), "perimeter": round(perimeter, 3),
                    "points": points, "segments": segments})
    return B._dump({"ok": True, "parcels": out})


def delete_parcel(guid: str) -> str:
    """Remove a parcel. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(annotation, PSET) if annotation is not None else {}
    if not data:
        return _fail("not a parcel")

    def action():
        A._remove_products([annotation])
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def create_parcel_tag(guid: str, x, y) -> str:
    """A text tag at (x, y) with the parcel's name and area. One undo step."""
    if B._model is None:
        return _fail("no model open")
    annotation = A._by_guid(guid)
    data = ifcopenshell.util.element.get_pset(annotation, PSET) if annotation is not None else {}
    if not data:
        return _fail("not a parcel")
    storey = next(iter(B._model.by_type("IfcBuildingStorey")), None)
    if storey is None:
        return _fail("the model has no level for the tag")
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    from . import annotations as N

    points = _points(annotation)
    text = f"{data.get('Name') or 'Parcel'} {_area(points):.2f} m²"
    r = json.loads(N.add_annotation(storey.GlobalId, "text", json.dumps([[x, y]]), text))
    if not r.get("ok"):
        return _fail(r.get("error") or "could not add the tag")
    return B._dump({"ok": True, "guid": r["guid"], "text": text})


SITE_BOUNDARY = "FootPrint"


def set_site_boundary(parcel_guid: str) -> str:
    """Use a parcel's outline as the IfcSite footprint boundary. One undo step."""
    if B._model is None:
        return _fail("no model open")
    parcel = A._by_guid(parcel_guid)
    data = ifcopenshell.util.element.get_pset(parcel, PSET) if parcel is not None else {}
    if not data:
        return _fail("not a parcel")
    points = _points(parcel)
    if len(points) < 3:
        return _fail("the parcel has no outline")
    site = next(iter(B._model.by_type("IfcSite")), None)
    if site is None:
        return _fail("the model has no site")
    scale = A._scale()
    made = {}

    def action():
        f = B._model
        curve = f.createIfcPolyline([f.createIfcCartesianPoint((x / scale, y / scale, z / scale))
                                     for x, y, z in points])
        representation = f.createIfcShapeRepresentation(
            A._body_context(), SITE_BOUNDARY, "Curve3D", [curve])
        shape = site.Representation
        others = [rep for rep in (shape.Representations if shape is not None else ())
                  if rep.RepresentationIdentifier != SITE_BOUNDARY]
        site.Representation = f.createIfcProductDefinitionShape(None, None, [representation, *others])
        made["guid"] = site.GlobalId
        return 1, [site.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "site": made["guid"], "points": len(points),
                    "area": round(_area(points), 3)})


def site_boundary() -> str:
    """The IfcSite footprint boundary (points, area and perimeter), or empty when unset."""
    if B._model is None:
        return B._dump({"ok": True, "points": [], "area": 0.0, "perimeter": 0.0})
    site = next(iter(B._model.by_type("IfcSite")), None)
    if site is None or site.Representation is None:
        return B._dump({"ok": True, "points": [], "area": 0.0, "perimeter": 0.0})
    scale = A._scale()
    for representation in site.Representation.Representations or ():
        if representation.RepresentationIdentifier != SITE_BOUNDARY:
            continue
        for item in representation.Items or ():
            if item.is_a("IfcPolyline"):
                points = [[round(float(c) * scale, 6) for c in
                           (list(point.Coordinates) + [0.0] * (3 - len(point.Coordinates)))]
                          for point in item.Points]
                if len(points) < 3:
                    continue
                perimeter = sum(math.dist(points[i][:2], points[(i + 1) % len(points)][:2])
                                for i in range(len(points)))
                return B._dump({"ok": True, "points": points, "area": round(_area(points), 3),
                                "perimeter": round(perimeter, 3)})
    return B._dump({"ok": True, "points": [], "area": 0.0, "perimeter": 0.0})


def clear_site_boundary() -> str:
    """Remove the IfcSite footprint boundary. One undo step."""
    if B._model is None:
        return _fail("no model open")
    site = next(iter(B._model.by_type("IfcSite")), None)
    if site is None:
        return _fail("the model has no site")
    if site.Representation is None or not any(
            rep.RepresentationIdentifier == SITE_BOUNDARY
            for rep in site.Representation.Representations or ()):
        return _fail("the site has no boundary")

    def action():
        f = B._model
        shape = site.Representation
        others = [rep for rep in (shape.Representations if shape is not None else ())
                  if rep.RepresentationIdentifier != SITE_BOUNDARY]
        site.Representation = f.createIfcProductDefinitionShape(None, None, others) if others else None
        return 1, [site.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
