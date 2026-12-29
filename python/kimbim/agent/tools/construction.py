# SPDX-License-Identifier: GPL-3.0-or-later
"""Construction tools (D102): roofs, stairs, ramps, railings, grids, slab openings and wall heights.
They call the modelling engines; each write is one undo step and lengths go through units.parse_length."""
from __future__ import annotations

import json
import math

from ... import authoring as A
from ... import foundations as F
from ... import precast as P
from ... import rebar as RB
from ... import roofs as R
from ... import stairs as ST
from ... import steel as STL
from ... import trusses as T
from ... import voids as V
from ..catalogue import SELECTOR, AgentError, bridge, tool
from .common import lengths, level_guid, point
from .create import _level_height, _level_info

_LENGTH = {"type": ["number", "string"], "description": "Project units or a string with units (\"50cm\")."}
_POINT = {"type": "array", "items": _LENGTH, "description": "[x, y] in project units or strings with units."}
_LEVEL = {"type": "string", "description": "Level name or GlobalId."}
_ANGLE = {"type": ["number", "string"], "description": "Degrees or a string with a unit (\"90deg\", \"1.57rad\")."}


def _angle(session, value) -> float:
    from .. import units

    try:
        return units.parse_angle(value)
    except ValueError:
        raise AgentError("bad_input", hint=f"bad angle: {value}") from None


def _direction(start, end) -> float:
    return math.atan2(end[1] - start[1], end[0] - start[0])


@tool("create.ceiling", {"required": ["level", "points"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "items": _POINT,
                                 "description": "The ceiling outline, at least three points."},
    "thickness": {**_LENGTH, "description": "Ceiling thickness (default 20 cm)."},
    "offset": {**_LENGTH, "description": "Underside above the level (default 2.7 m)."},
    "name": {"type": "string"}}}, writes=True)
def ceiling(session, level, points, thickness="20cm", offset="2.7m", name="Ceiling"):
    """Create an IfcCovering CEILING over an outline at a height above a level."""
    outline = [list(point(session, p, "points")) for p in points]
    if len(outline) < 3:
        raise AgentError("bad_input", hint="a ceiling needs at least three points")
    r = bridge(A.create_ceiling, level_guid(level), json.dumps(outline),
               lengths(session, thickness)[0], lengths(session, offset)[0], name or "Ceiling")
    return {"guids": [r["guid"]], "points_m": outline}


@tool("create.ceiling_from_selection", {"required": ["elements"], "properties": {
    "elements": SELECTOR,
    "thickness": {**_LENGTH, "description": "Ceiling thickness (default 20 cm)."},
    "offset": {**_LENGTH, "description": "Underside above the level (default 2.7 m)."}}}, writes=True)
def ceiling_from_selection(session, elements, thickness="20cm", offset="2.7m"):
    """Create a ceiling over a selected slab's outline or a closed loop of selected walls."""
    guids = session.resolve(elements)
    r = bridge(A.ceiling_from_selection, json.dumps(guids), lengths(session, thickness)[0],
               lengths(session, offset)[0])
    return {"guids": [r["guid"]]}


@tool("create.roof", {"required": ["level", "points"], "properties": {
    "level": _LEVEL,
    "points": {"type": "array", "items": _POINT, "description": "The eaves outline, at least three points."},
    "kind": {"type": "string", "enum": ["flat", "shed", "gable", "hip"], "description": "Roof shape (default flat)."},
    "pitch": {"type": ["number", "string"], "description": "Slope in degrees (default 30)."},
    "thickness": {**_LENGTH, "description": "Roof build-up (default 20cm)."},
    "offset": {**_LENGTH, "description": "Underside at the eaves above the level (default 0)."},
    "slopes": {"type": "array", "items": {"type": ["number", "null"]},
               "description": "Per-edge slopes in degrees for a custom roof (optional)."}}},
    writes=True)
def roof(session, level, points, kind="flat", pitch=30, thickness="20cm", offset=0, slopes=None):
    """Create a roof from an eaves outline: flat, shed, gable or hip, with its pitch and thickness."""
    outline = [list(point(session, p, "points")) for p in points]
    if len(outline) < 3:
        raise AgentError("bad_input", hint="a roof needs at least three points")
    r = bridge(R.create_roof, level_guid(level), json.dumps(outline), kind,
               _angle(session, pitch), lengths(session, thickness)[0], lengths(session, offset)[0],
               json.dumps(slopes) if slopes is not None else "")
    return {"guids": [r["guid"]], "kind": kind, "points_m": outline}


_POINT3 = {"type": "array", "items": _LENGTH, "minItems": 3, "maxItems": 3,
           "description": "[x, y, z] in project units or strings with units."}


def _point3(session, p, name):
    if not isinstance(p, (list, tuple)) or len(p) != 3:
        raise AgentError("bad_input", hint=f"{name} must be [x, y, z]")
    return lengths(session, *p)


@tool("precast.mark", {"required": ["elements"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}, "description": "Element GlobalIds."},
    "prefix": {"type": "string", "description": "Mark prefix (default PC)."}}}, writes=True)
def precast_mark(session, elements, prefix="PC"):
    """Give elements sequential erection marks. One undo step."""
    return bridge(P.set_erection_mark, json.dumps(elements), prefix)


@tool("precast.schedule", {"properties": {"level": _LEVEL}})
def precast_schedule(session, level=""):
    """Marked precast elements with mark, type, class and level."""
    return bridge(P.precast_schedule, level_guid(level) if level else "")


@tool("precast.column", {"required": ["level", "type", "at", "height"], "properties": {
    "level": _LEVEL, "type": {"type": "string", "description": "Column type name or GlobalId."},
    "at": _POINT, "height": _LENGTH,
    "segments": {"type": "integer", "minimum": 1, "maximum": 20, "description": "Precast segments."},
    "prefix": {"type": "string", "description": "Mark prefix (default PC)."}}}, writes=True)
def precast_column(session, level, type, at, height, segments=2, prefix="PC"):
    """A column built as stacked precast segments with marks. One undo step."""
    x, y = point(session, at, "at")
    from .create import pick_type
    type_guid = pick_type(bridge(A.column_types)["types"], type)
    r = bridge(P.create_precast_column, level_guid(level), type_guid, x, y,
               lengths(session, height)[0], segments, prefix)
    return {"guids": r["guids"], "marks": r["marks"], "segments": r["segments"]}


@tool("precast.joint", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT3,
    "width": {**_LENGTH, "description": "Joint width (default 30 cm)."},
    "depth": {**_LENGTH, "description": "Joint depth (default 30 cm)."},
    "thickness": {**_LENGTH, "description": "Joint thickness (default 2 cm)."},
    "material": {"type": "string", "description": "Joint material (default Grout)."}}}, writes=True)
def precast_joint(session, level, at, width="30cm", depth="30cm", thickness="2cm", material="Grout"):
    """A thin precast joint plate. One undo step."""
    x, y, z = _point3(session, at, "at")
    r = bridge(P.create_precast_joint, level_guid(level), x, y, z,
               lengths(session, width)[0], lengths(session, depth)[0],
               lengths(session, thickness)[0], material)
    return {"guids": [r["guid"]]}


@tool("precast.delete_joint", {"required": ["joint"], "properties": {
    "joint": {"type": "string", "description": "Joint GlobalId."}}}, writes=True)
def precast_delete_joint(session, joint):
    """Remove a precast joint. One undo step."""
    return bridge(P.delete_precast_joint, joint)


@tool("precast.lift", {"required": ["element", "at"], "properties": {
    "element": {"type": "string", "description": "Precast element GlobalId."},
    "at": _POINT3,
    "capacity": {"type": "number", "description": "Lift capacity in kN."}}}, writes=True)
def precast_lift(session, element, at, capacity=0.0):
    """A lifting point on a precast element. One undo step."""
    x, y, z = _point3(session, at, "at")
    return bridge(P.add_lift, element, x, y, z, float(capacity or 0.0))


@tool("precast.lifts", {"required": ["element"], "properties": {
    "element": {"type": "string", "description": "Precast element GlobalId."}}})
def precast_lifts(session, element):
    """The lifting points on a precast element."""
    return bridge(P.lifts, element)


@tool("precast.delete_lift", {"required": ["element", "index"], "properties": {
    "element": {"type": "string", "description": "Precast element GlobalId."},
    "index": {"type": "integer", "minimum": 0}}}, writes=True)
def precast_delete_lift(session, element, index):
    """Remove a lifting point. One undo step."""
    return bridge(P.delete_lift, element, int(index))


@tool("precast.split", {"required": ["element", "at"], "properties": {
    "element": {"type": "string", "description": "Precast element GlobalId."},
    "at": {**_POINT3, "description": "A column splits at the z height; a wall or beam at (x, y)."}}},
      writes=True)
def precast_split(session, element, at):
    """Split a placed precast element and mark both pieces. One undo step."""
    x, y, z = _point3(session, at, "at")
    return bridge(P.split_precast, element, x, y, z)


@tool("precast.sheet", {"required": ["element"], "properties": {
    "element": {"type": "string", "description": "Precast element GlobalId."},
    "paper": {"type": "string", "description": "Paper size (default A3)."}}}, writes=True)
def precast_sheet(session, element, paper="A3"):
    """A shop-drawing sheet with plan, section, elevation and the precast schedule. One undo step."""
    return bridge(P.create_precast_sheet, element, paper)


@tool("void.create", {"required": ["host", "at"], "properties": {
    "host": {"type": "string", "description": "Wall GlobalId."},
    "at": _POINT3, "width": {**_LENGTH, "description": "Void width (default 1 m)."},
    "height": {**_LENGTH, "description": "Void height (default 2 m)."},
    "name": {"type": "string"}}}, writes=True)
def void_create(session, host, at, width="1m", height="2m", name="Void"):
    """A rectangular void through a wall at a plan point. One undo step."""
    x, y, z = _point3(session, at, "at")
    r = bridge(V.create_void, host, x, y, z, lengths(session, width)[0],
               lengths(session, height)[0], name)
    return {"guids": [r["guid"]], "host": r["host"], "width_m": r["width"], "height_m": r["height"]}


@tool("void.list", {"properties": {"host": {"type": "string", "description": "Only this wall."}}})
def void_list(session, host=""):
    """Every void, or the voids of one wall."""
    return bridge(V.voids, host)


@tool("void.delete", {"required": ["void"], "properties": {
    "void": {"type": "string", "description": "Opening GlobalId."}}}, writes=True)
def void_delete(session, void):
    """Remove a void and restore the wall. One undo step."""
    return bridge(V.delete_void, void)


@tool("steel.connection", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT3,
    "kind": {"type": "string", "enum": ["bolted", "welded"], "description": "Default bolted."},
    "plate_width": {**_LENGTH, "description": "Plate width (default 20 cm)."},
    "plate_height": {**_LENGTH, "description": "Plate height (default 20 cm)."},
    "plate_thickness": {**_LENGTH, "description": "Plate thickness (default 1 cm)."},
    "bolts": {"type": "integer", "minimum": 0, "maximum": 12, "description": "Bolt count (default 4)."},
    "material": {"type": "string", "description": "Plate and bolt material (default Steel)."}}}, writes=True)
def steel_connection(session, level, at, kind="bolted", plate_width="20cm", plate_height="20cm",
                     plate_thickness="1cm", bolts=4, material="Steel"):
    """A bolted or welded plate connection at a point. One undo step."""
    x, y, z = _point3(session, at, "at")
    r = bridge(STL.create_connection, level_guid(level), x, y, z, kind,
               lengths(session, plate_width)[0], lengths(session, plate_height)[0],
               lengths(session, plate_thickness)[0], bolts, material)
    return {"guids": [r["guid"]], "kind": r["kind"], "parts": r["parts"], "bolts": r["bolts"]}


@tool("steel.connections", {"properties": {"level": _LEVEL}})
def steel_connections(session, level=""):
    """Every steel connection, or the connections on one level."""
    return bridge(STL.connections, level_guid(level) if level else "")


@tool("steel.check", {"required": ["connection"], "properties": {
    "connection": {"type": "string", "description": "Connection assembly GlobalId."},
    "fx": {"type": "number", "description": "Force x in kN."},
    "fy": {"type": "number", "description": "Force y in kN."},
    "fz": {"type": "number", "description": "Force z in kN."}}}, writes=True)
def steel_check(session, connection, fx=0.0, fy=0.0, fz=0.0):
    """Check bolt shear and plate bearing, or the weld, against a force. One undo step."""
    return bridge(STL.check_connection, connection, float(fx), float(fy), float(fz))


@tool("steel.delete_connection", {"required": ["connection"], "properties": {
    "connection": {"type": "string", "description": "Connection assembly GlobalId."}}}, writes=True)
def steel_delete_connection(session, connection):
    """Remove a steel connection and its parts. One undo step."""
    return bridge(STL.delete_connection, connection)


@tool("rebar.create", {"required": ["host", "start", "end"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "start": _POINT3, "end": _POINT3,
    "diameter": {**_LENGTH, "description": "Bar diameter (default 16 mm)."},
    "cover": {**_LENGTH, "description": "Cover (default 30 mm)."},
    "mark": {"type": "string", "description": "Bar mark, e.g. B1."},
    "material": {"type": "string", "description": "Bar material (default Steel)."},
    "shape": {"type": "string", "enum": ["straight", "L", "U"],
              "description": "straight, one end hook (L) or both end hooks (U)."},
    "bend": {**_POINT3, "description": "Hook direction; default up."}}}, writes=True)
def rebar_create(session, host, start, end, diameter="16mm", cover="30mm", mark="",
                 material="Steel", shape="straight", bend=None):
    """A reinforcing bar inside a host, straight or with end hooks. One undo step."""
    x1, y1, z1 = _point3(session, start, "start")
    x2, y2, z2 = _point3(session, end, "end")
    direction = _point3(session, bend, "bend") if bend else (0.0, 0.0, 1.0)
    r = bridge(RB.create_rebar, host, x1, y1, z1, x2, y2, z2,
               lengths(session, diameter)[0], lengths(session, cover)[0], shape, mark, material,
               direction)
    return {"guids": [r["guid"]], "length_m": r["length"], "mark": mark, "bends": r["bends"]}


@tool("rebar.stirrup", {"required": ["host", "at", "width", "height"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "at": _POINT3,
    "width": _LENGTH, "height": _LENGTH,
    "diameter": {**_LENGTH, "description": "Bar diameter (default 12 mm)."},
    "cover": {**_LENGTH, "description": "Cover (default 30 mm)."},
    "mark": {"type": "string"}, "material": {"type": "string"},
    "plane": {"type": "string", "enum": ["xy", "xz", "yz"]}}}, writes=True)
def rebar_stirrup(session, host, at, width, height, diameter="12mm", cover="30mm",
                  mark="", material="Steel", plane="xy"):
    """A closed rectangular stirrup. One undo step."""
    x, y, z = _point3(session, at, "at")
    return bridge(RB.create_stirrup, host, x, y, z, lengths(session, width)[0],
                  lengths(session, height)[0], lengths(session, diameter)[0],
                  lengths(session, cover)[0], mark, material, plane)


@tool("rebar.set", {"required": ["host", "start", "end", "offset"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "start": _POINT3, "end": _POINT3,
    "offset": {**_POINT3, "description": "Offset from one bar to the next."},
    "count": {"type": "integer", "minimum": 0, "maximum": 200,
              "description": "Bar count; 0 uses the spacing."},
    "spacing": {**_LENGTH, "description": "Bar spacing when count is 0 (default 200 mm)."},
    "diameter": {**_LENGTH, "description": "Bar diameter (default 16 mm)."},
    "cover": {**_LENGTH, "description": "Cover (default 30 mm)."},
    "mark": {"type": "string", "description": "Bar mark, e.g. S1."},
    "material": {"type": "string", "description": "Bar material (default Steel)."}}}, writes=True)
def rebar_set(session, host, start, end, offset, count=0, spacing="200mm", diameter="16mm",
              cover="30mm", mark="", material="Steel"):
    """A set of parallel bars offset from one another. One undo step."""
    x1, y1, z1 = _point3(session, start, "start")
    x2, y2, z2 = _point3(session, end, "end")
    dx, dy, dz = _point3(session, offset, "offset")
    return bridge(RB.create_rebar_set, host, x1, y1, z1, x2, y2, z2, dx, dy, dz,
                  int(count), lengths(session, spacing)[0], lengths(session, diameter)[0],
                  lengths(session, cover)[0], "straight", mark, material)


@tool("rebar.area", {"required": ["host", "at", "width", "depth"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "at": _POINT3,
    "width": _LENGTH, "depth": _LENGTH,
    "spacing_x": {**_LENGTH, "description": "Spacing across the width (default 200 mm)."},
    "spacing_y": {**_LENGTH, "description": "Spacing across the depth (default 200 mm)."},
    "diameter": {**_LENGTH, "description": "Bar diameter (default 12 mm)."},
    "cover": {**_LENGTH, "description": "Cover (default 30 mm)."},
    "angle": {"type": "number", "description": "Rotation of the grid, in radians."},
    "mark": {"type": "string"}, "material": {"type": "string"}}}, writes=True)
def rebar_area(session, host, at, width, depth, spacing_x="200mm", spacing_y="200mm",
               diameter="12mm", cover="30mm", angle=0.0, mark="", material="Steel"):
    """Two orthogonal sets of bars over a rectangular area. One undo step."""
    x, y, z = _point3(session, at, "at")
    return bridge(RB.create_area_reinforcement, host, x, y, z,
                  lengths(session, width)[0], lengths(session, depth)[0],
                  lengths(session, spacing_x)[0], lengths(session, spacing_y)[0],
                  lengths(session, diameter)[0], lengths(session, cover)[0],
                  float(angle), mark, material)


@tool("rebar.path", {"required": ["host", "points"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "points": {"type": "array", "items": _POINT3, "minItems": 2,
               "description": "A 3D path of at least two points."},
    "diameter": {**_LENGTH, "description": "Bar diameter (default 16 mm)."},
    "cover": {**_LENGTH, "description": "Cover (default 30 mm)."},
    "mark": {"type": "string"}, "material": {"type": "string"}}}, writes=True)
def rebar_path(session, host, points, diameter="16mm", cover="30mm", mark="", material="Steel"):
    """Straight bars along each segment of a 3D path. One undo step."""
    parsed = [_point3(session, point, "points") for point in points]
    return bridge(RB.create_path_reinforcement, host, json.dumps(parsed),
                  lengths(session, diameter)[0], lengths(session, cover)[0], mark, material)


@tool("rebar.list", {"properties": {"host": {"type": "string", "description": "Only this host."}}})
def rebar_list(session, host=""):
    """Every bar, or the bars of one host."""
    return bridge(RB.rebar, host)


@tool("rebar.schedule", {"properties": {"host": {"type": "string", "description": "Only this host."}}})
def rebar_schedule(session, host=""):
    """Bars grouped by mark, diameter and shape with count, length and weight."""
    return bridge(RB.rebar_schedule, host)


@tool("rebar.delete", {"required": ["bar"], "properties": {
    "bar": {"type": "string", "description": "Bar GlobalId."}}}, writes=True)
def rebar_delete(session, bar):
    """Remove a reinforcing bar. One undo step."""
    return bridge(RB.delete_rebar, bar)


@tool("truss.create", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT,
    "height": {**_LENGTH, "description": "Truss depth (default 2 m)."},
    "panels": {"type": "integer", "minimum": 2, "maximum": 40, "description": "Panel count (default 6)."},
    "width": {**_LENGTH, "description": "Member width (default 12 cm)."},
    "material": {"type": "string", "description": "Member material (default Steel)."}}}, writes=True)
def truss_create(session, level, start, end, height="2m", panels=6, width="12cm", material="Steel"):
    """A parallel-chord truss from start to end. One undo step."""
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    r = bridge(T.create_truss, level_guid(level), x1, y1, x2, y2,
               lengths(session, height)[0], panels, lengths(session, width)[0], material)
    return {"guids": [r["guid"]], "span_m": r["span"], "members": r["members"]}


@tool("truss.list", {"properties": {"level": _LEVEL}})
def truss_list(session, level=""):
    """Every truss, or the trusses on one level."""
    return bridge(T.trusses, level_guid(level) if level else "")


@tool("truss.delete", {"required": ["truss"], "properties": {
    "truss": {"type": "string", "description": "Truss assembly GlobalId."}}}, writes=True)
def truss_delete(session, truss):
    """Remove a truss and its members. One undo step."""
    return bridge(T.delete_truss, truss)


@tool("truss.joints", {"required": ["truss"], "properties": {
    "truss": {"type": "string", "description": "Truss assembly GlobalId."}}})
def truss_joints(session, truss):
    """The truss joints with world coordinates, bottom and top at each panel point."""
    return bridge(T.truss_joints, truss)


@tool("truss.load", {"required": ["truss", "joint"], "properties": {
    "truss": {"type": "string", "description": "Truss assembly GlobalId."},
    "joint": {"type": "integer", "minimum": 0, "description": "Joint index from truss.joints."},
    "fx": {"type": "number", "description": "Force x in kN."},
    "fy": {"type": "number", "description": "Force y in kN."},
    "fz": {"type": "number", "description": "Force z in kN."},
    "case": {"type": "string", "description": "Load case, e.g. Dead."}}}, writes=True)
def truss_load(session, truss, joint, fx=0.0, fy=0.0, fz=0.0, case=""):
    """A point load at a truss joint. One undo step."""
    return bridge(T.add_truss_load, truss, int(joint), float(fx), float(fy), float(fz), case)


@tool("truss.loads", {"required": ["truss"], "properties": {
    "truss": {"type": "string", "description": "Truss assembly GlobalId."}}})
def truss_loads(session, truss):
    """The point loads on a truss with the joint position."""
    return bridge(T.truss_loads, truss)


@tool("truss.delete_load", {"required": ["truss", "index"], "properties": {
    "truss": {"type": "string", "description": "Truss assembly GlobalId."},
    "index": {"type": "integer", "minimum": 0, "description": "Load index from truss.loads."}}},
      writes=True)
def truss_delete_load(session, truss, index):
    """Remove a truss point load. One undo step."""
    return bridge(T.delete_truss_load, truss, int(index))


@tool("foundation.pad", {"required": ["level", "at"], "properties": {
    "level": _LEVEL, "at": _POINT,
    "width": {**_LENGTH, "description": "Pad width (default 1.5 m)."},
    "depth": {**_LENGTH, "description": "Pad depth (default 1.5 m)."},
    "thickness": {**_LENGTH, "description": "Footing thickness (default 40 cm)."},
    "material": {"type": "string", "description": "Optional building material."}}}, writes=True)
def foundation_pad(session, level, at, width="1.5m", depth="1.5m", thickness="40cm", material=""):
    """A rectangular pad footing centred on a point. One undo step."""
    x, y = point(session, at, "at")
    r = bridge(F.create_pad_foundation, level_guid(level), x, y, lengths(session, width)[0],
               lengths(session, depth)[0], lengths(session, thickness)[0], material)
    return {"guids": [r["guid"]], "area_m2": r["area"]}


@tool("foundation.strip", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT,
    "width": {**_LENGTH, "description": "Strip width (default 60 cm)."},
    "thickness": {**_LENGTH, "description": "Footing thickness (default 40 cm)."},
    "material": {"type": "string", "description": "Optional building material."}}}, writes=True)
def foundation_strip(session, level, start, end, width="60cm", thickness="40cm", material=""):
    """A strip footing along a line. One undo step."""
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    r = bridge(F.create_strip_foundation, level_guid(level), x1, y1, x2, y2,
               lengths(session, width)[0], lengths(session, thickness)[0], material)
    return {"guids": [r["guid"]], "area_m2": r["area"]}


@tool("foundation.raft", {"required": ["level", "points"], "properties": {
    "level": _LEVEL,
    "points": {"type": "array", "minItems": 3, "items": _POINT,
               "description": "Closed raft outline [x, y] in project units."},
    "thickness": {**_LENGTH, "description": "Footing thickness (default 40 cm)."},
    "material": {"type": "string", "description": "Optional building material."}}}, writes=True)
def foundation_raft(session, level, points, thickness="40cm", material=""):
    """A raft footing from a closed polygon. One undo step."""
    outline = [list(point(session, p, "points")) for p in points]
    r = bridge(F.create_raft_foundation, level_guid(level), json.dumps(outline),
               lengths(session, thickness)[0], material)
    return {"guids": [r["guid"]], "area_m2": r["area"]}


@tool("foundation.list", {"properties": {"level": _LEVEL}})
def foundation_list(session, level=""):
    """Every footing, or the footings on one level."""
    return bridge(F.foundations, level_guid(level) if level else "")


@tool("foundation.reinforce", {"required": ["foundation"], "properties": {
    "foundation": {"type": "string", "description": "Footing GlobalId."},
    "cover": {**_LENGTH, "description": "Cover (default 50 mm)."},
    "diameter": {**_LENGTH, "description": "Bar diameter (default 16 mm)."},
    "spacing": {**_LENGTH, "description": "Bar spacing (default 200 mm)."},
    "mark": {"type": "string"}, "material": {"type": "string"},
    "direction": {"type": "string", "enum": ["bottom", "top", "both"]}}}, writes=True)
def foundation_reinforce(session, foundation, cover="50mm", diameter="16mm", spacing="200mm",
                         mark="", material="Steel", direction="bottom"):
    """A bottom, top or both-face bar mesh over a footing. One undo step."""
    return bridge(F.reinforce_foundation, foundation, lengths(session, cover)[0],
                  lengths(session, diameter)[0], lengths(session, spacing)[0], mark, material,
                  direction)


@tool("foundation.schedule", {"properties": {"level": _LEVEL}})
def foundation_schedule(session, level=""):
    """Footings grouped by kind, size and material with count, area and volume."""
    return bridge(F.foundation_schedule, level_guid(level) if level else "")


@tool("foundation.delete", {"required": ["foundation"], "properties": {
    "foundation": {"type": "string", "description": "Footing GlobalId."}}}, writes=True)
def foundation_delete(session, foundation):
    """Remove a footing. One undo step."""
    return bridge(F.delete_foundation, foundation)


@tool("roof.edge", {"required": ["roof"], "properties": {
    "roof": {"type": "string", "description": "Roof GlobalId."},
    "kind": {"type": "string", "enum": ["fascia", "soffit", "gutter"],
             "description": "Trim type (default fascia)."},
    "width": {**_LENGTH, "description": "Projection or thickness (default 20cm)."},
    "height": {**_LENGTH, "description": "Vertical size (default 20cm)."},
    "material": {"type": "string", "description": "Optional building material."}}}, writes=True)
def roof_edge(session, roof, kind="fascia", width="20cm", height="20cm", material=""):
    """A fascia, soffit or gutter along every eave of a roof. One undo step."""
    r = bridge(R.add_roof_edge, roof, kind, lengths(session, width)[0],
               lengths(session, height)[0], material)
    return {"guids": r["guids"], "count": r["count"], "kind": r["kind"]}


@tool("roof.edges", {"required": ["roof"], "properties": {
    "roof": {"type": "string", "description": "Roof GlobalId."}}})
def roof_edges(session, roof):
    """The fascia, soffit and gutter elements of a roof."""
    return bridge(R.roof_edges, roof)


@tool("roof.delete_edge", {"required": ["edge"], "properties": {
    "edge": {"type": "string", "description": "Roof edge GlobalId."}}}, writes=True)
def roof_edge_delete(session, edge):
    """Remove one roof edge element. One undo step."""
    return bridge(R.delete_roof_edge, edge)


@tool("create.stair", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT,
    "width": {**_LENGTH, "description": "Flight width (default 1 m)."},
    "height": {**_LENGTH, "description": "Level-to-level height (default the level's height)."},
    "shape": {"type": "string", "enum": ["straight", "L", "U", "sketch"], "description": "Default straight."},
    "turn": {"type": "string", "enum": ["left", "right"]},
    "riser": {**_LENGTH, "description": "Target riser height (default the project setting, 17.5cm)."},
    "tread": {**_LENGTH, "description": "Tread (default the project setting or from 2R+G)."},
    "landing": {**_LENGTH, "description": "Landing depth (0 = the width)."},
    "cut_slab": {"type": "boolean", "description": "Cut an opening in the slab above (default true)."},
    "supports": {"type": "boolean", "description": "Add stringer supports under each flight."},
    "storeys": {"type": "integer", "minimum": 1, "maximum": 20,
                "description": "Build one stair on each of N levels above."},
    "walking_line": {"type": "array", "items": _POINT,
                     "description": "For shape sketch: the walking line points."}}},
    writes=True)
def stair(session, level, start, end, width="1m", height=None, shape="straight", turn="left",
          riser=None, tread=None, landing=None, cut_slab=True, walking_line=None, supports=False,
          storeys=1):
    """Create a stair climbing from start towards end, with landings for L/U or along a walking line."""
    storey = level_guid(level)
    x, y = point(session, start, "start")
    ex, ey = point(session, end, "end")
    h = lengths(session, height)[0] if height is not None else _level_height(_level_info(level))
    options = {"shape": shape, "turn": turn, "cut_slab": bool(cut_slab),
               "supports": bool(supports), "storeys": int(storeys)}
    if riser is not None:
        options["riser"] = lengths(session, riser)[0]
    if tread is not None:
        options["tread"] = lengths(session, tread)[0]
    if landing is not None:
        options["landing"] = lengths(session, landing)[0]
    if walking_line is not None:
        options["points"] = [list(point(session, p, "walking_line")) for p in walking_line]
    r = bridge(ST.create_stair, storey, x, y, _direction((x, y), (ex, ey)),
               lengths(session, width)[0], h, json.dumps(options))
    guids = r["guids"] if "guids" in r else [r["guid"]]  # D339: storeys > 1 makes one stair per level
    return {"guids": guids, "height_m": round(h, 6), "risers": r.get("risers"),
            "riser_m": r.get("riser"), "warnings": r.get("warnings", [])}


@tool("create.ramp", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT,
    "width": {**_LENGTH, "description": "Ramp width (default 1 m)."},
    "height": {**_LENGTH, "description": "Rise (default the level's height)."},
    "slope": {"type": ["number", "string"], "description": "Slope in percent (default 8)."},
    "shape": {"type": "string", "enum": ["straight", "L"]},
    "turn": {"type": "string", "enum": ["left", "right"]},
    "landing": {**_LENGTH, "description": "Landing depth (0 = the width)."}}},
    writes=True)
def ramp(session, level, start, end, width="1m", height=None, slope=8, shape="straight",
         turn="left", landing=None):
    """Create a ramp rising from start towards end, straight or L, at a slope in percent."""
    storey = level_guid(level)
    x, y = point(session, start, "start")
    ex, ey = point(session, end, "end")
    h = lengths(session, height)[0] if height is not None else _level_height(_level_info(level))
    options = {"shape": shape, "turn": turn, "slope": float(slope)}
    if landing is not None:
        options["landing"] = lengths(session, landing)[0]
    r = bridge(ST.create_ramp, storey, x, y, _direction((x, y), (ex, ey)),
               lengths(session, width)[0], h, json.dumps(options))
    return {"guids": [r["guid"]], "height_m": round(h, 6), "warnings": r.get("warnings", [])}


@tool("create.railing", {"required": ["level", "points"], "properties": {
    "level": _LEVEL, "points": {"type": "array", "items": _POINT, "description": "The path, at least two points."},
    "height": {**_LENGTH, "description": "Railing height (default 1.1 m)."},
    "profile": {"type": "string", "enum": ["rectangle", "circle"],
                "description": "Rail section (default rectangle)."},
    "guardrail": {"type": "boolean", "description": "Add a mid guardrail."},
    "terminator": {"type": "boolean", "description": "Add larger end posts."}}}, writes=True)
def railing(session, level, points, height="1.1m", profile="rectangle", guardrail=False,
            terminator=False):
    """Create a railing along a path on a level."""
    path = [list(point(session, p, "points")) for p in points]
    if len(path) < 2:
        raise AgentError("bad_input", hint="a railing needs at least two points")
    options = json.dumps({"profile": profile, "guardrail": guardrail, "terminator": terminator})
    r = bridge(ST.create_railing, level_guid(level), json.dumps(path), lengths(session, height)[0],
               options)
    return {"guids": [r["guid"]], "points_m": path, "profile": r.get("profile"),
            "guardrail": r.get("guardrail"), "terminator": r.get("terminator")}


@tool("create.grid", {"required": ["level", "origin"], "properties": {
    "level": _LEVEL, "origin": _POINT, "angle": _ANGLE,
    "across": {"type": "array", "items": _LENGTH, "description": "Distances between the 1, 2, 3... axes."},
    "along": {"type": "array", "items": _LENGTH, "description": "Distances between the A, B, C... axes."},
    "extension": {**_LENGTH, "description": "How far the axes reach past the outermost lines (default 1.5 m)."},
    "across_labels": {"type": "string", "enum": ["numbers", "letters"]},
    "along_labels": {"type": "string", "enum": ["numbers", "letters"]}}}, writes=True)
def grid(session, level, origin, across=None, along=None, angle=0, extension="1.5m",
         across_labels="numbers", along_labels="letters"):
    """Create a rectangular grid system from a corner, with both directions' spacings and labels."""
    x, y = point(session, origin, "origin")
    across = [lengths(session, v)[0] for v in (across or [])]
    along = [lengths(session, v)[0] for v in (along or [])]
    r = bridge(A.add_grid_system, level_guid(level), x, y, _angle(session, angle),
               json.dumps(across), json.dumps(along), lengths(session, extension)[0],
               across_labels, along_labels)
    return {"guid": r.get("guid", ""), "tags": r.get("tags", [])}


@tool("create.grid_axis", {"required": ["level", "start", "end"], "properties": {
    "level": _LEVEL, "start": _POINT, "end": _POINT, "tag": {"type": "string"}}}, writes=True)
def grid_axis(session, level, start, end, tag=""):
    """Add one grid line to a level's grid (letters for the near-vertical, numbers for the others)."""
    x1, y1 = point(session, start, "start")
    x2, y2 = point(session, end, "end")
    r = bridge(A.add_grid_axis, level_guid(level), x1, y1, x2, y2, str(tag or ""))
    return {"guids": [r["guid"]] if r.get("guid") else []}


@tool("create.slab_opening", {"required": ["slab", "points"], "properties": {
    "slab": {"type": "string", "description": "GlobalId of the slab."},
    "points": {"type": "array", "items": _POINT, "description": "The hole's outline."}}}, writes=True)
def slab_opening(session, slab, points):
    """Cut a hole through a slab with the given outline."""
    outline = [list(point(session, p, "points")) for p in points]
    if len(outline) < 3:
        raise AgentError("bad_input", hint="a slab opening needs at least three points")
    return bridge(A.add_slab_opening, slab, json.dumps(outline))


@tool("create.wall_opening", {"required": ["wall", "along", "width", "height"], "properties": {
    "wall": {"type": "string", "description": "GlobalId of the host wall."},
    "along": {**_LENGTH, "description": "Centre along the wall from its axis start."},
    "width": _LENGTH, "height": _LENGTH,
    "sill": {**_LENGTH, "description": "Bottom above the wall base (default 0)."},
    "name": {"type": "string"}}}, writes=True)
def wall_opening(session, wall, along, width, height, sill="0", name="Wall opening"):
    """Cut a rectangular hole through a wall without a door or window filling it."""
    return bridge(A.create_wall_opening, wall, lengths(session, along)[0], lengths(session, width)[0],
                  lengths(session, height)[0], lengths(session, sill)[0], name or "Wall opening")


@tool("elements.set_wall_height", {"required": ["walls", "height"], "properties": {
    "walls": {"type": "array", "items": {"type": "string"}, "description": "GlobalIds of walls."},
    "height": _LENGTH}}, writes=True)
def set_wall_height(session, walls, height):
    """Set the height of one or more walls (one undo step)."""
    return bridge(A.set_wall_height, json.dumps(list(walls)), lengths(session, height)[0])
