# SPDX-License-Identifier: GPL-3.0-or-later
"""Terrain tools (D102): create a site mesh from survey points or contour polylines, flatten building
pads, list the terrains and delete one. Points are [x, y, z] in project units or strings with units;
the bridge takes world metres."""
from __future__ import annotations

import json

from ... import contours
from ... import terrain as T
from ..catalogue import AgentError, bridge, tool
from .common import lengths, level_guid

_LENGTH = {"type": ["number", "string"], "description": "Project units or a string with units (\"50cm\")."}
_POINT = {"type": "array", "items": _LENGTH, "description": "[x, y, z] in project units or strings with units."}
_POINT2 = {"type": "array", "items": _LENGTH, "description": "[x, y] in project units or strings with units."}
_LEVEL = {"type": "string", "description": "Level name or GlobalId."}
_TERRAIN = {"type": "string", "description": "GlobalId of the terrain."}


def _points(session, points, name: str) -> list[list[float]]:
    out = []
    for p in points:
        if not isinstance(p, (list, tuple)) or len(p) != 3:
            raise AgentError("bad_input", hint=f"{name} must be [x, y, z]")
        out.append(list(lengths(session, *p)))
    return out


def _pad_points(session, points) -> list[list[float]]:
    out = []
    for p in points:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            raise AgentError("bad_input", hint="each pad point must be [x, y]")
        out.append(list(lengths(session, *p)))
    return out


def _options(session, name: str, spacing) -> str:
    options = {"name": name} if name else {}
    if spacing is not None:
        options["spacing"] = lengths(session, spacing)[0]
    return json.dumps(options)


@tool("terrain.create", {"required": ["level", "points"], "properties": {
    "level": _LEVEL,
    "points": {"type": "array", "items": _POINT, "description": "Survey points, at least three."},
    "name": {"type": "string", "description": "Terrain name (default \"Terrain\")."},
    "spacing": {**_LENGTH, "description": "Sample spacing kept in the property set (optional)."}}},
    writes=True)
def create(session, level, points, name="", spacing=None):
    """Create a terrain mesh from survey points ([x, y, z]) on a level, triangulated in plan."""
    storey = level_guid(level)
    r = bridge(T.create_terrain, storey, json.dumps(_points(session, points, "points")),
               _options(session, name, spacing))
    return {"guids": [r["guid"]], "triangles": r["triangles"], "bounds_m": r["bounds"]}


@tool("terrain.from_contours", {"required": ["level", "contours"], "properties": {
    "level": _LEVEL,
    "contours": {"type": "array", "items": {"type": "array", "items": _POINT},
                 "description": "Contour polylines, each at least two [x, y, z] points."},
    "name": {"type": "string", "description": "Terrain name (default \"Terrain\")."},
    "spacing": {**_LENGTH, "description": "Sample spacing along the contours (default 2 m)."}}},
    writes=True)
def from_contours(session, level, contours, name="", spacing="2m"):
    """Create a terrain mesh from contour polylines, sampled along each segment before triangulating."""
    storey = level_guid(level)
    sampled = [_points(session, contour, "each contour") for contour in contours]
    r = bridge(T.create_terrain_from_contours, storey, json.dumps(sampled),
               _options(session, name, spacing))
    return {"guids": [r["guid"]], "triangles": r["triangles"], "bounds_m": r["bounds"]}


@tool("terrain.pad", {"required": ["terrain", "points", "elevation"], "properties": {
    "terrain": _TERRAIN,
    "points": {"type": "array", "items": _POINT2,
               "description": "Closed pad outline, at least three [x, y] points."},
    "elevation": {**_LENGTH, "description": "Elevation to flatten the pad to."}}}, writes=True)
def pad(session, terrain, points, elevation):
    """Flatten the terrain vertices inside a closed outline to one elevation (a building pad)."""
    r = bridge(T.set_building_pad, terrain, json.dumps(_pad_points(session, points)),
               lengths(session, elevation)[0])
    return {"guid": r["guid"], "pads": r["pads"], "triangles": r["triangles"]}


@tool("terrain.pads", {"required": ["terrain"], "properties": {"terrain": _TERRAIN}})
def pads(session, terrain):
    """List a terrain's building pads: outline points and elevation."""
    return {"pads": bridge(T.list_building_pads, terrain)["pads"]}


@tool("terrain.pad_volumes", {"required": ["terrain"], "properties": {"terrain": _TERRAIN}})
def pad_volumes(session, terrain):
    """Cut and fill volumes (m3) for each building pad, against the surface before the pads."""
    return bridge(T.pad_cut_fill, terrain)


@tool("terrain.clear_pads", {"required": ["terrain"], "properties": {"terrain": _TERRAIN}}, writes=True)
def clear_pads(session, terrain):
    """Remove a terrain's building pads and restore the surface kept before the first pad."""
    r = bridge(T.clear_building_pads, terrain)
    return {"guid": r["guid"], "pads": 0, "triangles": r["triangles"]}


@tool("terrain.list", {})
def list_terrains(session):
    """List the terrains: GlobalId, name, point count, triangle count and world bounds."""
    return {"terrains": bridge(T.list_terrains)["terrains"]}


@tool("terrain.delete", {"required": ["guid"], "properties": {
    "guid": {"type": "string", "description": "GlobalId of the terrain."}}}, writes=True)
def delete(session, guid):
    """Delete a terrain."""
    bridge(T.delete_terrain, guid)
    return {"removed": guid}


# ---------------------------------------------------------------- site drawings (W7.4)

@tool("site.contours", {"required": ["terrain"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "interval": {"type": "number", "description": "Contour interval in metres (default 0.5)."}}})
def site_contours(session, terrain, interval=0.5):
    """Contour polylines of a terrain at a fixed elevation interval."""
    return bridge(contours.terrain_contours, terrain, str(interval))


@tool("site.plan", {"required": ["terrain"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "name": {"type": "string", "description": "Worksheet name (default Site Plan)."},
    "interval": {"type": "number", "description": "Contour interval in metres (default 0.5)."}}}, writes=True)
def site_plan(session, terrain, name="Site Plan", interval=0.5):
    """A site-plan worksheet with contours, property lines and a north arrow. One undo step."""
    return bridge(contours.create_site_plan, name, terrain, str(interval))


# ---------------------------------------------------------------- subregions (W7.2)

@tool("terrain.create_subregion", {"required": ["terrain", "points"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "points": {"type": "array", "minItems": 3, "items": {"type": "array"}},
    "name": {"type": "string"},
    "material": {"type": "string"},
    "offset": {"type": "number", "description": "Height offset in metres."}}}, writes=True)
def terrain_create_subregion(session, terrain, points, name="", material="", offset=0.0):
    """A named terrain region with its own material and height offset. One undo step."""
    return bridge(terrain.create_subregion, terrain, json.dumps(points), name, material, str(offset))


@tool("terrain.subregions", {"required": ["terrain"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."}}})
def terrain_subregions(session, terrain):
    """The terrain's subregions with area, elevation range and cut/fill."""
    return bridge(terrain.subregions, terrain)


@tool("terrain.delete_subregion", {"required": ["terrain", "subregion"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "subregion": {"type": "string", "description": "Subregion id."}}}, writes=True)
def terrain_delete_subregion(session, terrain, subregion):
    """Remove a terrain subregion. One undo step."""
    return bridge(terrain.delete_subregion, terrain, subregion)


# ---------------------------------------------------------------- grading (W7.3)

@tool("terrain.grade_point", {"required": ["terrain", "at", "elevation"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "elevation": {"type": "number", "description": "Target height in metres."},
    "radius": {"type": "number", "description": "Grade radius in metres (default 3)."}}}, writes=True)
def terrain_grade_point(session, terrain, at, elevation, radius=3.0):
    """Flatten a circular area of a terrain to an elevation. One undo step."""
    return bridge(terrain.grade_to_point, terrain, at[0], at[1], elevation, radius)


@tool("terrain.spot_elevation", {"required": ["terrain", "at"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "level": {"type": "string", "description": "Level for the symbol (default: first)."}}}, writes=True)
def terrain_spot(session, terrain, at, level=""):
    """A spot elevation symbol at a plan point on the terrain. One undo step."""
    return bridge(terrain.terrain_spot_elevation, terrain, at[0], at[1], level_guid(level) if level else "")


@tool("terrain.slope", {"required": ["terrain", "at"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}}})
def terrain_slope(session, terrain, at):
    """The terrain's slope (percent) and downhill bearing at a point."""
    return bridge(terrain.terrain_slope_at, terrain, at[0], at[1])


@tool("terrain.grade_line", {"required": ["terrain", "start", "end", "elevation"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "elevation": {"type": "number"},
    "width": {"type": "number", "description": "Corridor width in metres (default 3)."}}}, writes=True)
def terrain_grade_line(session, terrain, start, end, elevation, width=3.0):
    """Flatten a corridor along a line to an elevation. One undo step."""
    return bridge(terrain.grade_to_line, terrain, start[0], start[1], end[0], end[1], elevation, width)


@tool("terrain.slope_arrow", {"required": ["terrain", "at"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "level": {"type": "string", "description": "Level for the arrow (default: first)."}}}, writes=True)
def terrain_slope_arrow(session, terrain, at, level=""):
    """A downhill arrow with a slope label. One undo step."""
    return bridge(terrain.slope_arrow, terrain, level_guid(level) if level else "", at[0], at[1])


@tool("terrain.split_subregion", {"required": ["terrain", "subregion"], "properties": {
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "subregion": {"type": "string", "description": "Subregion id from terrain.subregions."}}}, writes=True)
def terrain_split_subregion(session, terrain, subregion):
    """Split the mesh along a subregion boundary and apply its height offset. One undo step."""
    return bridge(terrain.split_subregion, terrain, subregion)


@tool("terrain.spot_level", {"required": ["worksheet", "terrain", "at"], "properties": {
    "worksheet": {"type": "string", "description": "Site-plan worksheet GlobalId."},
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "at": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}}}, writes=True)
def terrain_spot_level(session, worksheet, terrain, at):
    """A spot level cross and elevation label on a site plan. One undo step."""
    return bridge(contours.site_spot_level, worksheet, terrain, at[0], at[1])


@tool("terrain.spot_grid", {"required": ["worksheet", "terrain"], "properties": {
    "worksheet": {"type": "string", "description": "Site-plan worksheet GlobalId."},
    "terrain": {"type": "string", "description": "Terrain GlobalId."},
    "spacing": {"type": "number", "description": "Grid spacing in metres (default 5)."}}}, writes=True)
def terrain_spot_grid(session, worksheet, terrain, spacing=5.0):
    """Spot levels on a grid across the terrain. One undo step."""
    return bridge(contours.site_spot_grid, worksheet, terrain, spacing)
