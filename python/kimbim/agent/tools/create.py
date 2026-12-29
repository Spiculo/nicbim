# SPDX-License-Identifier: GPL-3.0-or-later
"""Create tools: types, wall, slab, column, beam, opening, room (D102). Lengths go through units.parse_length;
types are chosen by name or GlobalId and default to the first listed."""
from __future__ import annotations

import json
import math

from ... import app_bridge as B
from ... import areas
from ... import authoring as A
from ... import levels as L
from ... import parcels
from ... import rooms
from .. import messages, units
from ..catalogue import SELECTOR, AgentError, bridge, tool
from .common import lengths, level_guid, pick_type, point

KINDS = ("wall", "slab", "column", "beam", "door", "window")
_LISTERS = {"wall": A.wall_types, "slab": A.slab_types, "column": A.column_types, "beam": A.beam_types}
_LENGTH = {"type": ["number", "string"], "description": "Project units or a string with units (\"50cm\")."}
_POINT = {"type": "array", "items": _LENGTH, "description": "[x, y] in project units or strings with units."}
_TYPE = {"type": "string", "description": "Type name or GlobalId (create.types lists them); default the first."}
_LEVEL = {"type": "string", "description": "Level name or GlobalId."}


def _types(kind: str, create_defaults: bool = True) -> list[dict]:
    """The types of a kind. Creating the defaults of a model that has none is a model change: only write tools do."""
    if kind in ("door", "window"):
        return bridge(A.opening_types, kind, create_defaults)["types"]
    return bridge(_LISTERS[kind], create_defaults)["types"]


def _type(kind: str, ref) -> str:
    return pick_type(_types(kind), ref)


def _level_info(level: str) -> dict:
    guid = level_guid(level)
    info = next((r for r in json.loads(L.levels_table())["levels"] if r["guid"] == guid), None)
    if info is not None:
        return info
    # A NicBim model is a storey below the building: the create tools can draw the unit in it too.
    storey = next(r for r in json.loads(A.storeys())["storeys"] if r["guid"] == guid)
    return {**storey, "height": storey.get("height") or 3.0}


def _level_height(info: dict) -> float:
    return info["height"] or 3.0  # the top level has no next one: 3 m


@tool("create.types", {"required": ["kind"], "properties": {
    "kind": {"type": "string", "enum": list(KINDS)}}})
def types(session, kind):
    """List the types you can create of a kind: GlobalId, name and size (wall thickness, default door/window sizes)."""
    found = _types(kind, create_defaults=False)  # a read tool changes nothing
    out = {"kind": kind, "types": found}
    if not found:
        out["hint"] = f"The project has no {kind} types yet; a create tool makes the defaults when no type is given."
    return out


@tool("create.wall", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT, "height": _LENGTH, "type": _TYPE,
    "join": {"type": "boolean", "description": "Join the ends to walls that meet them (default true)."}}},
    writes=True)
def wall(session, level, start, end, height=None, type="", join=True):
    """Create a straight wall on a level. Its ends join the walls they touch unless join is false."""
    storey = level_guid(level)
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    h = lengths(session, height)[0] if height is not None else _level_height(_level_info(level))
    wall_type = _type("wall", type)
    js = bridge(A.wall_join_at, storey, x1, y1)["guid"] if join else ""
    je = bridge(A.wall_join_at, storey, x2, y2)["guid"] if join else ""
    r = bridge(A.create_wall, storey, wall_type, x1, y1, x2, y2, h, js, je)
    return {"guids": [r["guid"]], "length_m": round(math.dist((x1, y1), (x2, y2)), 6), "height_m": round(h, 6)}


@tool("create.slab", {"required": ["level"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "items": _POINT, "description": "Outline, at least 3 points."},
    "from_walls": SELECTOR, "type": _TYPE,
    "offset": {**_LENGTH, "description": "Top of the slab above the level (default 0)."}}}, writes=True)
def slab(session, level, points=None, from_walls=None, type="", offset=0):
    """Create a slab on a level from an outline or from a closed loop of walls (the outline follows their outer faces)."""
    storey = level_guid(level)
    if (points is None) == (from_walls is None):
        raise AgentError("bad_input", hint="give points or from_walls, not both")
    if points is not None:
        outline = [list(point(session, p, "points")) for p in points]
    else:
        outline = bridge(A.slab_outline_from_walls, json.dumps(session.resolve(from_walls)))["points"]
    off = lengths(session, offset)[0]
    r = bridge(A.create_slab, storey, _type("slab", type), json.dumps(outline), off)
    return {"guids": [r["guid"]], "points_m": outline}


@tool("create.curtain_wall", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT, "height": _LENGTH,
    "spacing": {**_LENGTH, "description": "Mullion spacing (default 1.5 m)."},
    "panel_thickness": {**_LENGTH, "description": "Glass panel thickness (default 4 cm)."},
    "spacings": {"type": "array", "items": _LENGTH,
                 "description": "Custom bay widths from the wall start; the last bay takes the remainder."},
    "mullion_profile": {"type": "string", "enum": ["rectangle", "circle"],
                        "description": "Mullion section (default rectangle)."}}},
    writes=True)
def curtain_wall(session, level, start, end, height=None, spacing="1.5m", panel_thickness="4cm",
                 spacings=None, mullion_profile="rectangle"):
    """Create an IfcCurtainWall on a level, with its glazed panel and mullion spacing."""
    storey = level_guid(level)
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    h = lengths(session, height)[0] if height is not None else _level_height(_level_info(level))
    r = bridge(A.create_curtain_wall, storey, x1, y1, x2, y2, h,
               lengths(session, spacing)[0], lengths(session, panel_thickness)[0],
               json.dumps([lengths(session, value)[0] for value in (spacings or [])]),
               mullion_profile)
    return {"guids": [r["guid"]], "length_m": round(math.dist((x1, y1), (x2, y2)), 6), "height_m": round(h, 6)}


@tool("create.update_curtain_wall", {"required": ["curtain_wall"], "properties": {
    "curtain_wall": {"type": "string", "description": "GlobalId of the curtain wall."},
    "height": _LENGTH, "spacing": {**_LENGTH, "description": "Mullion spacing."},
    "panel_thickness": {**_LENGTH, "description": "Glass panel thickness."},
    "spacings": {"type": "array", "items": _LENGTH,
                 "description": "Custom bay widths; an empty list returns to uniform spacing."},
    "mullion_profile": {"type": "string", "enum": ["rectangle", "circle"]}}}, writes=True)
def update_curtain_wall(session, curtain_wall, height=None, spacing=None, panel_thickness=None,
                        spacings=None, mullion_profile=""):
    """Change a curtain wall's height, mullion spacing, panel thickness or bay widths and rebuild it."""
    changes = {}
    if height is not None:
        changes["height"] = lengths(session, height)[0]
    if spacing is not None:
        changes["spacing"] = lengths(session, spacing)[0]
    if panel_thickness is not None:
        changes["panel_thickness"] = lengths(session, panel_thickness)[0]
    if spacings is not None:
        changes["spacings"] = [lengths(session, value)[0] for value in spacings]
    if mullion_profile:
        changes["mullion_profile"] = mullion_profile
    if not changes:
        raise AgentError("bad_input", hint="give height, spacing, panel_thickness or spacings")
    r = bridge(A.update_curtain_wall, curtain_wall, json.dumps(changes))
    return {"guids": [r["guid"]], "height_m": round(r["height"], 6), "spacing_m": round(r["spacing"], 6),
            "panel_thickness_m": round(r["panel_thickness"], 6), "spacings_m": r.get("spacings") or [],
            "mullion_profile": r.get("mullion_profile") or "rectangle", "parts": r["parts"]}


@tool("create.curtain_panel", {"required": ["curtain_wall", "index"], "properties": {
    "curtain_wall": {"type": "string", "description": "GlobalId of the curtain wall."},
    "index": {"type": "integer", "description": "Bay index, from 0 at the wall's start (create.curtain_wall_info lists them)."},
    "kind": {"type": "string", "enum": ["glass", "vent", "solid", "open"],
             "description": "Glass (default), glass with a part that opens for air, an opaque solid panel, or an open bay with no panel."},
    "thickness": {**_LENGTH, "description": "Panel thickness; solid panels default to 10 cm."}}},
    writes=True)
def curtain_panel(session, curtain_wall, index, kind="glass", thickness=None):
    """Change one bay of a curtain wall: make it glass, glass that opens (vent), an opaque solid panel, or open."""
    changes = {"kind": kind}
    if thickness is not None:
        changes["thickness"] = lengths(session, thickness)[0]
    r = bridge(A.set_curtain_panel, curtain_wall, int(index), json.dumps(changes))
    return {"guids": [r["guid"]], "panels": r["panels"]}


@tool("create.curtain_wall_info", {"required": ["curtain_wall"], "properties": {
    "curtain_wall": {"type": "string", "description": "GlobalId of the curtain wall."}}})
def curtain_wall_info(session, curtain_wall):
    """Read a curtain wall's settings and its bays (index, span, kind, thickness)."""
    return bridge(A.curtain_wall_info, curtain_wall)


@tool("create.curtain_panel_copy", {"required": ["curtain_wall", "from_index", "to"], "properties": {
    "curtain_wall": {"type": "string", "description": "GlobalId of the curtain wall."},
    "from_index": {"type": "integer", "description": "Bay index to copy from."},
    "to": {"type": "array", "items": {"type": "integer"}, "description": "Target bay indices."}}}, writes=True)
def curtain_panel_copy(session, curtain_wall, from_index, to):
    """Copy one bay's kind and thickness to other bays."""
    r = bridge(A.copy_curtain_panel, curtain_wall, int(from_index), json.dumps([int(i) for i in to]))
    return {"guids": [r["guid"]], "panels": r["panels"]}


@tool("create.curtain_panel_move", {"required": ["curtain_wall", "from_index", "to_index"], "properties": {
    "curtain_wall": {"type": "string", "description": "GlobalId of the curtain wall."},
    "from_index": {"type": "integer", "description": "Bay index to move."},
    "to_index": {"type": "integer", "description": "Bay index it swaps with."}}}, writes=True)
def curtain_panel_move(session, curtain_wall, from_index, to_index):
    """Swap two bays' kind and thickness."""
    r = bridge(A.swap_curtain_panels, curtain_wall, int(from_index), int(to_index))
    return {"guids": [r["guid"]], "panels": r["panels"]}


@tool("create.slab_edge", {"required": ["slab"], "properties": {
    "slab": {"type": "string", "description": "GlobalId of the slab."},
    "width": _LENGTH, "depth": _LENGTH}},
    writes=True)
def slab_edge(session, slab, width="2cm", depth="20cm"):
    """Add a raised edge around a slab, one IfcMember per side."""
    r = bridge(A.add_slab_edge, slab, lengths(session, width)[0], lengths(session, depth)[0])
    return {"guids": r["edges"]}


@tool("create.column", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT, "height": _LENGTH, "type": _TYPE,
    "rotation": {"type": ["number", "string"], "description": "Degrees (90, \"90deg\") or \"1.57rad\"."}}}, writes=True)
def column(session, level, at, height=None, type="", rotation=0):
    """Create a column standing on a level."""
    storey = level_guid(level)
    x, y = point(session, at, "at")
    h = lengths(session, height)[0] if height is not None else _level_height(_level_info(level))
    try:
        turn = math.radians(units.parse_angle(rotation))
    except ValueError:
        raise AgentError("bad_input", hint=messages.text("hint_bad_angle", value=rotation)) from None
    r = bridge(A.create_column, storey, _type("column", type), x, y, h, turn)
    return {"guids": [r["guid"]], "height_m": round(h, 6)}


@tool("create.beam", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT, "type": _TYPE,
    "top": {**_LENGTH, "description": "Height of the beam's top above the level (default the level's height)."}}},
    writes=True)
def beam(session, level, start, end, top=None, type=""):
    """Create a beam between two points on a level."""
    storey = level_guid(level)
    info = _level_info(level)
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    above = lengths(session, top)[0] if top is not None else _level_height(info)
    r = bridge(A.create_beam, storey, _type("beam", type), x1, y1, x2, y2, info["elevation"] + above)
    return {"guids": [r["guid"]], "top_m": round(info["elevation"] + above, 6)}


@tool("create.opening", {"required": ["kind", "wall", "along"], "properties": {
    "kind": {"type": "string", "enum": ["door", "window"]},
    "wall": {"type": "string", "description": "GlobalId of the wall."},
    "along": {**_LENGTH, "description": "Distance from the wall's start to the centre of the opening."},
    "width": _LENGTH, "height": _LENGTH, "sill": {**_LENGTH, "description": "Bottom above the wall's base."},
    "type": _TYPE}}, writes=True)
def opening(session, kind, wall, along, width=None, height=None, sill=None, type=""):
    """Put a door or window in a wall. Sizes default to the type's own."""
    try:
        host = B._model.by_guid(wall)
    except RuntimeError:
        host = None
    if host is None or not host.is_a("IfcWall"):
        raise AgentError("not_found", what=wall)
    type_guid = _type(kind, type)
    base = A._opening_defaults(B._model.by_guid(type_guid))
    width_m, height_m, sill_m = [lengths(session, v)[0] if v is not None else d
                                 for v, d in zip((width, height, sill), base)]
    r = bridge(A.insert_opening, kind, wall, type_guid, lengths(session, along)[0], width_m, height_m, sill_m)
    return {"guids": [r["guid"]], "width_m": round(width_m, 6), "height_m": round(height_m, 6),
            "sill_m": round(sill_m, 6)}


@tool("create.room", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT, "name": {"type": "string"}}}, writes=True)
def room(session, level, at, name=""):
    """Create a room filling the walled-in space around a point."""
    x, y = point(session, at, "at")
    r = bridge(rooms.create_room, level_guid(level), x, y, name)
    return {"guids": [r["guid"]]}


@tool("rooms.separator", {"required": ["level", "points"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "minItems": 2, "items": _POINT}}}, writes=True)
def room_separator(session, level, points):
    """Draw a room separator: a line that bounds rooms where there is no wall. Its ends should touch walls or
    other separators; the rooms it crosses are re-fitted. Not shown on drawings. One undo step."""
    path = [list(point(session, p, "points")) for p in points]
    return {"guids": [bridge(rooms.create_room_separator, level_guid(level), json.dumps(path))["guid"]]}


@tool("rooms.dwelling", {"required": ["rooms"], "properties": {
    "rooms": {"type": "array", "items": {"type": "string"}, "minItems": 1, "description": "GlobalIds of rooms."},
    "name": {"type": "string", "description": "The dwelling, for example 101. Empty: the rooms are in no dwelling."}}}, writes=True)
def rooms_dwelling(session, rooms, name=""):
    """Put rooms in a dwelling (an apartment or a house). A rule can count the rooms of each dwelling. One undo step."""
    bridge(B.set_dwelling, json.dumps(rooms), name)
    from ... import rooms as _rooms

    return {"dwellings": [{"name": z.Name or "", "rooms": [s.GlobalId for s in _rooms.rooms_of(z)]} for z in _rooms.dwellings()]}


@tool("rooms.color_scheme", {})
def rooms_color_scheme(session):
    """The room colour scheme: the field, the colour per value, and every room's value and colour."""
    return bridge(rooms.color_scheme)


@tool("rooms.set_color_scheme", {"properties": {
    "field": {"type": "string", "enum": ["name", "number", "longname"]},
    "entries": {"type": "object", "description": "Room value -> #rrggbb."},
    "default": {"type": "string", "description": "Fallback colour #rrggbb, or empty for none."}}}, writes=True)
def rooms_set_color_scheme(session, field=None, entries=None, default=None):
    """Change the room colour scheme; plans fill each room with its colour. One undo step."""
    changes = {}
    if field is not None:
        changes["field"] = field
    if entries is not None:
        changes["entries"] = entries
    if default is not None:
        changes["default"] = default
    return bridge(rooms.set_color_scheme, json.dumps(changes))


@tool("areas.plan", {"required": ["level"], "properties": {"level": _LEVEL}})
def area_plan(session, level):
    """Gross and rentable areas of a level (m2), with each room's area."""
    return bridge(B.area_plan, level_guid(level))


@tool("areas.create", {"required": ["level", "points"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "minItems": 1, "items": _POINT,
                               "description": "The outline (at least 3 points), or one point inside a walled-in space."},
    "scheme": {"type": "string", "enum": ["gross", "rentable"]},
    "name": {"type": "string"}}}, writes=True)
def area_create(session, level, points, scheme="rentable", name=""):
    """Create an area with its tag (its name, or its scheme, and its area). One undo step."""
    path = [list(point(session, p, "points")) for p in points]
    r = bridge(areas.create_area, level_guid(level), json.dumps(path), scheme, name)
    return {"guids": [r["guid"], r["tag"]], "area": r.get("area")}


@tool("areas.create_boundary", {"required": ["level", "points"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "items": _POINT,
                               "description": "Outline, at least 3 points."},
    "scheme": {"type": "string", "enum": ["gross", "rentable"]},
    "name": {"type": "string"}}}, writes=True)
def area_boundary(session, level, points, scheme="rentable", name=""):
    """Create a closed area boundary on a level. One undo step."""
    path = [list(point(session, p, "points")) for p in points]
    r = bridge(areas.create_area_boundary, level_guid(level), json.dumps(path), scheme, name)
    return {"guids": [r["guid"]] if r.get("guid") else [], "area": r.get("area")}


@tool("areas.mark_boundary", {"required": ["element"], "properties": {
    "element": {"type": "string", "description": "GlobalId of a closed polyline or fill."},
    "scheme": {"type": "string", "enum": ["gross", "rentable"]},
    "name": {"type": "string"}}}, writes=True)
def area_mark_boundary(session, element, scheme="rentable", name=""):
    """Mark an existing closed polyline or fill as an area boundary. One undo step."""
    r = bridge(areas.mark_area_boundary, element, scheme, name)
    return {"guids": [r["guid"]] if r.get("guid") else [], "area": r.get("area")}


@tool("areas.boundaries", {"required": ["level"], "properties": {"level": _LEVEL}})
def area_boundaries(session, level):
    """Every area boundary on a level with its scheme, name and area."""
    return bridge(areas.area_boundaries, level_guid(level))


@tool("areas.delete_boundary", {"required": ["boundary"], "properties": {
    "boundary": {"type": "string", "description": "Boundary GlobalId."}}}, writes=True)
def area_boundary_delete(session, boundary):
    """Remove an area boundary. One undo step."""
    return bridge(areas.delete_area_boundary, boundary)


@tool("areas.colors", {})
def area_colors(session):
    """The area colour scheme: value field, colours and every boundary's value and colour."""
    return bridge(areas.area_color_scheme)


@tool("areas.set_colors", {"properties": {
    "by": {"type": "string", "enum": ["scheme", "name"]},
    "entries": {"type": "object", "additionalProperties": {"type": "string"},
                "description": "Area scheme or name to #rrggbb."},
    "default": {"type": "string"}, "legend": {"type": "boolean"},
    "legend_title": {"type": "string"}}}, writes=True)
def area_set_colors(session, by="", entries=None, default="", legend=None, legend_title=""):
    """Change the area colour scheme. One undo step."""
    changes = {}
    if by:
        changes["by"] = by
    if entries is not None:
        changes["entries"] = entries
    if default:
        changes["default"] = default
    if legend is not None:
        changes["legend"] = legend
    if legend_title:
        changes["legend_title"] = legend_title
    return bridge(areas.set_area_color_scheme, json.dumps(changes))


@tool("areas.tag", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT}}, writes=True)
def area_tag(session, level, at):
    """Tag the area boundary that contains a point; the tag follows the boundary. One undo step."""
    x, y = point(session, at, "at")
    r = bridge(areas.create_area_tag, level_guid(level), x, y)
    return {"guids": [r["guid"]] if r.get("guid") else [], "text": r.get("text")}


# ---------------------------------------------------------------- property lines (W7.1)

@tool("parcel.create", {"required": ["points"], "properties": {
    "points": {"type": "array", "minItems": 3,
               "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
               "description": "Closed parcel outline [x, y, z] in metres."},
    "name": {"type": "string"}}}, writes=True)
def parcel_create(session, points, name="Parcel"):
    """A closed property line on the site. One undo step."""
    return bridge(parcels.create_parcel, json.dumps(points), name)


@tool("parcel.list", {})
def parcel_list(session):
    """Every parcel with its area, perimeter and segment bearings."""
    return bridge(parcels.parcels)


@tool("parcel.delete", {"required": ["parcel"], "properties": {
    "parcel": {"type": "string", "description": "Parcel GlobalId."}}}, writes=True)
def parcel_delete(session, parcel):
    """Remove a parcel. One undo step."""
    return bridge(parcels.delete_parcel, parcel)


@tool("parcel.set_site_boundary", {"required": ["parcel"], "properties": {
    "parcel": {"type": "string", "description": "Parcel GlobalId."}}}, writes=True)
def parcel_set_site_boundary(session, parcel):
    """Use a parcel's outline as the IfcSite footprint boundary. One undo step."""
    return bridge(parcels.set_site_boundary, parcel)


@tool("parcel.site_boundary", {})
def parcel_site_boundary(session):
    """The IfcSite footprint boundary with points, area and perimeter."""
    return bridge(parcels.site_boundary)


@tool("parcel.clear_site_boundary", {}, writes=True)
def parcel_clear_site_boundary(session):
    """Remove the IfcSite footprint boundary. One undo step."""
    return bridge(parcels.clear_site_boundary)


@tool("parcel.tag", {"required": ["parcel", "at"], "properties": {
    "parcel": {"type": "string", "description": "Parcel GlobalId."},
    "at": _POINT}}, writes=True)
def parcel_tag(session, parcel, at):
    """Tag a parcel with its name and area. One undo step."""
    x, y = point(session, at, "at")
    return bridge(parcels.create_parcel_tag, parcel, x, y)
