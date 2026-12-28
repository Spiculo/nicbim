# SPDX-License-Identifier: GPL-3.0-or-later
"""Area plans (D182): gross and rentable areas from a level's rooms.

Gross is the union of the rooms' outlines (the slab footprint when the level has slabs), so overlapping
or duplicated rooms count once; rentable is the sum of the rooms' own areas. Both are square metres.
"""
from __future__ import annotations

import json

import ifcopenshell.util.element
from shapely.geometry import Polygon
from shapely.ops import unary_union

from . import app_bridge as B
from . import authoring as A
from . import rooms as R


def _slab_union(storey) -> float:
    from . import editing

    areas = []
    for slab in (e for e in B._model.by_type("IfcSlab") if A._by_guid(e.GlobalId) is not None):
        if ifcopenshell.util.element.get_container(slab) != storey:
            continue
        outline = editing._slab_outline_world(slab)
        if outline:
            polygon = Polygon([(float(x), float(y)) for x, y in outline])
            if polygon.is_valid and polygon.area > 1e-9:
                areas.append(polygon)
    return unary_union(areas).area if areas else 0.0


def massing_report() -> str:
    """D201: massing boxes with their footprint and volume, plus floor area per level."""
    if B._model is None:
        return A._fail("no model open")
    import ifcopenshell.util.element

    levels = sorted(B._model.by_type("IfcBuildingStorey"), key=A._elevation)
    by_level = {s.GlobalId: 0.0 for s in levels}
    boxes = []
    total_area = total_volume = 0.0
    for box in B._model.by_type("IfcBuildingElementProxy"):
        data = ifcopenshell.util.element.get_pset(box, "KIMBIM_Massing") or {}
        if data.get("Role") != "massing":
            continue
        width = float(data.get("Width") or 0.0)
        depth = float(data.get("Depth") or 0.0)
        height = float(data.get("Height") or 0.0)
        footprint = width * depth
        if footprint <= 0 or height <= 0:
            continue
        container = ifcopenshell.util.element.get_container(box)
        base = A._elevation(container) if container is not None else 0.0
        covered = []
        for level in levels:
            z = A._elevation(level)
            if base - 1e-6 <= z < base + height - 1e-6:
                by_level[level.GlobalId] += footprint
                covered.append(level.Name or "")
        boxes.append({"guid": box.GlobalId, "name": box.Name or "", "width": round(width, 3),
                      "depth": round(depth, 3), "height": round(height, 3),
                      "footprint": round(footprint, 3), "volume": round(footprint * height, 3),
                      "levels": covered})
        total_area += footprint * len(covered)
        total_volume += footprint * height
    return B._dump({"ok": True, "boxes": boxes,
                    "levels": [{"guid": s.GlobalId, "name": s.Name or "",
                                "elevation": round(A._elevation(s), 3),
                                "area": round(by_level[s.GlobalId], 3)} for s in levels],
                    "total_area": round(total_area, 3), "total_volume": round(total_volume, 3)})


AREA_PSET = "KIMBIM_Area"


def _area_of(points) -> float:
    n = len(points)
    return abs(sum(points[i][0] * points[(i + 1) % n][1] - points[(i + 1) % n][0] * points[i][1]
                   for i in range(n))) / 2


def _boundary_area(annotation) -> float:
    """m² inside an area boundary, with its curved edges."""
    from . import annotations as N
    from . import drafting as D

    data = N._read(annotation)
    ring = D.closed_polygon(data[0], N.world_points(annotation), True, D._bulges(N.extra_of(annotation))) if data else None
    return _area_of(ring) if ring else 0.0


def tag_text(boundary) -> str:
    """What an area's tag shows: its name (else its scheme) and its area in the project's unit."""
    from . import settings

    data = ifcopenshell.util.element.get_pset(boundary, AREA_PSET) or {}
    label = str(data.get("Name") or "") or str(data.get("Scheme") or "rentable").title()
    return f"{label} {settings.format_area(_boundary_area(boundary))}"


def _boundary_points(annotation) -> list:
    from . import annotations as N

    return [(float(x), float(y)) for x, y in N.world_points(annotation)]


def create_area_boundary(storey_guid: str, points_json: str, scheme: str = "rentable",
                         name: str = "") -> str:
    """A closed area boundary on a level; its area feeds the area plan. One undo step."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    if scheme not in ("gross", "rentable"):
        return A._fail("the area scheme is gross or rentable")
    try:
        points = [(float(x), float(y)) for x, y in json.loads(points_json)]
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad points: {ex}")
    if len(points) < 3:
        return A._fail("an area boundary needs at least three points")
    from . import console
    from . import drafting as D

    made = {}
    try:
        with console.edit():
            r = json.loads(D.add_drafting(storey_guid, "polyline", json.dumps(points),
                                          json.dumps({"closed": True})))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not add the boundary")
            annotation = B._model.by_guid(r["guid"])
            import ifcopenshell.api.pset

            pset = ifcopenshell.api.pset.add_pset(B._model, product=annotation, name=AREA_PSET)
            ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
                "IsAreaBoundary": True, "Scheme": scheme, "Name": (name or "").strip(),
                "Area": _area_of(points)})
            made["guid"] = annotation.GlobalId
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "scheme": scheme,
                    "area": round(_area_of(points), 3)})


def create_area(storey_guid: str, points_json: str, scheme: str = "rentable", name: str = "") -> str:
    """D392: an area in one step: its boundary and its tag. `points` is the outline (world metres), or one
    point inside a space that walls and room separators enclose."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    from . import console
    from . import drafting as D

    try:
        points = [(float(x), float(y)) for x, y in json.loads(points_json)]
    except (TypeError, ValueError) as ex:
        return A._fail(f"bad points: {ex}")
    if len(points) == 1:
        points = R.boundary(storey, *points[0])
        if points is None:
            return A._fail("click inside a space enclosed by walls")
    if not D.is_simple(points):
        return A._fail("the outline crosses itself")
    try:
        with console.edit():
            made = json.loads(create_area_boundary(storey_guid, json.dumps(points), scheme, name))
            if not made.get("ok"):
                raise ValueError(made.get("error"))
            tag = json.loads(create_area_tag(storey_guid, *R._label_point(points)))
            if not tag.get("ok"):
                raise ValueError(tag.get("error"))
            # the tag stands for this area even where areas overlap (a gross area around rentable ones)
            _link_tag(B._model.by_guid(tag["guid"]), B._model.by_guid(made["guid"]))
    except ValueError as ex:
        return A._fail(str(ex))
    return B._dump({"ok": True, "guid": made["guid"], "tag": tag["guid"], "scheme": scheme, "area": made["area"],
                    "geometry": console.step_geometry()})


def _link_tag(tag, boundary) -> None:
    import ifcopenshell.api.pset

    from . import annotations as N

    data = ifcopenshell.util.element.get_pset(tag, N.PSET) or {}
    ifcopenshell.api.pset.edit_pset(B._model, pset=B._model.by_id(data["id"]), properties={
        "AreaBoundary": boundary.GlobalId, "Text": tag_text(boundary)})


def mark_area_boundary(guid: str, scheme: str = "rentable", name: str = "") -> str:
    """Mark an existing closed polyline or fill as an area boundary. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    from . import annotations as N

    data = N._read(annotation) if annotation is not None and annotation.is_a("IfcAnnotation") else None
    if data is None or data[0] not in ("polyline", "fill"):
        return A._fail("select a closed polyline or fill")
    closed = data[0] == "fill" or bool(N.extra_of(annotation).get("Closed"))
    if not closed:
        return A._fail("the polyline must be closed")
    if scheme not in ("gross", "rentable"):
        return A._fail("the area scheme is gross or rentable")
    points = _boundary_points(annotation)
    if len(points) < 3:
        return A._fail("the boundary needs at least three points")
    import ifcopenshell.api.pset

    def action():
        pset = ifcopenshell.api.pset.add_pset(B._model, product=annotation, name=AREA_PSET)
        ifcopenshell.api.pset.edit_pset(B._model, pset=pset, properties={
            "IsAreaBoundary": True, "Scheme": scheme, "Name": (name or "").strip(),
            "Area": _area_of(points)})
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": annotation.GlobalId, "area": round(_area_of(points), 3)})


def area_boundaries(storey_guid: str) -> str:
    """Every area boundary on a level with its scheme, name and area (m²)."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    out = []
    for annotation in B._model.by_type("IfcAnnotation"):
        data = ifcopenshell.util.element.get_pset(annotation, AREA_PSET) or {}
        if not data.get("IsAreaBoundary") or ifcopenshell.util.element.get_container(annotation) != storey:
            continue
        points = _boundary_points(annotation)
        out.append({"guid": annotation.GlobalId, "scheme": data.get("Scheme") or "rentable",
                    "name": data.get("Name") or "", "area": round(_boundary_area(annotation), 3),
                    "points": [[round(x, 6), round(y, 6)] for x, y in points]})
    return B._dump({"ok": True, "boundaries": out})


def delete_area_boundary(guid: str) -> str:
    """Remove an area boundary; tags that pointed at it keep their last text. One undo step."""
    annotation = A._by_guid(guid) if B._model is not None else None
    data = ifcopenshell.util.element.get_pset(annotation, AREA_PSET) if annotation is not None else {}
    if not data or not data.get("IsAreaBoundary"):
        return A._fail("not an area boundary")

    def action():
        A._remove_products([annotation])
        return 1, [annotation.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump(r)


def create_area_tag(storey_guid: str, x, y) -> str:
    """A tag at (x, y) showing the area boundary that contains it; it follows the boundary. One step."""
    if B._model is None:
        return A._fail("no model open")
    try:
        x, y = float(x), float(y)
    except (TypeError, ValueError) as ex:
        return A._fail(str(ex))
    from . import annotations as N
    from . import drafting as D
    import ifcopenshell.api.pset

    found = None
    for boundary in json.loads(area_boundaries(storey_guid)).get("boundaries", []):
        if D.inside((x, y), boundary["points"]):
            found = boundary
            break
    if found is None:
        return A._fail("no area boundary contains that point")
    text = tag_text(B._model.by_guid(found["guid"]))
    from . import console

    made = {}
    try:
        with console.edit():
            r = json.loads(N.add_annotation(storey_guid, "text", json.dumps([[x, y]]), text))
            if not r.get("ok"):
                raise ValueError(r.get("error") or "could not add the tag")
            annotation = B._model.by_guid(r["guid"])
            data = ifcopenshell.util.element.get_pset(annotation, N.PSET) or {}
            pset = B._model.by_id(data["id"]) if data else None
            if pset is not None:
                ifcopenshell.api.pset.edit_pset(B._model, pset=pset,
                                                properties={"AreaBoundary": found["guid"]})
            made["guid"] = annotation.GlobalId
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({"ok": True, "guid": made["guid"], "text": text})


def area_plan(storey_guid: str) -> str:
    """{gross, rentable, rooms: [{guid, number, name, area}]} for a level, in m²."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(storey_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    items = json.loads(R.rooms(storey_guid)).get("rooms") or []
    polygons = [Polygon([(float(p[0]), float(p[1])) for p in room.get("points") or []]) for room in items]
    polygons = [p for p in polygons if p.is_valid and p.area > 1e-9]
    gross = _slab_union(storey) or (unary_union(polygons).area if polygons else 0.0)
    rentable = sum(float(room.get("area") or 0.0) for room in items)
    boundaries = json.loads(area_boundaries(storey_guid)).get("boundaries", [])
    schemes = {}
    for boundary in boundaries:
        schemes[boundary["scheme"]] = round(schemes.get(boundary["scheme"], 0.0) + boundary["area"], 3)
    return B._dump({"ok": True, "gross": round(gross, 3), "rentable": round(rentable, 3),
                    "rooms": [{"guid": room.get("guid"), "number": room.get("number") or "",
                               "name": room.get("name") or "",
                               "area": round(float(room.get("area") or 0.0), 3)} for room in items],
                    "boundaries": boundaries, "schemes": schemes})


# ---------------------------------------------------------------- colour schemes (W12.2)

COLORS = "area_colors"


def area_color_scheme() -> str:
    """The area colour scheme: the value field (scheme or name), the colour per value and every
    boundary's value and colour (empty when the value has none)."""
    from . import settings

    scheme = settings.current().get(COLORS) or {}
    by = scheme.get("by") or "scheme"
    entries = dict(scheme.get("entries") or {})
    default = scheme.get("default") or ""
    out = []
    for storey in (B._model.by_type("IfcBuildingStorey") if B._model is not None else ()):
        for boundary in json.loads(area_boundaries(storey.GlobalId)).get("boundaries", []):
            value = boundary["name"] if by == "name" else boundary["scheme"]
            out.append({**boundary, "value": value, "colour": entries.get(value) or default})
    out.sort(key=lambda row: (row["value"].lower(), row["guid"]))
    return B._dump({"ok": True, "by": by, "entries": entries, "default": default,
                    "legend": bool(scheme.get("legend")), "legend_title": scheme.get("legend_title") or "Areas",
                    "values": sorted({row["value"] for row in out}), "boundaries": out})


def set_area_color_scheme(changes_json: str) -> str:
    """Change the area colour scheme: by (scheme or name), entries ({value: #rrggbb}), the default
    colour, the legend flag and title. One undo step."""
    from . import settings

    try:
        changes = json.loads(changes_json)
        if not isinstance(changes, dict):
            raise ValueError
    except (TypeError, ValueError):
        return A._fail("bad colour scheme")
    scheme = dict(settings.current().get(COLORS) or {})
    for key in ("by", "entries", "default", "legend", "legend_title"):
        if key in changes:
            scheme[key] = changes[key]
    result = json.loads(settings.set_project_settings(json.dumps({COLORS: scheme})))
    if not result.get("ok"):
        return A._fail(result.get("error") or "could not save the colour scheme")
    return B._dump(result)
