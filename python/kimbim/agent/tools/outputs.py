# SPDX-License-Identifier: GPL-3.0-or-later
"""Output tools: drawings, sheets, schedules, checks (D102). Creating a drawing or sheet and placing a drawing
are model changes (write tools); listing and exporting change nothing (exports only write the file asked for).
PDF has no Python renderer: it goes through the app binary's `--export-sheet NUMBER model.ifc out.pdf`."""
from __future__ import annotations

import json
import math
import os
import pathlib
import shutil
import subprocess
import tempfile

from ... import app_bridge as B
from ... import checks as C
from ... import documents as D
from ... import drawings as DR
from ... import schedules as SC
from ... import settings as S
from ... import sheets as SH
from ... import underlays as U
from .. import messages
from ..catalogue import AgentError, bridge, tool
from ..render import app_binary, app_env
from .common import level_guid, point

_OUT = {"type": "string", "description": "Path of the file to write."}
_DRAWING = {"type": "string", "description": "Drawing name or GlobalId (drawings.list lists them)."}
_SHEET = {"type": "string", "description": "Sheet number (sheets.list lists them), e.g. \"A01\"."}


def _drawing_guid(ref) -> str:
    want = str(ref).strip().lower()
    for d in bridge(DR.drawings)["drawings"]:
        if d["guid"] == ref or d["name"].strip().lower() == want:
            return d["guid"]
    raise AgentError("not_found", what=ref)


def _sheet_number(ref) -> str:
    want = str(ref).strip().lower()
    for s in bridge(SH.sheets)["sheets"]:
        if s["number"].lower() == want or s["title"].strip().lower() == want:
            return s["number"]
    raise AgentError("not_found", what=ref)


def _write_text(path: str, text: str) -> None:
    try:
        pathlib.Path(path).write_text(text, encoding="utf-8")
    except OSError as ex:
        raise AgentError("bridge_error", hint=str(ex)) from None


# ---------------------------------------------------------------- drawings

@tool("drawings.list", {})
def drawings_list(session):
    """List the project's drawings: floor plans, sections and elevations with GlobalId, name, kind and level."""
    return {"drawings": bridge(DR.drawings)["drawings"]}


@tool("drawings.create", {"required": ["kind"], "properties": {
    "kind": {"type": "string", "enum": ["plan", "section", "elevation", "3d"]},
    "level": {"type": "string", "description": "Plan: the level (name or GlobalId)."},
    "line": {"type": "array", "items": {"type": "array"},
             "description": "Section/elevation: the marker line [[x, y], [x, y]] in project units."},
    "direction": {"type": ["string", "array"],
                  "description": "Section/elevation: which side of the line it looks at, \"left\" or \"right\" of "
                                 "start to end (default left), or a [x, y] point to look towards. 3D: a [x, y, z] "
                                 "look direction (default SE isometric)."},
    "up": {"type": "array", "items": {"type": "number"},
           "description": "3D: screen-up vector (default [0, 0, 1])."},
    "name": {"type": "string", "description": "3D: the document name."}}}, writes=True)
def drawings_create(session, kind, level="", line=None, direction="left", up=None, name=""):
    """Create a drawing. A plan needs a level. A section needs a line; an elevation takes a line too, or none to add
    the North/South/East/West elevations the model lacks. A 3D document needs only a look direction."""
    if kind == "3d":
        look = direction if isinstance(direction, list) and len(direction) == 3 else [1, -1, -1]
        return {"guid": bridge(DR.create_3d, json.dumps(look),
                              json.dumps(up or [0, 0, 1]), name or "")["guid"]}
    if kind == "plan":
        if not level:
            raise AgentError("bad_input", hint="a plan needs a level")
        return {"guid": bridge(DR.create_plan, level_guid(level))["guid"]}
    if line is None:
        if kind == "section":
            raise AgentError("bad_input", hint="a section needs a line")
        r = bridge(DR.create_elevations)
        return {"created": r.get("created", 0), "drawings": [d["guid"] for d in bridge(DR.drawings)["drawings"]
                                                              if d["kind"] == "elevation"]}
    if not isinstance(line, list) or len(line) != 2:
        raise AgentError("bad_input", hint="line must be [[x, y], [x, y]]")
    (x1, y1), (x2, y2) = point(session, line[0], "line[0]"), point(session, line[1], "line[1]")
    if isinstance(direction, list):
        lx, ly = point(session, direction, "direction")
    else:
        if direction not in ("left", "right"):
            raise AgentError("bad_input", hint="direction must be \"left\", \"right\" or a [x, y] point")
        length = math.dist((x1, y1), (x2, y2)) or 1.0
        nx, ny = -(y2 - y1) / length, (x2 - x1) / length  # the left normal
        sign = 1 if direction == "left" else -1
        lx, ly = (x1 + x2) / 2 + sign * nx, (y1 + y2) / 2 + sign * ny
    make = DR.create_section if kind == "section" else DR.create_elevation
    return {"guid": bridge(make, x1, y1, x2, y2, lx, ly)["guid"]}


@tool("drawings.detail", {"required": ["drawing"], "properties": {
    "drawing": _DRAWING,
    "level": {"type": "string", "enum": ["", "coarse", "medium", "fine"],
              "description": "Detail level; empty shows everything."}}}, writes=True)
def drawings_detail(session, drawing, level=""):
    """Set a drawing's detail level (coarse, medium, fine or empty). One undo step."""
    r = bridge(DR.set_drawing_detail, _drawing_guid(drawing), level)
    return {**r, "detail": level}


@tool("drawings.hide", {"required": ["drawing", "elements"], "properties": {
    "drawing": _DRAWING,
    "elements": {"type": "array", "items": {"type": "string"}, "description": "GlobalIds to hide."}}}, writes=True)
def drawings_hide(session, drawing, elements):
    """Hide elements in this drawing only. One undo step."""
    return bridge(DR.set_drawing_hidden, _drawing_guid(drawing), json.dumps(elements), "true")


@tool("drawings.show", {"required": ["drawing", "elements"], "properties": {
    "drawing": _DRAWING,
    "elements": {"type": "array", "items": {"type": "string"}, "description": "GlobalIds to show again."}}},
    writes=True)
def drawings_show(session, drawing, elements):
    """Show elements hidden in this drawing. One undo step."""
    return bridge(DR.set_drawing_hidden, _drawing_guid(drawing), json.dumps(elements), "false")


@tool("drawings.show_all", {"required": ["drawing"], "properties": {"drawing": _DRAWING}}, writes=True)
def drawings_show_all(session, drawing):
    """Show every element hidden in this drawing. One undo step."""
    return bridge(DR.clear_drawing_hidden, _drawing_guid(drawing))


@tool("drawings.hidden", {"required": ["drawing"], "properties": {"drawing": _DRAWING}})
def drawings_hidden(session, drawing):
    """The elements hidden in this drawing by its own list."""
    return bridge(DR.drawing_hidden, _drawing_guid(drawing))


@tool("drawings.dependent", {"required": ["drawing"], "properties": {
    "drawing": _DRAWING, "name": {"type": "string"},
    "crop": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4,
             "description": "[x0, y0, x1, y1] in paper mm (default: inherit the parent crop)."},
    "scale": {"type": "integer", "minimum": 1, "maximum": 1000,
              "description": "Optional 1:N scale override."}}}, writes=True)
def drawings_dependent(session, drawing, name="", crop=None, scale=0):
    """A dependent cropped view that inherits its parent's view. One undo step."""
    return bridge(DR.create_dependent_view, _drawing_guid(drawing), name,
                  json.dumps(crop or []), scale or "")


@tool("drawings.dependents", {"properties": {"drawing": _DRAWING}})
def drawings_dependents(session, drawing=""):
    """Every dependent view, or the dependents of one drawing."""
    return bridge(DR.dependent_views, _drawing_guid(drawing) if drawing else "")


@tool("drawings.set_scale", {"required": ["drawing", "scale"], "properties": {
    "drawing": _DRAWING,
    "scale": {"type": "integer", "minimum": 1, "maximum": 1000,
              "description": "1:N, e.g. 100. At 1:200 and coarser, model view options leave out small furnishings."}}},
    writes=True)
def drawings_set_scale(session, drawing, scale):
    """Set a drawing's scale (1:N); coarser drawings use the project's model view options."""
    guid = _drawing_guid(drawing)
    r = bridge(DR.set_drawing_scale, guid, int(scale))
    return {"guid": r.get("guid", guid), "scale": int(scale)}


@tool("drawings.export", {"required": ["drawing", "format", "out"], "properties": {
    "drawing": _DRAWING, "format": {"type": "string", "enum": ["svg", "dxf", "dwg", "pdf"]}, "out": _OUT}})
def drawings_export(session, drawing, format, out):
    """Export a drawing as SVG, DXF or DWG (pdf: put it on a sheet and use sheets.export). DWG needs a DWG
    converter (LibreDWG, or the ODA File Converter set in preferences)."""
    guid = _drawing_guid(drawing)
    if format == "svg":
        _write_text(out, bridge(DR.generate_drawing, guid)["svg"])
    elif format == "dxf":
        bridge(B.export_drawing_dxf, guid, out)
    elif format == "dwg":
        bridge(B.export_drawing_dwg, guid, out)
    else:
        raise AgentError("bad_input", hint="a drawing has no PDF of its own: place it on a sheet, then sheets.export")
    return {"path": out}


# ---------------------------------------------------------------- sheets

@tool("sheets.list", {})
def sheets_list(session):
    """List the sheets: number, title, paper size and the drawings placed on each."""
    return {"sheets": [{"number": s["number"], "title": s["title"], "paper": s["paper"],
                        "views": [{k: v[k] for k in ("drawing", "name", "x", "y", "scale")} for v in s["views"]]}
                       for s in bridge(SH.sheets)["sheets"]]}


@tool("sheets.create", {"required": ["title"], "properties": {
    "title": {"type": "string"}, "paper": {"type": "string", "enum": ["A1", "A3"], "description": "Default A1."}}},
    writes=True)
def sheets_create(session, title, paper="A1"):
    """Create an empty sheet; it gets the next number (A01, A02...)."""
    return {"number": bridge(SH.add_sheet, paper, title)["number"]}


@tool("sheets.place_drawing", {"required": ["sheet", "drawing"], "properties": {
    "sheet": _SHEET, "drawing": _DRAWING,
    "at": {"type": "array", "items": {"type": "number"}, "description": "[x, y] top-left on the sheet in mm; "
                                                                       "default: a free spot."},
    "scale": {"type": "integer", "minimum": 1, "description": "1:scale (default 100)."}}}, writes=True)
def sheets_place_drawing(session, sheet, drawing, at=None, scale=100):
    """Put a drawing on a sheet at a scale (1:100 by default)."""
    if at is not None and len(at) != 2:
        raise AgentError("bad_input", hint="at must be [x, y] in mm")
    x, y = at if at else (-1, -1)
    number = _sheet_number(sheet)
    bridge(SH.place_drawing, number, _drawing_guid(drawing), x, y, scale)
    return {"sheet": number}


def _pdf(number: str, out: str) -> None:
    app = app_binary()
    if app is None:
        raise AgentError("render_failed", hint=messages.text("hint_no_app"))
    with tempfile.TemporaryDirectory() as tmp:
        ifc = str(pathlib.Path(tmp) / "model.ifc")
        bridge(D.export_ifc, ifc)
        # D419: the app opens a plain IFC copy, so the project's settings (pens, purposes, title blocks,
        # fonts) go beside it, and the files they name (fonts, sheet pictures) into the helper's data folder.
        settings = pathlib.Path(tmp) / "settings.json"
        settings.write_bytes(S.to_bytes())
        data = pathlib.Path(tmp) / "data"
        store = data / "underlays"
        for name in U.referenced(S.current()):
            source = U.file_path(name)
            if source is not None:
                store.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, store / name)
        env = {**app_env(), "KIMBIM_DATA_DIR": str(data)}
        try:
            done = subprocess.run([str(app), "--export-sheet", number, "--settings", str(settings), ifc, out],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace",
                                  timeout=300, env=env)
        except (OSError, subprocess.SubprocessError) as ex:
            raise AgentError("render_failed", hint=str(ex)) from None
    if done.returncode != 0 or not pathlib.Path(out).exists():
        raise AgentError("render_failed", hint=(done.stderr or done.stdout or f"exit code {done.returncode}").strip())


@tool("sheets.export", {"required": ["sheet", "format", "out"], "properties": {
    "sheet": _SHEET, "format": {"type": "string", "enum": ["pdf", "svg", "dxf", "dwg"]}, "out": _OUT}})
def sheets_export(session, sheet, format, out):
    """Export a sheet as PDF, SVG, DXF or DWG. PDF needs the NicBim app binary (render_failed when it is missing);
    DWG needs a DWG converter."""
    number = _sheet_number(sheet)
    if format == "svg":
        bridge(SH.export_sheet_svg, number, out)
    elif format == "dxf":
        bridge(B.export_sheet_dxf, number, out)
    elif format == "dwg":
        bridge(B.export_sheet_dwg, number, out)
    else:
        _pdf(number, out)
    return {"path": out}


# ---------------------------------------------------------------- schedules

def _scheme(ref) -> dict:
    want = str(ref).strip().lower()
    for s in SC.schemes():
        if s["id"].lower() == want or (s.get("name") or "").strip().lower() == want:
            return s
    raise AgentError("not_found", what=ref)


_SCHEDULE = {"type": "string", "description": "Schedule id or name (schedules.list lists them)."}


@tool("schedules.list", {})
def schedules_list(session):
    """List the schedules (door, window, wall... tables) with the classes and fields of each."""
    return {"schedules": [{"id": s["id"], "name": s.get("name", ""), "builtin": s["builtin"],
                           "classes": s.get("classes", []), "fields": s.get("fields", [])}
                          for s in SC.schemes()]}


@tool("schedules.get", {"required": ["schedule"], "properties": {
    "schedule": _SCHEDULE, "limit": {"type": "integer", "minimum": 1, "description": "Rows to return (default 500)."},
    "merge": {"type": "boolean", "description": "Merge identical items (group headers and footers follow the scheme)."}}})
def schedules_get(session, schedule, limit=500, merge=False):
    """Compute a schedule: its columns, rows (with the GlobalIds each row stands for), totals and count."""
    r = bridge(SC.schedule, _scheme(schedule)["id"], "true" if merge else "false")
    rows = r["rows"]
    return {"columns": r["columns"], "rows": rows[:limit], "totals": r["totals"], "count": r["count"],
            "truncated": len(rows) > limit}


@tool("schedules.embedded", {"required": ["parent", "child", "elements"], "properties": {
    "parent": {"type": "string", "description": "Parent schedule id."},
    "child": {"type": "string", "description": "Child schedule id."},
    "elements": {"type": "array", "items": {"type": "string"},
                 "description": "Selected parent element GlobalIds."},
    "merge": {"type": "boolean"}}})
def schedules_embedded(session, parent, child, elements, merge=False):
    """The child schedule's rows related to the selected parent elements."""
    return bridge(SC.embedded_schedule, parent, child, json.dumps(elements),
                  "true" if merge else "false")


@tool("schedules.export", {"required": ["schedule", "out"], "properties": {
    "schedule": _SCHEDULE, "out": {**_OUT, "description": "Path of the CSV file to write."},
    "merge": {"type": "boolean", "description": "Merge identical items."}}})
def schedules_export(session, schedule, out, merge=False):
    """Export a schedule as a CSV file."""
    bridge(SC.export_schedule, _scheme(schedule)["id"], "true" if merge else "false", out)
    return {"path": out}


# ---------------------------------------------------------------- checks

@tool("checks.run", {"required": ["checks"], "properties": {
    "checks": {"type": "array", "items": {"type": "string", "enum": list(C.CHECKS)}, "minItems": 1},
    "options": {"type": "object", "description": "Options per check, {check: {...}} (clash: mode, clearance...)."}}})
def checks_run(session, checks, options=None):
    """Run model checks: schema (IFC validation), ids (information requirements), clash (collisions), model
    (duplicates, rooms, zero-length walls...) and rules (the project's own limits, see
    rules.list). Returns the issues of each."""
    out = []
    for name in checks:
        r = bridge(C.run_check, name, json.dumps((options or {}).get(name) or {}))
        out.append({k: r[k] for k in ("check", "title", "counts", "issues", "groups", "seconds") if k in r})
    return {"checks": out}


@tool("checks.ids_report", {"required": ["out"], "properties": {"out": _OUT}})
def checks_ids_report(session, out):
    """Write the report of the last IDS check as a file."""
    bridge(C.export_ids_report, out)
    return {"path": out}
