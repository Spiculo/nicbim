# SPDX-License-Identifier: GPL-3.0-or-later
"""gbXML export (W9.1): the thermal model as spaces with floor, roof and wall surfaces.

Each IfcSpace becomes a gbXML ``Space``: its outline is the floor, the same outline raised by the
space height is the roof, and each outline edge becomes a wall. Coordinates are world metres.
Same protocol as app_bridge (strings in, JSON out, never raise).
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ET

import ifcopenshell.api.aggregate
import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import ifcopenshell.util.placement
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import editing
from . import rooms


def _fail(message: str) -> str:
    return B._dump({"ok": False, "error": message})


def _area(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1]
                   - points[(i + 1) % n][0] * points[i][1] for i in range(n))) / 2


def _point(parent, x, y, z):
    point = ET.SubElement(parent, "CartesianPoint")
    for value in (x, y, z):
        ET.SubElement(point, "Coordinate").text = f"{float(value):.4f}"


def _surface(space_el, kind, points, z, ident):
    surface = ET.SubElement(space_el, "Surface", {"id": ident, "surfaceType": kind})
    geometry = ET.SubElement(surface, "PlanarGeometry")
    loop = ET.SubElement(geometry, "PolyLoop")
    for x, y in points:
        _point(loop, x, y, z)


def export_gbxml(path: str) -> str:
    """Write the model's spaces as gbXML. One file write."""
    if B._model is None:
        return _fail("no model open")
    project = next(iter(B._model.by_type("IfcProject")), None)
    name = (project.Name if project is not None and project.Name else "NicBim model")
    root = ET.Element("gbXML", {"xmlns": "http://www.gbxml.org/schema", "version": "0.37"})
    campus = ET.SubElement(root, "Campus", {"id": "campus-1"})
    ET.SubElement(campus, "Name").text = name
    building = ET.SubElement(campus, "Building", {"id": "building-1", "buildingType": "Unknown"})
    ET.SubElement(building, "Name").text = name
    s = A._scale()
    spaces = 0
    surfaces = 0
    for space in B._model.by_type("IfcSpace"):
        outline = editing._slab_outline_world(space)
        if len(outline) < 3:
            continue
        solid = editing._slab_solid(space)
        height = float(solid.Depth) * s if solid is not None else 3.0
        if height <= 0:
            height = 3.0
        placement = ifcopenshell.util.placement.get_local_placement(space.ObjectPlacement)
        z = float(placement[2][3]) * s
        area = _area(outline)
        zone_id = f"zone-{space.GlobalId}"
        zone = ET.SubElement(building, "Zone", {"id": zone_id})
        ET.SubElement(zone, "Name").text = space.LongName or space.Name or "Zone"
        space_el = ET.SubElement(building, "Space", {"id": f"space-{space.GlobalId}", "zoneId": zone_id})
        ET.SubElement(space_el, "Name").text = space.LongName or space.Name or "Space"
        ET.SubElement(space_el, "Area").text = f"{area:.3f}"
        ET.SubElement(space_el, "Volume").text = f"{area * height:.3f}"
        _surface(space_el, "Floor", list(reversed(outline)), z, f"floor-{space.GlobalId}")
        _surface(space_el, "Roof", outline, z + height, f"roof-{space.GlobalId}")
        for i, a in enumerate(outline):
            b = outline[(i + 1) % len(outline)]
            wall = [(a[0], a[1], z), (b[0], b[1], z), (b[0], b[1], z + height), (a[0], a[1], z + height)]
            surface = ET.SubElement(space_el, "Surface", {"id": f"wall-{space.GlobalId}-{i}",
                                                          "surfaceType": "ExteriorWall"})
            geometry = ET.SubElement(surface, "PlanarGeometry")
            loop = ET.SubElement(geometry, "PolyLoop")
            for point in wall:
                _point(loop, *point)
            surfaces += 1
        surfaces += 2
        spaces += 1
    if spaces == 0:
        return _fail("the model has no rooms to export")
    tree = ET.ElementTree(root)
    try:
        ET.indent(tree, space="  ")
    except AttributeError:  # Python < 3.9
        pass
    try:
        tree.write(path, encoding="utf-8", xml_declaration=True)
    except OSError as ex:
        return _fail(str(ex))
    return B._dump({"ok": True, "path": path, "spaces": spaces, "surfaces": surfaces})


def _text(element, tag: str, default: str = "") -> str:
    found = element.find(f"{{http://www.gbxml.org/schema}}{tag}")
    return (found.text or default) if found is not None else default


def _loop(surface) -> list:
    points = []
    for point in surface.findall(".//{http://www.gbxml.org/schema}CartesianPoint"):
        coordinates = [float(c.text) for c in point.findall("{http://www.gbxml.org/schema}Coordinate")]
        if len(coordinates) >= 2:
            points.append(coordinates[:3] if len(coordinates) >= 3 else [coordinates[0], coordinates[1], 0.0])
    return points


def import_gbxml(path: str, storey_guid: str = "") -> str:
    """Create IfcSpace rooms from a gbXML file's spaces. One undo step."""
    if B._model is None:
        return _fail("no model open")
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError) as ex:
        return _fail(f"cannot read {path}: {ex}")
    storey = A._by_guid(storey_guid) if storey_guid else next(iter(B._model.by_type("IfcBuildingStorey")), None)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return _fail("the model has no level")
    spaces = tree.getroot().findall(".//{http://www.gbxml.org/schema}Space")
    if not spaces:
        return _fail("the file has no spaces")
    s = A._scale()
    plan = []
    for space in spaces:
        floor = next((surface for surface in space.findall("{http://www.gbxml.org/schema}Surface")
                      if surface.get("surfaceType") == "Floor"), None)
        surfaces = space.findall("{http://www.gbxml.org/schema}Surface")
        if floor is None and surfaces:
            floor = surfaces[0]
        if floor is None:
            continue
        points = _loop(floor)
        if len(points) < 3:
            continue
        outline = [[round(p[0], 6), round(p[1], 6)] for p in points]
        z = min(p[2] for p in points)
        heights = [p[2] for surface in surfaces for p in _loop(surface)]
        height = (max(heights) - z) if heights and max(heights) > z else 3.0
        name = _text(space, "Name") or "Space"
        plan.append((name, outline, z, height))
    if not plan:
        return _fail("the file has no usable spaces")
    made = []

    def action():
        f = B._model
        for name, outline, z, height in plan:
            room = ifcopenshell.api.root.create_entity(f, ifc_class="IfcSpace", name=name)
            room.PredefinedType = "INTERNAL"
            room.LongName = name
            ifcopenshell.api.aggregate.assign_object(f, products=[room], relating_object=storey)
            matrix = np.eye(4)
            matrix[2][3] = z
            ifcopenshell.api.geometry.edit_object_placement(f, product=room, matrix=matrix, is_si=True)
            representation = ifcopenshell.api.geometry.add_slab_representation(
                f, context=A._body_context(), depth=height, polyline=outline)
            ifcopenshell.api.geometry.assign_representation(f, product=room, representation=representation)
            seed = ifcopenshell.api.pset.add_pset(f, product=room, name=rooms.PSET)
            ifcopenshell.api.pset.edit_pset(f, pset=seed, properties={
                "SeedX": sum(p[0] for p in outline) / len(outline),
                "SeedY": sum(p[1] for p in outline) / len(outline)})
            qto = ifcopenshell.api.pset.add_qto(f, product=room, name="Qto_SpaceBaseQuantities")
            ifcopenshell.api.pset.edit_qto(f, qto=qto, properties={
                "NetFloorArea": round(_area(outline), 6), "GrossFloorArea": round(_area(outline), 6),
                "Height": round(height, 6)})
            made.append(room.GlobalId)
        return len(made), made, []

    try:
        r = B._run(action)
    except Exception as ex:
        return _fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "count": len(made), "spaces": made})
