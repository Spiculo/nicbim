# SPDX-License-Identifier: GPL-3.0-or-later
"""Documentation tools (doc 18 §6 item 3): drawing settings, rename and delete; sheet data, title block,
purpose, legends, symbols and schedules on sheets; schedule definitions. Each write is one undo step."""
from __future__ import annotations

import json

from ... import quantitysheets as QS
from ... import drawings as DR
from ... import legendviews as LV
from ... import matchlines as ML
from ... import scopes as SC
from ... import viewfilters as VF
from ... import viewplanes as VP
from ... import schedules as SC
from ... import sheets as SH
from ... import sketch as SK
from ... import worksheets as WS
from ..catalogue import AgentError, bridge, tool
from .common import lengths, level_guid, point
from .outputs import _DRAWING, _SHEET, _drawing_guid, _scheme, _sheet_number

_MM = {"type": "number", "description": "Millimetres on the sheet."}
_AT = {"type": "array", "items": {"type": "number"},
       "description": "[x, y] top-left on the sheet in mm; default: a free spot."}


def _at(at) -> tuple[float, float]:
    if at is None:
        return -1.0, -1.0
    if not isinstance(at, list) or len(at) != 2:
        raise AgentError("bad_input", hint="at must be [x, y] in mm")
    return float(at[0]), float(at[1])


# ---------------------------------------------------------------- drawings

@tool("drawings.rename", {"required": ["drawing", "name"], "properties": {
    "drawing": _DRAWING, "name": {"type": "string", "description": "The new name."}}}, writes=True)
def drawings_rename(session, drawing, name):
    """Rename a drawing; its markers and the sheets it is placed on show the new name."""
    guid = _drawing_guid(drawing)
    bridge(DR.rename_drawing, guid, name)
    return {"guid": guid, "name": name.strip()}


@tool("drawings.delete", {"required": ["drawing"], "properties": {"drawing": _DRAWING}}, writes=True)
def drawings_delete(session, drawing):
    """Delete a drawing and its marker; it is also taken off every sheet it was placed on."""
    guid = _drawing_guid(drawing)
    bridge(DR.delete_drawing, guid)
    return {"guid": guid}


@tool("drawings.set_view", {"required": ["drawing"], "properties": {
    "drawing": _DRAWING,
    "depth": {"type": ["number", "string"], "description": "How far the view looks past the cut (project "
                                                          "units or \"3m\"): < 0 for infinite, 0 for the cut "
                                                          "only. On a plan: the view depth below its level "
                                                          "(at most 20 m; < 0 back to the project's)."},
    "tilt": {"type": "number", "minimum": -88.9, "maximum": 88.9,
             "description": "Section/elevation: the cut plane's angle about the marker line in degrees "
                            "(0 = vertical)."},
    "base": {"type": ["number", "string"], "description": "Section/elevation: the height of the marker line "
                                                         "(project units; the pivot of a tilted cut)."},
    "crop": {"type": "array", "items": {"type": "number"},
             "description": "[x0, y0, x1, y1] in paper mm crops the view; [0, 0, 0, 0] clears the crop."}}},
    writes=True)
def drawings_set_view(session, drawing, depth=None, tilt=None, base=None, crop=None):
    """Change a drawing's view: its depth, a section's tilt and base height, or its crop rectangle."""
    guid = _drawing_guid(drawing)
    if depth is None and tilt is None and base is None and crop is None:
        raise AgentError("bad_input", hint="give at least one of depth, tilt, base, crop")
    if crop is not None and len(crop) != 4:
        raise AgentError("bad_input", hint="crop must be [x0, y0, x1, y1] in mm")
    if depth is not None:
        metres = lengths(session, depth)[0]
        kind = next((d["kind"] for d in bridge(DR.drawings)["drawings"] if d["guid"] == guid), "")
        if kind == "plan":  # a plan looks down to its view depth (D91), not along a section's range
            guid = bridge(DR.set_view_depth, guid, metres).get("guid", guid)
        else:
            guid = bridge(DR.set_drawing_depth, guid, metres).get("guid", guid)
    if tilt is not None:
        guid = bridge(DR.set_drawing_tilt, guid, float(tilt)).get("guid", guid)
    if base is not None:
        guid = bridge(DR.set_drawing_base, guid, lengths(session, base)[0]).get("guid", guid)
    if crop is not None:
        guid = bridge(DR.set_drawing_crop, guid, *[float(v) for v in crop]).get("guid", guid)
    return {"guid": guid}


@tool("drawings.annotation_crop", {"required": ["drawing", "crop"], "properties": {
    "drawing": _DRAWING,
    "crop": {"type": "array", "items": {"type": "number"},
             "description": "[x0, y0, x1, y1] in paper mm crops only the annotations; [0, 0, 0, 0] clears it."}}},
    writes=True)
def drawings_annotation_crop(session, drawing, crop):
    """Crop only a drawing's annotations (tags, dimensions, symbols) to a paper rectangle."""
    if len(crop) != 4:
        raise AgentError("bad_input", hint="crop must be [x0, y0, x1, y1] in mm")
    return bridge(DR.set_annotation_crop, _drawing_guid(drawing), *[float(v) for v in crop])


@tool("drawings.set_path", {"required": ["drawing", "points"], "properties": {
    "drawing": {**_DRAWING, "description": "A section or elevation (name or GlobalId)."},
    "points": {"type": "array", "items": {"type": "array"},
               "description": "The marker path [[x, y], ...] in project units: two points for a straight "
                              "marker, more for a bent one."},
    "bulges": {"type": "array", "items": {"type": "number"},
               "description": "One per segment: tan(sweep/4) makes it an arc, 0 keeps it straight "
                              "(default all straight)."}}}, writes=True)
def drawings_set_path(session, drawing, points, bulges=None):
    """Replace a section or elevation marker's path: bend it with more points or curve a segment with a bulge."""
    guid = _drawing_guid(drawing)
    path = [list(point(session, p, "points")) for p in points]
    if len(path) < 2:
        raise AgentError("bad_input", hint="a path needs at least two points")
    bulges = [float(b) for b in (bulges if bulges is not None else [0.0] * (len(path) - 1))]
    if len(bulges) != len(path) - 1:
        raise AgentError("bad_input", hint="give one bulge per segment (points - 1)")
    r = bridge(DR.set_drawing_path, guid, json.dumps(path), json.dumps(bulges))
    return {"guid": r.get("guid", guid)}


# ---------------------------------------------------------------- sheets

@tool("sheets.get", {"required": ["sheet"], "properties": {"sheet": _SHEET}})
def sheets_get(session, sheet):
    """Describe one sheet: its drawings, legends, symbols, title block fields and placed tables."""
    number = _sheet_number(sheet)
    s = next(x for x in bridge(SH.sheets)["sheets"] if x["number"] == number)
    tables = bridge(SH.sheet_schedules, number)
    keep = ("number", "title", "paper", "views", "legends", "symbols", "title_block")
    return {**{k: s[k] for k in keep if k in s}, "schedules": tables.get("schedules", []),
            "lists": tables.get("lists", [])}


@tool("sheets.update", {"required": ["sheet"], "properties": {
    "sheet": _SHEET,
    "title": {"type": "string"},
    "number": {"type": "string", "description": "A new sheet number; it must be free."},
    "paper": {"type": "string", "description": "Paper size, e.g. A1, A3, ARCH D (sheets.papers lists them)."},
    "background": {"type": "string", "description": "Paper colour as #rrggbb."}}},
    writes=True)
def sheets_update(session, sheet, title=None, number=None, paper=None, background=None):
    """Change a sheet's title, number, paper size or background colour."""
    current = _sheet_number(sheet)
    changes = {k: v for k, v in (("title", title), ("number", number), ("paper", paper),
                                 ("background", background)) if v is not None}
    if not changes:
        raise AgentError("bad_input", hint="give at least one of title, number, paper, background")
    bridge(SH.update_sheet, current, json.dumps(changes))
    return {"sheet": changes.get("number", current)}


@tool("sheets.papers", {})
def sheets_papers(session):
    """List the paper sizes a sheet can use, with their width and height in mm."""
    return bridge(SH.papers)


@tool("sheets.delete", {"required": ["sheet"], "properties": {"sheet": _SHEET}}, writes=True)
def sheets_delete(session, sheet):
    """Delete a sheet; the drawings placed on it are kept."""
    number = _sheet_number(sheet)
    bridge(SH.delete_sheet, number)
    return {"sheet": number}


@tool("sheets.set_title_block", {"required": ["sheet"], "properties": {
    "sheet": _SHEET,
    "fields": {"type": "object", "additionalProperties": False,
               "properties": {f: {"type": "string"} for f in SH.TITLE_FIELDS},
               "description": "Title block fields to override, e.g. {\"issued\": \"For permit\"}; a value "
                              "equal to the one the sheet derives drops the override."},
    "at": {"type": "array", "items": {"type": "number"}, "description": "[x, y] top-left in mm to move it to."}}},
    writes=True)
def sheets_set_title_block(session, sheet, fields=None, at=None):
    """Edit a sheet's title block fields or move the title block."""
    number = _sheet_number(sheet)
    changes: dict = {}
    if fields:
        changes["fields"] = {str(k): str(v) for k, v in fields.items()}
    if at is not None:
        changes["x"], changes["y"] = _at(at)
    if not changes:
        raise AgentError("bad_input", hint="give fields or at")
    bridge(SH.set_title_block, number, json.dumps(changes))
    return {"sheet": number}


@tool("sheets.set_purpose", {"required": ["sheet", "purpose"], "properties": {
    "sheet": _SHEET,
    "purpose": {"type": "string", "description": "A purpose name (graphics.state lists them); \"\" for the "
                                                 "project's current one."}}}, writes=True)
def sheets_set_purpose(session, sheet, purpose):
    """Set the purpose (pen set, styles, renovation filter) a sheet prints with."""
    number = _sheet_number(sheet)
    bridge(SH.set_sheet_purpose, number, purpose)
    return {"sheet": number, "purpose": purpose}


@tool("sheets.place_legend", {"required": ["sheet"], "properties": {"sheet": _SHEET}}, writes=True)
def sheets_place_legend(session, sheet):
    """Place the legend of the sheet's purpose (renovation statuses, fills) at a free spot."""
    number = _sheet_number(sheet)
    return {"sheet": number, "id": bridge(SH.place_legend, number)["id"]}


@tool("sheets.place_symbol", {"required": ["sheet", "kind"], "properties": {
    "sheet": _SHEET,
    "kind": {"type": "string", "enum": ["north", "scalebar", "cloud", "text"],
             "description": "north arrow, scale bar, revision cloud or sheet text."},
    "at": _AT,
    "text": {"type": "string", "description": "cloud: its label; text: what it says (required)."},
    "size": {"type": "number", "minimum": 0.5, "description": "text: height in mm (default 3.5)."},
    "width": _MM, "height": _MM,
    "drawing": {**_DRAWING, "description": "scalebar: the drawing whose scale it shows (default the first)."}}},
    writes=True)
def sheets_place_symbol(session, sheet, kind, at=None, text=None, size=None, width=None, height=None,
                        drawing=None):
    """Place a north arrow, scale bar, revision cloud or a text on a sheet."""
    number = _sheet_number(sheet)
    options: dict = {}
    if at is not None:
        options["x"], options["y"] = _at(at)
    if text is not None:
        options["text"] = text
    if size is not None:
        options["size"] = float(size)
    if width is not None:
        options["w"] = float(width)
    if height is not None:
        options["h"] = float(height)
    if drawing:
        options["drawing"] = _drawing_guid(drawing)
    return {"sheet": number, "id": bridge(SH.place_sheet_symbol, number, kind, json.dumps(options))["id"]}


@tool("sheets.remove_item", {"required": ["sheet", "item"], "properties": {
    "sheet": _SHEET,
    "item": {"type": "string", "enum": ["legend", "symbol", "schedule"]},
    "id": {"type": "string", "description": "legend/symbol: the id sheets.get lists."},
    "index": {"type": "integer", "minimum": 0, "description": "schedule: its index in sheets.get's schedules."}}},
    writes=True)
def sheets_remove_item(session, sheet, item, id="", index=None):
    """Take a legend, symbol or schedule table off a sheet."""
    number = _sheet_number(sheet)
    if item == "schedule":
        if index is None:
            raise AgentError("bad_input", hint="a schedule is removed by index")
        bridge(SH.remove_schedule, number, int(index))
    else:
        if not id:
            raise AgentError("bad_input", hint=f"a {item} is removed by id")
        bridge(SH.remove_legend if item == "legend" else SH.remove_sheet_symbol, number, id)
    return {"sheet": number}


@tool("sheets.set_drawing", {"required": ["sheet", "drawing"], "properties": {
    "sheet": _SHEET, "drawing": _DRAWING,
    "at": {"type": "array", "items": {"type": "number"}, "description": "[x, y] new top-left in mm."},
    "scale": {"type": "integer", "minimum": 1, "maximum": 1000, "description": "1:N on this sheet."},
    "title": {"type": "string", "description": "A new title; it renames the drawing itself."}}}, writes=True)
def sheets_set_drawing(session, sheet, drawing, at=None, scale=None, title=None):
    """Move a drawing already on a sheet, change its scale there, or retitle it."""
    number, guid = _sheet_number(sheet), _drawing_guid(drawing)
    changes: dict = {}
    if at is not None:
        changes["x"], changes["y"] = _at(at)
    if scale is not None:
        changes["scale"] = int(scale)
    if title is not None:
        changes["title"] = title
    if not changes:
        raise AgentError("bad_input", hint="give at, scale or title")
    bridge(SH.update_placed, number, guid, json.dumps(changes))
    return {"sheet": number, "drawing": guid}


@tool("sheets.remove_drawing", {"required": ["sheet", "drawing"], "properties": {
    "sheet": _SHEET, "drawing": _DRAWING}}, writes=True)
def sheets_remove_drawing(session, sheet, drawing):
    """Take a drawing off a sheet; the drawing itself is kept."""
    number, guid = _sheet_number(sheet), _drawing_guid(drawing)
    bridge(SH.remove_placed, number, guid)
    return {"sheet": number, "drawing": guid}


@tool("sheets.set_symbol", {"required": ["sheet", "id"], "properties": {
    "sheet": _SHEET,
    "id": {"type": "string", "description": "The symbol id sheets.get lists."},
    "at": {"type": "array", "items": {"type": "number"}, "description": "[x, y] new top-left in mm."},
    "text": {"type": "string"}, "width": _MM, "height": _MM,
    "size": {"type": "number", "minimum": 0.5, "description": "text: height in mm."},
    "drawing": {**_DRAWING, "description": "scalebar: the drawing whose scale it shows."}}}, writes=True)
def sheets_set_symbol(session, sheet, id, at=None, text=None, width=None, height=None, size=None, drawing=None):
    """Move a sheet symbol or picture, or change its text, size or the drawing a scale bar follows."""
    number = _sheet_number(sheet)
    changes: dict = {}
    if at is not None:
        changes["x"], changes["y"] = _at(at)
    for key, value in (("text", text), ("w", width), ("h", height), ("size", size)):
        if value is not None:
            changes[key] = value
    if drawing:
        changes["drawing"] = _drawing_guid(drawing)
    if not changes:
        raise AgentError("bad_input", hint="give at least one change")
    bridge(SH.set_sheet_symbol, number, id, json.dumps(changes))
    return {"sheet": number, "id": id}


@tool("sheets.place_picture", {"required": ["sheet", "path"], "properties": {
    "sheet": _SHEET,
    "path": {"type": "string", "description": "A PNG or JPEG file; it is copied into the project."},
    "at": _AT,
    "width": {"type": "number", "minimum": 5, "description": "Width in mm (default 80; the height keeps the "
                                                            "picture's proportions)."}}}, writes=True)
def sheets_place_picture(session, sheet, path, at=None, width=None):
    """Place a picture (PNG or JPEG) on a sheet, such as a logo, a render or a site photo."""
    number = _sheet_number(sheet)
    options: dict = {}
    if at is not None:
        options["x"], options["y"] = _at(at)
    if width is not None:
        options["w"] = float(width)
    return {"sheet": number, "id": bridge(SH.place_sheet_image, number, path, json.dumps(options))["id"]}


@tool("sheets.place_table", {"required": ["sheet", "title", "header", "rows"], "properties": {
    "sheet": _SHEET, "title": {"type": "string"},
    "header": {"type": "array", "items": {"type": "string"}, "description": "Column names."},
    "rows": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
    "at": _AT, "width": _MM}}, writes=True)
def sheets_place_table(session, sheet, title, header, rows, at=None, width=180):
    """Place a fixed table on a sheet. One undo step."""
    number = _sheet_number(sheet)
    x, y = (at if at else [-1, -1])
    return bridge(SH.place_table, number, title, json.dumps(header), json.dumps(rows),
                  x, y, float(width))


@tool("sheets.place_schedule", {"required": ["sheet", "schedule"], "properties": {
    "sheet": _SHEET,
    "schedule": {"type": "string", "description": "Schedule id or name (schedules.list lists them)."},
    "at": _AT,
    "width": {"type": "number", "minimum": 20, "description": "Table width in mm (default 180)."}}}, writes=True)
def sheets_place_schedule(session, sheet, schedule, at=None, width=180):
    """Place a schedule table on a sheet; it prints with the sheet and updates with the model."""
    number = _sheet_number(sheet)
    x, y = _at(at)
    r = bridge(SH.place_schedule, number, _scheme(schedule)["id"], x, y, float(width))
    return {"sheet": number, "index": r["index"]}


@tool("sheets.quantities", {"properties": {
    "paper": {"type": "string", "description": "Paper size (default A3, or that of the sheets made before)."},
    "sections": {"type": "array", "items": {"type": "string", "enum": [s["id"].removeprefix("quantities-") for s in QS.SECTIONS]},
                 "description": "Tables to include (default every kind of element the model has)."},
    "title": {"type": "string", "description": "Title of new sheets (default Quantities)."},
    "prices": {"type": "boolean", "description": "Add the unit price and the cost of each row, and a cost summary (default false)."},
    "language": {"type": "string", "enum": ["en", "es"], "description": "Language of the tables on every sheet of the project."},
    "currency": {"type": "string", "description": "Shown with the prices, e.g. EUR."}}}, writes=True)
def sheets_quantities(session, paper="", sections=None, title="", prices=False, language="", currency=None):
    """Make or update the bill-of-quantities sheets: counts, lengths, surfaces and volumes by type, materials, rooms."""
    options = {"paper": paper, "title": title, "prices": bool(prices), "language": language or None, "currency": currency}
    if sections is not None:
        options["sections"] = [f"quantities-{s}" for s in sections]
    return {"sheets": bridge(QS.create_quantity_sheets, json.dumps(options))["sheets"]}


# ---------------------------------------------------------------- schedule definitions

_FIELD = {"type": "object", "required": ["source", "name"], "properties": {
    "source": {"type": "string", "enum": ["attribute", "info", "quantity", "property", "formula"]},
    "name": {"type": "string", "description": "The attribute, info field, quantity or property name; for a "
                                              "formula, the expression."},
    "pset": {"type": "string", "description": "property: its property set."},
    "label": {"type": "string", "description": "Column heading (optional)."}}}


@tool("schedules.fields", {"required": ["classes"], "properties": {
    "classes": {"type": "array", "items": {"type": "string"}, "description": "IFC classes, e.g. [\"IfcDoor\"]."}}})
def schedules_fields(session, classes):
    """List the fields a schedule of these IFC classes can show: attributes, info, quantities and properties."""
    return bridge(SC.schedule_fields, json.dumps(list(classes)))


@tool("schedules.save", {"required": ["name", "classes", "fields"], "properties": {
    "id": {"type": "string", "description": "An existing schedule's id to change; omit for a new one."},
    "name": {"type": "string"},
    "classes": {"type": "array", "items": {"type": "string"}, "description": "IFC classes it lists."},
    "fields": {"type": "array", "items": _FIELD, "description": "Its columns in order (schedules.fields)."},
    "group_by": {"type": "array", "items": {"type": "string"},
                 "description": "Field keys whose equal values share a row, \"source:name\" (e.g. "
                                "\"info:type\", \"quantity:width\", \"property:Pset_DoorCommon:FireRating\")."},
    "unit": {"type": "string", "enum": ["m", "mm", "cm"], "description": "Length unit of its columns."},
    "filters": {"type": "object", "description": "Flat AND/OR rules over fields: {op, rules:[{field, op, value}]}."},
    "sort": {"type": "array", "items": {"type": "object"},
             "description": "Ordered sort keys: [{field, descending}]."},
    "grouping": {"type": "object", "description": "Group headers/footers/totals: {headers, footers, totals}."},
    "formatting": {"type": "array", "items": {"type": "object"},
                   "description": "Per-field rules: [{field, rules:[{op, value, style:{fill, text, bold}}]}]."}}},
    writes=True)
def schedules_save(session, name, classes, fields, id="", group_by=None, unit=None,
                   filters=None, sort=None, grouping=None, formatting=None):
    """Create or change a schedule definition (stored in the project settings)."""
    scheme: dict = {"name": name, "classes": list(classes), "fields": [dict(f) for f in fields]}
    if id:
        scheme["id"] = _scheme(id)["id"]
    if group_by is not None:
        scheme["group_by"] = list(group_by)
    if unit is not None:
        scheme["unit"] = unit
    for key, value in (("filters", filters), ("sort", sort), ("grouping", grouping),
                       ("formatting", formatting)):
        if value is not None:
            scheme[key] = value
    return {"id": bridge(SC.save_schedule_scheme, json.dumps(scheme))["id"]}


@tool("schedules.delete", {"required": ["schedule"], "properties": {
    "schedule": {"type": "string", "description": "Schedule id or name."}}}, writes=True)
def schedules_delete(session, schedule):
    """Delete a custom schedule, or reset a built-in one to its default definition."""
    sid = _scheme(schedule)["id"]
    bridge(SC.delete_schedule_scheme, sid)
    return {"id": sid}


# ---------------------------------------------------------------- worksheets

_WORKSHEET = {"type": "string", "description": "Worksheet name or GlobalId (worksheets.list lists them)."}


def _worksheet_guid(ref) -> str:
    want = str(ref).strip().lower()
    for w in bridge(WS.worksheets)["worksheets"]:
        if w["guid"] == ref or w["name"].strip().lower() == want:
            return w["guid"]
    raise AgentError("not_found", what=ref)


@tool("worksheets.list", {})
def worksheets_list(session):
    """List the worksheets (2D-only drawing areas for details and sketches) with their drawings."""
    return {"worksheets": bridge(WS.worksheets)["worksheets"]}


@tool("worksheets.create", {"required": ["name"], "properties": {"name": {"type": "string"}}}, writes=True)
def worksheets_create(session, name):
    """Create a worksheet: a level of its own for 2D work, with its drawing. Draft on it with draft.add."""
    r = bridge(WS.create_worksheet, name)
    return {"guid": r["guid"], "drawing": r["drawing"]}


@tool("worksheets.rename", {"required": ["worksheet", "name"], "properties": {
    "worksheet": _WORKSHEET, "name": {"type": "string"}}}, writes=True)
def worksheets_rename(session, worksheet, name):
    """Rename a worksheet and its drawing."""
    guid = _worksheet_guid(worksheet)
    bridge(WS.rename_worksheet, guid, name)
    return {"guid": guid, "name": name.strip()}


@tool("worksheets.delete", {"required": ["worksheet"], "properties": {"worksheet": _WORKSHEET}}, writes=True)
def worksheets_delete(session, worksheet):
    """Delete a worksheet, its 2D elements and its drawing."""
    guid = _worksheet_guid(worksheet)
    bridge(WS.delete_worksheet, guid)
    return {"guid": guid}


# ---------------------------------------------------------------- sketches (W16)

def _sketch_guid(ref) -> str:
    want = str(ref).strip().lower()
    for s in bridge(SK.sketches)["sketches"]:
        if s["guid"] == ref or s["name"].strip().lower() == want:
            return s["guid"]
    raise AgentError("not_found", what=ref)


@tool("sketch.list", {})
def sketch_list(session):
    """List the sketches: worksheets used for free 2D drawing on a plane, with their plane and last conversion."""
    return bridge(SK.sketches)


@tool("sketch.create", {"required": ["name", "z"], "properties": {
    "name": {"type": "string"},
    "z": {"type": "number", "description": "Height above project zero, in metres."},
    "source": {"type": "string", "enum": ["level", "face", "named"], "description": "Where the plane came from."},
    "normal": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
               "description": "Face normal; a tilted or vertical face is supported."},
    "origin": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
               "description": "Picked face point [x, y, z] in metres; omit for a level sketch."},
    "host": {"type": "string", "description": "GlobalId of the wall/slab whose face is sketched, for an opening."},
    "plane": {"type": "string", "description": "Named work plane id, when source is named."}}}, writes=True)
def sketch_create(session, name, z, source="level", normal=None, origin=None, host="", plane=""):
    """Create a sketch worksheet at a height or on a plane: draw with the 2D tools, then convert."""
    return bridge(SK.create_sketch, name, str(z), source,
                  json.dumps(normal) if normal else "", json.dumps(origin) if origin else "", host,
                  "", "", plane)


@tool("sketch.work_planes", {})
def sketch_work_planes(session):
    """List the named work planes: saved origins and frames for sketches and reference geometry."""
    return bridge(SK.work_planes)


@tool("sketch.save_plane", {"required": ["name"], "properties": {
    "name": {"type": "string"},
    "origin": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
               "description": "A point on the plane [x, y, z] in metres."},
    "normal": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3,
               "description": "Plane normal; omit for a horizontal plane."},
    "x_axis": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
    "y_axis": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
    "id": {"type": "string", "description": "Stable id; derived from the name when omitted."}}}, writes=True)
def sketch_save_plane(session, name, origin=None, normal=None, x_axis=None, y_axis=None, id=""):
    """Save a named work plane for reuse by sketches and reference geometry. One undo step."""
    return bridge(SK.save_work_plane, name, json.dumps(origin) if origin else "",
                  json.dumps(normal) if normal else "", json.dumps(x_axis) if x_axis else "",
                  json.dumps(y_axis) if y_axis else "", id)


@tool("sketch.grid_plane", {"required": ["level", "axis"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."},
    "axis": {"type": "string", "description": "Grid axis tag (A, 1...)."},
    "name": {"type": "string", "description": "Work plane name (default: Grid <axis>)."}}}, writes=True)
def sketch_grid_plane(session, level, axis, name=""):
    """Save a vertical work plane along a grid axis. One undo step."""
    return bridge(SK.grid_work_plane, level_guid(level), axis, name)


@tool("sketch.delete_plane", {"required": ["plane"], "properties": {
    "plane": {"type": "string", "description": "Work plane id."}}}, writes=True)
def sketch_delete_plane(session, plane):
    """Remove a named work plane. Sketches already made on it keep their own frame."""
    return bridge(SK.delete_work_plane, plane)


@tool("sketch.pick_lines", {"required": ["sketch", "elements"], "properties": {
    "sketch": {"type": "string", "description": "Sketch name or GlobalId."},
    "elements": {"type": "array", "items": {"type": "string"},
                 "description": "GlobalIds of walls, slabs, roofs or other elements to trace."}}}, writes=True)
def sketch_pick_lines(session, sketch, elements):
    """Trace selected elements' plan edges onto the sketch as lines. One undo step."""
    return bridge(SK.pick_lines, _sketch_guid(sketch), json.dumps(elements))


@tool("sketch.convert", {"required": ["sketch", "level", "mode"], "properties": {
    "sketch": {"type": "string", "description": "Sketch name or GlobalId."},
    "level": {"type": "string", "description": "Target building level."},
    "mode": {"type": "string", "enum": ["walls", "slab", "roof", "opening", "ceiling"]},
    "height": {"type": "number", "description": "Wall height in metres (default 3)."}}}, writes=True)
def sketch_convert(session, sketch, level, mode, height=3.0):
    """Convert a sketch's lines to walls, or its closed loops to a slab or a flat roof. One undo step."""
    return bridge(SK.convert_sketch, _sketch_guid(sketch), level_guid(level), mode, str(height))


@tool("sketch.update", {"required": ["sketch"], "properties": {
    "sketch": {"type": "string", "description": "Sketch name or GlobalId."}}}, writes=True)
def sketch_update(session, sketch):
    """Re-run a sketch's last conversion after its lines changed. One undo step."""
    return bridge(SK.update_sketch, _sketch_guid(sketch))


@tool("sketch.delete", {"required": ["sketch"], "properties": {
    "sketch": {"type": "string", "description": "Sketch name or GlobalId."}}}, writes=True)
def sketch_delete(session, sketch):
    """Delete a sketch, its drawing and what is drawn on it; converted model elements stay."""
    guid = _sketch_guid(sketch)
    bridge(SK.delete_sketch, guid)
    return {"guid": guid}


# ---------------------------------------------------------------- scope boxes (W5.5)

@tool("scope.list", {})
def scope_list(session):
    """Every scope box with its id, name and corners."""
    return bridge(SC.scope_boxes)


@tool("scope.create", {"required": ["name", "min", "max"], "properties": {
    "name": {"type": "string"},
    "min": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
    "max": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}}}, writes=True)
def scope_create(session, name, min, max):
    """Save a named 3D scope box from its min and max corners. One undo step."""
    return bridge(SC.create_scope_box, name, json.dumps(min), json.dumps(max))


@tool("scope.delete", {"required": ["scope"], "properties": {
    "scope": {"type": "string", "description": "Scope box id."}}}, writes=True)
def scope_delete(session, scope):
    """Remove a scope box."""
    return bridge(SC.delete_scope_box, scope)


@tool("scope.assign", {"required": ["drawing"], "properties": {
    "drawing": _DRAWING,
    "scope": {"type": "string", "description": "Scope box id; empty clears the scope."}}}, writes=True)
def scope_assign(session, drawing, scope=""):
    """Scope a drawing to a box, or clear it. One undo step."""
    return bridge(SC.assign_scope_box, _drawing_guid(drawing), scope)


@tool("scope.selection_bounds", {"required": ["elements"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}}}}, writes=True)
def scope_selection_bounds(session, elements):
    """The world bounding box of selected elements, ready for scope.create."""
    return bridge(SC.selection_bounds, json.dumps(elements))


# ---------------------------------------------------------------- view filters (W5.9)

@tool("viewfilters.list", {})
def viewfilters_list(session):
    """Every view filter with its id, name and rules."""
    return bridge(VF.view_filters)


@tool("viewfilters.save", {"required": ["id", "name", "rules"], "properties": {
    "id": {"type": "string", "description": "Stable filter id."},
    "name": {"type": "string"},
    "rules": {"type": "array", "items": {"type": "object"},
              "description": "[{name, when, then}] in the graphics rule syntax."}}}, writes=True)
def viewfilters_save(session, id, name, rules):
    """Save a view filter. One undo step."""
    return bridge(VF.save_view_filter, id, name, json.dumps(rules))


@tool("viewfilters.delete", {"required": ["id"], "properties": {
    "id": {"type": "string", "description": "View filter id."}}}, writes=True)
def viewfilters_delete(session, id):
    """Remove a view filter."""
    return bridge(VF.delete_view_filter, id)


@tool("viewfilters.assign", {"required": ["drawing", "filter"], "properties": {
    "drawing": _DRAWING,
    "filter": {"type": "string", "description": "View filter id."},
    "enabled": {"type": "boolean", "description": "Assign (default true) or remove it."}}}, writes=True)
def viewfilters_assign(session, drawing, filter, enabled=True):
    """Assign or remove a view filter on a drawing. One undo step."""
    return bridge(VF.assign_view_filter, _drawing_guid(drawing), filter, "true" if enabled else "false")


# ---------------------------------------------------------------- per-view work planes (W16.1)

@tool("view.work_plane", {"required": ["level"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."}}})
def view_work_plane(session, level):
    """The work plane stored on a level, or {} when it has none."""
    return bridge(VP.level_work_plane, level_guid(level))


@tool("view.set_work_plane", {"required": ["level"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."},
    "enabled": {"type": "boolean"},
    "z": {"type": "number", "description": "Plane height in metres."},
    "angle": {"type": "number", "description": "Plan rotation in radians."},
    "tilt": {"type": "number", "description": "Tilt in degrees (0-85)."},
    "bearing": {"type": "number", "description": "Tilt bearing in degrees."}}}, writes=True)
def view_set_work_plane(session, level, enabled=False, z=0, angle=0, tilt=0, bearing=0):
    """Store a work plane on a level. One undo step."""
    return bridge(VP.set_level_work_plane, level_guid(level), "true" if enabled else "false",
                  str(z), str(angle), str(tilt), str(bearing))


# ---------------------------------------------------------------- matchlines (W5.6)

@tool("matchline.create", {"required": ["level", "start", "end"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."},
    "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
    "label": {"type": "string"}}}, writes=True)
def matchline_create(session, level, start, end, label="Match line"):
    """A matchline with its label at the midpoint. One undo step."""
    return bridge(ML.create_matchline, level_guid(level), start[0], start[1], end[0], end[1], label)


@tool("matchline.list", {"required": ["level"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."}}})
def matchline_list(session, level):
    """Every matchline on a level."""
    return bridge(ML.matchlines, level_guid(level))


@tool("matchline.delete", {"required": ["matchline"], "properties": {
    "matchline": {"type": "string", "description": "Matchline GlobalId."}}}, writes=True)
def matchline_delete(session, matchline):
    """Remove a matchline and its label. One undo step."""
    return bridge(ML.delete_matchline, matchline)


# ---------------------------------------------------------------- legend views (W5.7)

@tool("legend.create", {"required": ["name"], "properties": {"name": {"type": "string"}}}, writes=True)
def legend_create(session, name):
    """A free-form legend view (a worksheet) that can be placed on sheets. One undo step."""
    return bridge(LV.create_legend_view, name)


@tool("legend.list", {})
def legend_list(session):
    """Every legend view with its worksheet and drawing."""
    return bridge(LV.legend_views)


@tool("legend.place", {"required": ["sheet", "legend"], "properties": {
    "sheet": {"type": "string", "description": "Sheet number."},
    "legend": {"type": "string", "description": "Legend view name or GlobalId."},
    "x": {"type": "number"}, "y": {"type": "number"}, "scale": {"type": "integer"}}}, writes=True)
def legend_place(session, sheet, legend, x=-1, y=-1, scale=100):
    """Place a legend view's drawing on a sheet. One undo step."""
    return bridge(LV.place_legend_view, sheet, legend, x, y, scale)
