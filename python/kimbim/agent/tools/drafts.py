# SPDX-License-Identifier: GPL-3.0-or-later
"""Drafting and annotation tools (D102): lines, polylines, arcs, circles, rectangles, fills, text,
dimensions, marks, leaders, tags and the symbol pack. Each write is one undo step."""
from __future__ import annotations

import json

from ... import annotations as N
from ... import drafting as D
from ... import sketch as SK
from ... import symbols as S
from ... import tags as T
from ... import viewdraft as V
from ..catalogue import SELECTOR, AgentError, bridge, tool
from .common import lengths, level_guid, point
from .outputs import _drawing_guid

_POINT = {"type": "array", "items": {"type": ["number", "string"]},
          "description": "[x, y] in project units or strings with units."}
_POINTS = {"type": "array", "items": _POINT, "description": "World points in project units or strings with units."}
_LEVEL = {"type": "string", "description": "Level name or GlobalId."}
_PEN = {"type": "integer", "description": "Pen number (default the current pen)."}
_LINE_TYPE = {"type": "string", "description": "Line type name (default Solid)."}
_PATTERN = {"type": "string", "description": "Fill pattern name (default Solid)."}


@tool("draft.add", {"required": ["level", "kind", "points"], "properties": {
    "level": _LEVEL,
    "kind": {"type": "string", "enum": ["line", "polyline", "arc", "circle", "rectangle", "fill", "spline"],
             "description": "spline: a smooth curve through the points."},
    "points": _POINTS,
    "closed": {"type": "boolean", "description": "Polyline or spline: close it (default false)."},
    "pen": _PEN, "line_type": _LINE_TYPE,
    "pattern": {**_PATTERN, "description": "Fill: pattern name (default Solid)."},
    "background_pen": {"type": "integer", "description": "Fill: background pen, 0 for none."},
    "show_area": {"type": "boolean", "description": "Fill: show the area as text."}}}, writes=True)
def add(session, level, kind, points, closed=False, pen=None, line_type="", pattern="",
        background_pen=None, show_area=False):
    """Draw a line, polyline, arc, circle, rectangle, fill or spline on a level."""
    path = [list(point(session, p, "points")) for p in points]
    options = {}
    if closed:
        options["closed"] = True
    if pen is not None:
        options["pen"] = int(pen)
    if line_type:
        options["line_type"] = line_type
    if kind == "fill":
        options["pattern"] = pattern or "Solid"
        options["background_pen"] = int(background_pen or 0)
        options["show_area"] = bool(show_area)
    r = bridge(D.add_drafting, level_guid(level), kind, json.dumps(path), json.dumps(options))
    return {"guids": [r["guid"]] if r.get("guid") else [], "points_m": path}


@tool("draft.on_drawing", {"required": ["drawing", "kind", "points"], "properties": {
    "drawing": {"type": "string", "description": "Name or GlobalId of a section, elevation or 3D document."},
    "kind": {"type": "string", "enum": ["line", "polyline", "arc", "circle", "rectangle", "fill", "spline",
                                        "text", "dimension", "leader"]},
    "points": {"type": "array", "items": {"type": "array", "items": {"type": ["number", "string"]},
                                          "minItems": 2, "maxItems": 3},
               "description": "[right, up] on the drawing (up is the elevation), or world [x, y, z]; project units or "
                              "strings with units. dimension: the points to measure, then one on its line. "
                              "leader: arrow tip, bends, text position."},
    "text": {"type": "string", "description": "text and leader: the text. dimension: its label (default the length)."},
    "size": {"type": ["number", "string"], "description": "Text size in paper mm (default 2.5)."},
    "closed": {"type": "boolean", "description": "Polyline or spline: close it (default false)."},
    "pen": _PEN, "line_type": _LINE_TYPE, "pattern": _PATTERN,
    "background_pen": {"type": "integer", "description": "Fill: background pen, 0 for none."},
    "show_area": {"type": "boolean", "description": "Fill: show the area as text."}}}, writes=True)
def on_drawing(session, drawing, kind, points, text="", size=None, closed=False, pen=None, line_type="",
               pattern="", background_pen=None, show_area=False):
    """Draw 2D linework, fills, text or dimensions on a section, elevation or 3D document, e.g. to finish a facade."""
    path = [lengths(session, *p) for p in points]
    options = {}
    if closed:
        options["closed"] = True
    if pen is not None:
        options["pen"] = int(pen)
    if line_type:
        options["line_type"] = line_type
    if kind == "fill":
        options.update(pattern=pattern or "Solid", background_pen=int(background_pen or 0), show_area=bool(show_area))
    r = bridge(V.add_view_annotation, _drawing_guid(drawing), kind, json.dumps(path), str(text or ""), json.dumps(options))
    if size is not None:
        bridge(N.set_annotation_size, r["guid"], str(size))
    return {"guids": [r["guid"]]}


@tool("draft.list_on_drawing", {"required": ["drawing"], "properties": {
    "drawing": {"type": "string", "description": "Name or GlobalId of a section, elevation or 3D document."}}})
def list_on_drawing(session, drawing):
    """The 2D elements drawn on a section, elevation or 3D document, with their points in metres on the drawing."""
    rows = bridge(V.view_annotations, _drawing_guid(drawing))["annotations"]
    return {"elements": [{k: v for k, v in row.items() if k != "curves"} for row in rows]}


_ON = {"type": "string", "description": "GlobalId of a 2D element drawn on a section or an elevation."}
_VIEW_POINT = {"type": "array", "items": {"type": ["number", "string"]}, "minItems": 2, "maxItems": 2}


@tool("draft.edit_on_drawing", {"required": ["element", "action", "points"], "properties": {
    "element": _ON,
    "action": {"type": "string", "enum": ["set_points", "trim", "offset"]},
    "points": {"type": "array", "items": _VIEW_POINT,
               "description": "[right, up] on the drawing. set_points: all its points. trim: a point on the side to "
                              "keep, then two points of the boundary line. offset: the point the copy goes through."},
    "bulges": {"type": "array", "items": {"type": "number"},
               "description": "set_points: tan(sweep/4) for each edge of a polyline or fill, 0 for a straight edge."}}},
    writes=True)
def edit_on_drawing(session, element, action, points, bulges=None):
    """Move the points of a 2D element on a section or an elevation, trim or extend it, or make a parallel copy."""
    path = [lengths(session, *p) for p in points]
    if action == "set_points":
        bridge(V.set_view_points, element, json.dumps(path), json.dumps(bulges) if bulges is not None else "")
        return {"guids": [element]}
    if len(path) != (3 if action == "trim" else 1):
        raise AgentError("bad_input", hint="trim takes three points" if action == "trim" else "offset takes one point")
    if action == "trim":
        bridge(V.trim_view_annotation, element, *path[0], *path[1], *path[2])
        return {"guids": [element]}
    return {"guids": [bridge(V.offset_view_annotation, element, *path[0])["guid"]]}


@tool("draft.fill_on_drawing", {"required": ["drawing", "point"], "properties": {
    "drawing": {"type": "string", "description": "Name or GlobalId of a section or an elevation."},
    "point": _VIEW_POINT, "pattern": _PATTERN, "pen": _PEN,
    "background_pen": {"type": "integer", "description": "Background pen, 0 for none."},
    "show_area": {"type": "boolean"}}}, writes=True)
def fill_on_drawing(session, drawing, point, pattern="", pen=None, background_pen=None, show_area=False):
    """Fill the space around a point that the lines of a section or an elevation enclose, e.g. a wall without its windows."""
    options = {"pattern": pattern or "Solid", "background_pen": int(background_pen or 0), "show_area": bool(show_area)}
    if pen is not None:
        options["pen"] = int(pen)
    return {"guids": [bridge(V.fill_view_at, _drawing_guid(drawing), *lengths(session, *point), json.dumps(options))["guid"]]}


@tool("draft.tag_on_drawing", {"required": ["drawing", "point"], "properties": {
    "drawing": {"type": "string", "description": "Name or GlobalId of a section or an elevation."},
    "point": {**_VIEW_POINT, "description": "[right, up] on the element to tag."},
    "at": {**_VIEW_POINT, "description": "Where the text goes, with a leader (default: at the point)."},
    "element": {"type": "string", "description": "GlobalId (default: the element the drawing shows at the point)."},
    "style": {"type": "string", "description": "Tag style (default: the element kind's)."},
    "template": {"type": "string", "description": "Text with fields, e.g. $mark$ or $material$."}}}, writes=True)
def tag_on_drawing(session, drawing, point, at=None, element="", style="", template=""):
    """Tag an element on a section or an elevation. The text follows the element's data and place."""
    options = {k: v for k, v in (("element", element), ("style", style), ("template", template)) if v}
    if at:
        options["at"] = lengths(session, *at)
    r = bridge(V.tag_on_view, _drawing_guid(drawing), *lengths(session, *point), json.dumps(options))
    return {"guids": [r["guid"]], "element": r["element"], "text": r["text"]}


@tool("draft.apply_fill", {"required": ["fill", "material"], "properties": {
    "fill": {"type": "string", "description": "GlobalId of a fill on a section or an elevation."},
    "material": {"type": "string", "description": "Building material."},
    "thickness": {"type": ["number", "string"], "description": "Thickness of the finish (default 4 mm)."}}}, writes=True)
def apply_fill(session, fill, material, thickness="4mm"):
    """Put a building material on the walls behind a fill of an elevation, so the 3D model and the quantities have it."""
    r = bridge(V.apply_fill, fill, material, *lengths(session, thickness))
    return {"guids": r["guids"], "area_m2": r["area"]}


@tool("draft.fill_from_shape", {"required": ["shape"], "properties": {
    "shape": {"type": "string", "description": "GlobalId of a closed polyline, circle or fill."},
    "pattern": _PATTERN, "show_area": {"type": "boolean"}}}, writes=True)
def fill_from_shape(session, shape, pattern="", show_area=False):
    """Fill a closed shape (a polyline, circle or fill) with a pattern, on the same level."""
    options = {}
    if pattern:
        options["pattern"] = pattern
    if show_area:
        options["show_area"] = True
    r = bridge(D.fill_from_shape, shape, json.dumps(options))
    return {"guids": [r["guid"]] if r.get("guid") else []}


@tool("draft.convert", {"required": ["shapes", "level", "mode"], "properties": {
    "shapes": SELECTOR,
    "level": _LEVEL,
    "mode": {"type": "string", "enum": ["walls", "slab", "roof"]},
    "height": {"type": "number", "description": "Wall height in metres (default 3)."}}}, writes=True)
def convert(session, shapes, level, mode, height=3.0):
    """Convert selected 2D lines to walls, or selected closed loops to a slab or a flat roof. One undo step."""
    guids = session.resolve(shapes)
    return bridge(SK.convert_shapes, json.dumps(guids), level_guid(level), mode, str(height))


@tool("draft.patterns", {})
def patterns(session):
    """List the fill patterns available to draft fills."""
    return {"patterns": bridge(D.fill_patterns)["patterns"]}


@tool("annotation.add", {"required": ["level", "kind", "points"], "properties": {
    "level": _LEVEL,
    "kind": {"type": "string", "enum": ["text", "dimension", "mark", "leader"]},
    "points": _POINTS,
    "text": {"type": "string", "description": "The text, or a dimension's labels separated by |."},
    "size": {"type": ["number", "string"], "description": "Text size in paper mm (default 2.5)."}}},
    writes=True)
def annotation_add(session, level, kind, points, text="", size=None):
    """Add an annotation: text at a point, a dimension chain, a mark or a leader with text."""
    path = [list(point(session, p, "points")) for p in points]
    r = bridge(N.add_annotation, level_guid(level), kind, json.dumps(path), str(text or ""))
    guid = r.get("guid", "")
    if size is not None and guid:
        bridge(N.set_annotation_size, guid, lengths(session, size)[0])
    return {"guids": [guid] if guid else [], "points_m": path}


@tool("annotation.tag", {"required": ["element"], "properties": {
    "element": {"type": "string", "description": "GlobalId of the element to tag."},
    "at": _POINT, "style": {"type": "string", "description": "Tag style name (default the element's kind)."},
    "leader": {"type": "boolean"}, "template": {"type": "string"}}}, writes=True)
def annotation_tag(session, element, at=None, style="", leader=None, template=""):
    """Tag an element with its Mark/size (or a chosen style and template)."""
    options = {}
    if at is not None:
        options["at"] = list(point(session, at, "at"))
    if style:
        options["style"] = style
    if leader is not None:
        options["leader"] = bool(leader)
    if template:
        options["template"] = template
    r = bridge(T.add_tag, element, json.dumps(options))
    return {"guids": [r["guid"]] if r.get("guid") else []}


@tool("annotation.tag_all", {"properties": {
    "level": _LEVEL, "elements": {"type": "array", "items": {"type": "string"}},
    "style": {"type": "string"}, "categories": {"type": "string"}}}, writes=True)
def annotation_tag_all(session, level="", elements=None, style="", categories=""):
    """Tag every untagged door, window and wall on a level (or the given elements)."""
    storey = level_guid(level) if level else ""
    r = bridge(T.tag_all, storey, json.dumps(elements or []), style, categories)
    return {"guids": r.get("guids", []), "count": len(r.get("guids", []))}


@tool("annotation.symbol", {"required": ["level", "kind", "points"], "properties": {
    "level": _LEVEL,
    "kind": {"type": "string", "enum": list(S.KINDS)},
    "points": _POINTS,
    "text": {"type": "string"}, "size": {"type": ["number", "string"]},
    "options": {"type": ["object", "string"],
                "description": "Symbol options: style, shape, leader, scale, auto, pen."}}}, writes=True)
def annotation_symbol(session, level, kind, points, text="", size=None, options=None):
    """Place a tag, north arrow, scale bar, revision cloud, angle/radius/diameter, level or spot symbol."""
    path = [list(point(session, p, "points")) for p in points]
    opts = dict(options) if isinstance(options, dict) else json.loads(options or "{}")
    if text:
        opts["text"] = str(text)
    if size is not None:
        opts["size"] = lengths(session, size)[0]
    r = bridge(S.add_symbol, level_guid(level), kind, json.dumps(path), json.dumps(opts))
    return {"guids": [r["guid"]] if r.get("guid") else [], "points_m": path}


@tool("annotation.auto_dimension", {"required": ["elements"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}, "description": "GlobalIds to dimension."},
    "offset": {"type": ["number", "string"], "description": "Distance from the elements (default 0.8 m)."}}},
    writes=True)
def auto_dimension(session, elements, offset="0.8m"):
    """Add a dimension chain along a row of aligned elements."""
    r = bridge(N.auto_dimension, json.dumps(list(elements)), lengths(session, offset)[0])
    return {"guids": r.get("guids", [])}


@tool("annotation.overall_dimension", {"required": ["elements"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}, "description": "GlobalIds to dimension."},
    "offset": {"type": ["number", "string"], "description": "Distance outside the bounds (default 0.8 m)."},
    "axis": {"type": "string", "enum": ["auto", "x", "y"],
             "description": "Which side to measure: x, y or auto (the longer one)."}}}, writes=True)
def overall_dimension(session, elements, offset="0.8m", axis="auto"):
    """Add one overall dimension across the selection's combined plan bounds."""
    r = bridge(N.overall_dimension, json.dumps(list(elements)), lengths(session, offset)[0], axis)
    return {"guids": [r["guid"]], "axis": r.get("axis")}


@tool("annotation.grid_dimension", {"required": ["level"], "properties": {
    "level": _LEVEL,
    "offset": {"type": ["number", "string"], "description": "Distance outside the grid (default 0.8 m)."},
    "axis": {"type": "string", "enum": ["auto", "x", "y"],
             "description": "Which axes to measure: x, y or auto (the one with more axes)."}}}, writes=True)
def grid_dimension(session, level, offset="0.8m", axis="auto"):
    """Add one dimension chain between a level's grid axes."""
    r = bridge(N.grid_dimension, level_guid(level), lengths(session, offset)[0], axis)
    return {"guids": [r["guid"]], "axis": r.get("axis"), "labels": r.get("labels")}
