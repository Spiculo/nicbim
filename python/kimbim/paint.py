# SPDX-License-Identifier: GPL-3.0-or-later
"""Painted faces (W12.5): a thin ``IfcPlate`` over a picked planar face with a building material.

The face is the set of mesh triangles on the picked plane; their union is the painted region. The
plate is offset 1 mm outward and 4 mm thick, so it reads as a finish and round-trips to IFC. The
host and material are kept in ``KIMBIM_Paint``. One undo step per call.

Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.geom
import ifcopenshell.util.element
import numpy as np
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import split, unary_union

from . import app_bridge as B
from . import authoring as A
from . import materials

PSET = "KIMBIM_Paint"
THICKNESS = 0.004
OFFSET = 0.001


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _basis(normal):
    nx, ny, nz = (float(v) for v in normal)
    n = np.array([nx, ny, nz])
    length = float(np.linalg.norm(n))
    if length < 1e-12:
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    n /= length
    if abs(n[2]) > 1.0 - 1e-9:  # a horizontal face: world X and Y
        return np.array([1.0, 0.0, 0.0]), np.array([0.0, 1.0, 0.0])
    x_axis = np.array([n[1], -n[0], 0.0])
    x_axis /= np.linalg.norm(x_axis)
    y_axis = np.cross(n, x_axis)
    return x_axis, y_axis


def _storey(element):
    node = ifcopenshell.util.element.get_container(element) or \
        ifcopenshell.util.element.get_aggregate(element)
    for _ in range(8):
        if node is None or node.is_a("IfcBuildingStorey"):
            return node
        node = ifcopenshell.util.element.get_container(node) or \
            ifcopenshell.util.element.get_aggregate(node)
    return None


def _face_polygon(element, point, normal):
    """The picked face as (2D outline relative to `point`, x axis, y axis), or None."""
    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    shape = ifcopenshell.geom.create_shape(settings, element)
    verts = np.asarray(shape.geometry.verts, dtype=float).reshape(-1, 3)
    faces = np.asarray(shape.geometry.faces, dtype=np.int64).reshape(-1, 3)
    p = np.array([float(v) for v in point])
    n = np.array([float(v) for v in normal])
    if np.linalg.norm(n) < 1e-12:
        return None
    n /= np.linalg.norm(n)
    x_axis, y_axis = _basis(n)
    polygons = []
    for tri in faces:
        a, b, c = verts[tri[0]], verts[tri[1]], verts[tri[2]]
        tri_n = np.cross(b - a, c - a)
        if np.linalg.norm(tri_n) < 1e-12:
            continue
        tri_n /= np.linalg.norm(tri_n)
        if abs(float(np.dot(tri_n, n))) < 0.99:
            continue
        if max(abs(float(np.dot(n, v - p))) for v in (a, b, c)) > 0.002:
            continue
        pts = [(float(np.dot(v - p, x_axis)), float(np.dot(v - p, y_axis))) for v in (a, b, c)]
        polygon = Polygon(pts)
        if polygon.is_valid and polygon.area > 1e-9:
            polygons.append(polygon)
    if not polygons:
        return None
    merged = unary_union(polygons)
    parts = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    origin = Point(0.0, 0.0)
    chosen = next((poly for poly in parts if poly.contains(origin) or poly.touches(origin)), parts[0])
    outline = [(float(x), float(y)) for x, y in list(chosen.exterior.coords)[:-1]]
    if len(outline) < 3:
        return None
    return outline, x_axis, y_axis


def paint_face(guid: str, x, y, z, nx, ny, nz, material: str) -> str:
    """Paint the planar face under the picked point with a building material. One undo step."""
    if B._model is None:
        return _fail("no model open")
    element = A._by_guid(guid)
    if element is None or not element.is_a("IfcElement") or element.is_a("IfcOpeningElement"):
        return _fail("the picked face is not on a building element")
    material = (material or "").strip()
    if not material or materials._material_by_name(B._model, material) is None:
        return _fail(f"unknown building material {material}")
    try:
        point = (float(x), float(y), float(z))
        normal = (float(nx), float(ny), float(nz))
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    face = _face_polygon(element, point, normal)
    if face is None:
        return _fail("the picked point is not on a planar face")
    outline, x_axis, y_axis = face
    storey = _storey(element)
    if storey is None:
        return _fail("the element's level is unknown")
    n = np.array(normal)
    n /= np.linalg.norm(n)
    matrix = np.eye(4)
    matrix[:3, 0] = x_axis
    matrix[:3, 1] = y_axis
    matrix[:3, 2] = n
    matrix[:3, 3] = np.array(point) + n * OFFSET
    made = {}

    def action():
        f = B._model
        plate = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate", name=f"Paint {material}")
        plate.PredefinedType = "USERDEFINED"
        representation = ifcopenshell.api.geometry.add_slab_representation(
            f, context=A._body_context(), depth=THICKNESS, polyline=outline)
        ifcopenshell.api.geometry.assign_representation(f, product=plate, representation=representation)
        ifcopenshell.api.geometry.edit_object_placement(f, product=plate, matrix=matrix, is_si=True)
        ifcopenshell.api.spatial.assign_container(f, products=[plate], relating_structure=storey)
        pset = ifcopenshell.api.pset.add_pset(f, product=plate, name=PSET)
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
            "Host": element.GlobalId, "Material": material})
        made["guid"] = plate.GlobalId
        return 1, [plate.GlobalId], []

    from . import console

    try:
        with console.edit():
            B._run(action)
            r = json.loads(materials.assign_material(json.dumps([made["guid"]]), "material", material))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not assign the material")
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "host": element.GlobalId,
                    "material": material})


def _plate(f, element, storey, matrix, outline, material, region, made):
    """Create one paint plate for a region and return its GlobalId."""
    plate = ifcopenshell.api.root.create_entity(f, ifc_class="IfcPlate",
                                                name=f"Paint {material}" + (f" {region}" if region else ""))
    plate.PredefinedType = "USERDEFINED"
    representation = ifcopenshell.api.geometry.add_slab_representation(
        f, context=A._body_context(), depth=THICKNESS, polyline=outline)
    ifcopenshell.api.geometry.assign_representation(f, product=plate, representation=representation)
    ifcopenshell.api.geometry.edit_object_placement(f, product=plate, matrix=matrix, is_si=True)
    ifcopenshell.api.spatial.assign_container(f, products=[plate], relating_structure=storey)
    pset = ifcopenshell.api.pset.add_pset(f, product=plate, name=PSET)
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={
        "Host": element.GlobalId, "Material": material, "Region": region})
    made.append(plate.GlobalId)
    return plate.GlobalId


def split_face(guid: str, x, y, z, nx, ny, nz, ax, ay, az, bx, by, bz,
               material_a: str, material_b: str) -> str:
    """Split a picked planar face along a line into two painted regions with their own materials.

    The line passes through the two points A and B on the face plane; it is extended across the face
    before splitting, so short lines also cut it completely. One undo step.
    """
    if B._model is None:
        return _fail("no model open")
    element = A._by_guid(guid)
    if element is None or not element.is_a("IfcElement") or element.is_a("IfcOpeningElement"):
        return _fail("the picked face is not on a building element")
    material_a = str(material_a or "").strip()
    material_b = str(material_b or "").strip()
    for material in (material_a, material_b):
        if not material or materials._material_by_name(B._model, material) is None:
            return _fail(f"unknown building material {material}")
    try:
        point = np.array([float(x), float(y), float(z)])
        normal = np.array([float(nx), float(ny), float(nz)])
        first = np.array([float(ax), float(ay), float(az)])
        second = np.array([float(bx), float(by), float(bz)])
    except (TypeError, ValueError) as ex:
        return _fail(str(ex))
    face = _face_polygon(element, point, normal)
    if face is None:
        return _fail("the picked point is not on a planar face")
    outline, x_axis, y_axis = face
    polygon = Polygon(outline)
    if not polygon.is_valid or polygon.area <= 1e-9:
        return _fail("the picked face has no area")
    a2 = np.array([float(np.dot(first - point, x_axis)), float(np.dot(first - point, y_axis))])
    b2 = np.array([float(np.dot(second - point, x_axis)), float(np.dot(second - point, y_axis))])
    direction = b2 - a2
    if np.linalg.norm(direction) < 1e-9:
        return _fail("the split line needs two different points")
    direction /= np.linalg.norm(direction)
    minx, miny, maxx, maxy = polygon.bounds
    reach = 2.0 * ((maxx - minx) + (maxy - miny) + 1.0)
    line = LineString([a2 - direction * reach, b2 + direction * reach])
    cut = split(polygon, line)
    parts = [part for part in getattr(cut, "geoms", [cut])
             if part.geom_type == "Polygon" and part.area > 1e-9]
    if len(parts) != 2:
        return _fail("the split line must divide the face into two regions")
    parts.sort(key=lambda part: (round(part.centroid.x, 6), round(part.centroid.y, 6)))
    storey = _storey(element)
    if storey is None:
        return _fail("the element's level is unknown")
    n = normal / np.linalg.norm(normal)
    matrix = np.eye(4)
    matrix[:3, 0] = x_axis
    matrix[:3, 1] = y_axis
    matrix[:3, 2] = n
    matrix[:3, 3] = point + n * OFFSET
    made = []

    def action():
        f = B._model
        for part, material, region in ((parts[0], material_a, "A"), (parts[1], material_b, "B")):
            region_outline = [(float(px), float(py)) for px, py in list(part.exterior.coords)[:-1]]
            _plate(f, element, storey, matrix, region_outline, material, region, made)
        return len(made), made, []

    from . import console

    try:
        with console.edit():
            B._run(action)
            for plate_guid, material in zip(made, (material_a, material_b)):
                r = json.loads(materials.assign_material(json.dumps([plate_guid]), "material", material))
                if not r.get("ok"):
                    raise ValueError(r.get("error") or "could not assign the material")
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guids": made, "host": element.GlobalId,
                    "materials": [material_a, material_b],
                    "areas": [round(parts[0].area, 3), round(parts[1].area, 3)]})


def painted_faces() -> str:
    """Every painted face plate with its host and material."""
    if B._model is None:
        return B._dump({"ok": True, "painted": []})
    out = []
    for plate in [*B._model.by_type("IfcPlate"), *B._model.by_type("IfcCovering")]:  # D401: a fill applied to a wall
        data = ifcopenshell.util.element.get_pset(plate, PSET) or {}
        if not data.get("Host"):
            continue
        out.append({"guid": plate.GlobalId, "name": plate.Name or "",
                    "host": data.get("Host") or "", "material": data.get("Material") or "",
                    "region": data.get("Region") or ""})
    return B._dump({"ok": True, "painted": out})


def unpaint(guid: str) -> str:
    """Remove a painted face. One undo step."""
    plate = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(plate, PSET) if plate is not None else {}
    if not data or not data.get("Host"):
        return _fail("not a painted face")

    def action():
        A._remove_products([plate])
        return 1, [plate.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)
