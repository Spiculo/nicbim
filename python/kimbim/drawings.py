# SPDX-License-Identifier: GPL-3.0-or-later
"""Sections, elevations and detail views in the app (Slice 14, D60/D61). Same protocol as app_bridge.

A drawing is model data (an IfcAnnotation DRAWING, see drawgen); its SVG is a cache keyed by the
model state, never model data. Generation runs in a child Python process from a snapshot of the
model, because IfcOpenShell's SVG serializer holds the GIL for seconds on real files (spike S6).

A detail view is a plan drawing of a level cropped to a polygonal region (drawgen Kind "detail"),
at its own scale, with an IfcAnnotation DETAIL on the level as its plan marker (create_detail).
"""
from __future__ import annotations

import atexit
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.util.element
import numpy as np

from . import app_bridge as B
from . import authoring as A
from . import drawgen as G

SIDES = ("north", "south", "east", "west")
# D138: model view options by scale. At 1:coarse_from and coarser the small furnishings are left
# out; finer drawings keep everything. A project can replace the table in `model_view_options`.
VIEW_OPTIONS = {"coarse_from": 200,
                "coarse_hidden_classes": ["IfcFurniture", "IfcFurnishingElement",
                                          "IfcSanitaryTerminal", "IfcElectricAppliance"]}
_CACHE_SIZE = 4  # model states remembered per drawing (undo/redo returns to cached ones)
_cache: dict[str, dict[tuple, str]] = {}
_worker = None  # (Popen, state) of the long-lived generator, or None
_bounds_cache: dict[tuple, list] = {}  # state -> model [lo, hi] in metres
_timeout = 0.0  # drawing generation timeout in seconds (0: no limit); set from the preferences
_hlr = "exact"  # hidden-line mode: "exact" (fast on BREP-heavy models) or "poly"


def set_drawing_timeout(seconds) -> str:
    """The drawing generation timeout (seconds; 0 = no limit). A slower drawing is abandoned."""
    global _timeout
    try:
        _timeout = max(0.0, float(seconds))
    except (TypeError, ValueError):
        return A._fail("bad timeout")
    return B._dump({"ok": True, "timeout": _timeout})


def set_drawing_hlr(mode) -> str:
    """The hidden-line mode: "exact" or "poly". The generator child inherits it through the env."""
    global _hlr
    _hlr = "poly" if str(mode) == "poly" else "exact"
    os.environ["KIMBIM_SVG_OPTS"] = json.dumps({"svg-poly": _hlr == "poly"})
    return B._dump({"ok": True, "hlr": _hlr})


def _state_key() -> tuple:
    # The drawing revision ignores sheet-placement edits (D72/D74: moving a view, legend or symbol on
    # a sheet), so a move does not invalidate the generated drawing cache (see app_bridge._drawing_ids).
    return id(B._model), B._drawing_rev()


def _drawings():
    return [a for a in B._model.by_type("IfcAnnotation") if G.is_drawing(a) and G.settings_of(a) is not None]


def _view_options() -> dict:
    """The effective model-view options: the built-in table overridden key by key by the project."""
    from . import settings as S

    table = dict(VIEW_OPTIONS)
    own = S.current().get("model_view_options")
    if isinstance(own, dict):
        if isinstance(own.get("coarse_from"), (int, float)) and not isinstance(own["coarse_from"], bool):
            table["coarse_from"] = float(own["coarse_from"])
        classes = own.get("coarse_hidden_classes")
        if isinstance(classes, list) and all(isinstance(c, str) for c in classes):
            table["coarse_hidden_classes"] = list(classes)
    return table


def view_options_error(value) -> str | None:
    """Validate the `model_view_options` project setting."""
    if value in (None, {}):
        return None
    if not isinstance(value, dict):
        return "model view options are an object"
    if "coarse_from" in value and not (isinstance(value["coarse_from"], (int, float))
                                      and not isinstance(value["coarse_from"], bool)
                                      and 1 <= value["coarse_from"] <= 1000):
        return "coarse_from must be a scale between 1 and 1000"
    classes = value.get("coarse_hidden_classes")
    if classes is not None and not (isinstance(classes, list) and all(isinstance(c, str) for c in classes)):
        return "coarse_hidden_classes is a list of IFC class names"
    return None


def hidden_by_scale(scale) -> set[str]:
    """The GlobalIds a drawing at 1:`scale` leaves out (empty at finer scales)."""
    try:
        scale = float(scale)
    except (TypeError, ValueError):
        return set()
    options = _view_options()
    if scale < float(options["coarse_from"]):
        return set()
    classes = tuple(options["coarse_hidden_classes"])
    if not classes or B._model is None:
        return set()
    hidden = set()
    for cls in classes:
        try:
            hidden.update(e.GlobalId for e in B._model.by_type(cls))
        except RuntimeError:
            continue  # a class this schema does not have
    return hidden


def _drawing(guid: str):
    d = A._by_guid(guid) if B._model is not None else None
    return d if d is not None and G.is_drawing(d) and G.settings_of(d) is not None else None


def resolve_view_depth(storey_guid: str, s: dict) -> float:
    """D91: the view's own depth below, else its level's, else the project setting."""
    from . import settings as S

    if s.get("view_depth") is not None:
        return float(s["view_depth"])
    levels = S.current().get("view_depth_levels", {})
    if isinstance(levels, dict) and storey_guid in levels:
        return float(levels[storey_guid])
    return float(S.current().get("view_depth", G.PLAN_DEPTH))


def drawings() -> str:
    """[{guid, name, kind, depth (metres, null = infinite), auto, points, look, stale}]"""
    out = []
    if B._model is not None:
        key = _state_key()
        from . import viewdraft

        drawn = viewdraft.digests()  # D393: what was drawn on each view, for the open ones to follow
        bounds = None
        for d in _drawings():
            s = G.settings_of(d)
            if s.get("auto") and s.get("side"):  # the template elevations' markers follow the model
                bounds = bounds if bounds is not None else _bounds_json()  # cached per model state
                s = G.fitted(s, bounds)
            storey = G._storey(d, s) if s["kind"] == "plan" else None
            if s["kind"] == "plan" and storey is None:
                continue  # its level was deleted
            detail = s["kind"] == "detail"
            out.append({"guid": d.GlobalId, "name": d.Name or "", "kind": s["kind"], "depth": s["depth"],
                        "auto": s["auto"], "side": s.get("side") or "", "points": s["points"], "look": s["look"],
                        "bulges": s.get("bulges") or [], "tilt": float(s.get("tilt", 0.0)),
                        "crop": s.get("crop"), "annotation_crop": s.get("annotation_crop"),
                        "scale": int(s.get("scale") or (G.DETAIL_SCALE if detail else G.SCALE)),
                        **({"region": s.get("region") or [], "source_level": s.get("storey", "")} if detail else {}),
                        **({"storey": s["storey"], "elevation": round(G.storey_elevation(storey), 6),
                            "cut": float(s.get("cut", G.PLAN_CUT)),
                            "view_depth": resolve_view_depth(s["storey"], s)} if storey else {}),
                        **({"direction": s.get("direction") or [], "up": s.get("up") or []}
                           if s["kind"] == "3d" else {}),
                        "drawn": drawn.get(d.GlobalId, "") + drawn.get(s.get("parent") or "", ""),
                        "stale": not any(k[:2] == key for k in _cache.get(d.GlobalId, {}))})
        # Archicad's Project Map order: floor plans (by story height), sections, elevations, details/3D.
        order = {"plan": 0, "section": 1, "elevation": 2, "detail": 3, "3d": 4}
        out.sort(key=lambda d: (order[d["kind"]], d.get("elevation", 0.0), d["name"]))
    return B._dump({"drawings": out})


_building_cache: dict[tuple, list] = {}  # state -> GlobalIds of the building's drawn products


def drawing_bounds() -> str:
    """The building's bounding box in metres ({lo, hi}, from placements) and its drawn products
    (`guids`): the app frames the drawings on those elements' meshes (exact, roofs included) and runs
    its visible-element pass there, not on the whole georeferenced site. Once per model state: the
    app asks for every drawing it generates, and walking a large model is seconds."""
    if B._model is None:
        return A._fail("no model open")
    lo, hi = _bounds_json()
    state = _state_key()
    guids = _building_cache.get(state)
    if guids is None:
        guids = [p.GlobalId for p in G.building_products(B._model)]
        _building_cache.clear()
        _building_cache[state] = guids
    return B._dump({"ok": True, "lo": lo, "hi": hi, "guids": guids})


def _new(name: str, s: dict, bounds=None):
    f = B._model
    drawing = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=name)
    drawing.ObjectType = "DRAWING"
    G.write_settings(f, drawing, s)
    # `bounds` is worked out once by the caller: model_bounds walks every product (the Centro Educativo
    # is 1.6 s), and creating a plan and four elevations would pay it once per drawing otherwise.
    G.place(f, drawing, s, G.model_bounds(f) if bounds is None else bounds)
    G.store_path(f, drawing, s)  # a bent or curved marker keeps its path in the drawing's own frame
    return drawing


def create_template_elevations():
    """North, South, East and West elevations of a new project (D61, Archicad's default template).
    Called by new_project before its history starts, so they are part of the empty project."""
    bounds = G.model_bounds(B._model)
    for side in SIDES:
        points, look = G.auto_marker(side, bounds)
        _new(f"{side.capitalize()} Elevation",
             {"kind": "elevation", "points": points, "look": look, "depth": None, "auto": True, "side": side}, bounds)


def plan_name(storey) -> str:
    return f"{storey.Name or 'Level'} Floor Plan"


def create_plan(storey_guid: str, undoable: bool = True, bounds=None) -> str:
    """The floor plan of a story (Archicad: every story has one), cut 1.10 m above it."""
    storey = A._by_guid(storey_guid) if B._model is not None else None
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    made = {}

    def action():
        made["guid"] = _new(plan_name(storey), {"kind": "plan", "points": [], "look": [], "depth": None,
                                                "auto": True, "side": "", "storey": storey.GlobalId,
                                                "cut": G.PLAN_CUT}, bounds).GlobalId
        return 1

    if not undoable:  # part of another action (a new level, a new project)
        action()
        return B._dump({"ok": True, "guid": made["guid"]})
    return B._dump({**B._run(action), "guid": made["guid"]})


def _plans_by_storey() -> dict:
    out = {}
    for d in _drawings():
        s = G.settings_of(d)
        if s["kind"] == "plan" and not s.get("parent"):
            out[s["storey"]] = d
    return out


def create_drawings() -> str:
    """Add what a model is missing (an opened IFC has no drawings): a floor plan for every story and
    the North/South/East/West elevations, fitted to the model. One undoable step."""
    if B._model is None:
        return A._fail("no model open")
    have_plans = _plans_by_storey()
    stories = [st for st in B._model.by_type("IfcBuildingStorey")
               if st.GlobalId not in have_plans and not A._is_model(st)]  # worksheets make their own
    have = {G.settings_of(d).get("side") for d in _drawings()}
    missing = [side for side in SIDES if side not in have]

    def action():
        bounds = G.model_bounds(B._model)  # once for every drawing this makes
        for st in stories:
            create_plan(st.GlobalId, undoable=False, bounds=bounds)
        for side in missing:
            points, look = G.auto_marker(side, bounds)
            _new(f"{side.capitalize()} Elevation",
                 {"kind": "elevation", "points": points, "look": look, "depth": None, "auto": True, "side": side}, bounds)
        return len(stories) + len(missing)

    if not stories and not missing:
        return B._dump({"ok": True, "created": 0})
    return B._dump({**B._run(action), "created": len(stories) + len(missing)})


def create_elevations() -> str:
    """Add the North/South/East/West elevations a model is missing (an opened IFC has none), fitted
    to the model like a new project's template elevations. One undoable step."""
    if B._model is None:
        return A._fail("no model open")
    have = {G.settings_of(d).get("side") for d in _drawings()}
    missing = [side for side in SIDES if side not in have]

    def action():
        bounds = G.model_bounds(B._model)  # once for every elevation this makes
        for side in missing:
            points, look = G.auto_marker(side, bounds)
            _new(f"{side.capitalize()} Elevation",
                 {"kind": "elevation", "points": points, "look": look, "depth": None, "auto": True, "side": side}, bounds)
        return len(missing)

    if not missing:
        return B._dump({"ok": True, "created": 0})
    return B._dump({**B._run(action), "created": len(missing)})


def _next_name(prefix: str) -> str:
    taken = {d.Name for d in _drawings()}
    n = 1
    while f"{prefix} {n}" in taken:
        n += 1
    return f"{prefix} {n}"


def _create(kind, points, bulges, look_x, look_y, depth, tilt=0.0, base=0.0) -> str:
    if B._model is None:
        return A._fail("no model open")
    try:
        points = [[float(p[0]), float(p[1])] for p in points]
        bulges = [float(b) for b in bulges]
        look = [float(look_x), float(look_y)]
        depth = float(depth)
        tilt = float(tilt)
        base = float(base)
    except (TypeError, ValueError, IndexError) as ex:
        return A._fail(f"bad input: {ex}")
    if len(points) < 2 or any(math.dist(points[i], points[i + 1]) < 1e-6 for i in range(len(points) - 1)):
        return A._fail("draw the line with two different points")
    if abs(tilt) >= 89.0 or not math.isfinite(tilt):
        return A._fail("the tilt must be less than 89 degrees")
    bulges = (bulges + [0.0] * max(0, len(points) - 1))[: len(points) - 1]
    s = {"kind": kind, "points": points, "look": look, "depth": None if depth < 0 else depth, "auto": False,
         "bulges": bulges, "tilt": tilt, "base": base}
    made = {}

    def action():
        drawing = _new(_next_name("Section" if kind == "section" else "Elevation"), s)
        made["guid"] = drawing.GlobalId
        return 1

    r = B._run(action)
    return B._dump({**r, "guid": made["guid"]})


def create_section(x1, y1, x2, y2, look_x, look_y, depth=-1.0) -> str:
    """A section along x1,y1-x2,y2 (world metres) looking towards the side of look_x,look_y (D61:
    Archicad's third click). depth < 0 = infinite (Archicad's default), 0 = the cut only."""
    return _create("section", [[x1, y1], [x2, y2]], [], look_x, look_y, depth)


def create_elevation(x1, y1, x2, y2, look_x, look_y, depth=-1.0) -> str:
    """An elevation marker placed by hand (same input as create_section)."""
    return _create("elevation", [[x1, y1], [x2, y2]], [], look_x, look_y, depth)


def create_drawing_path(kind, points_json, bulges_json, look_x, look_y, depth=-1.0, tilt=0.0, base=0.0) -> str:
    """A section or elevation along a path: `points_json` is [[x, y], ...] in world metres (a bend is
    several points; a curve is a segment with a non-zero bulge), `bulges_json` a bulge per segment
    (tan of a quarter of the sweep, 0 = straight), `tilt` the cut plane's angle about the line and
    `base` the height the line lies at (the tilt's pivot)."""
    try:
        import json as _json
        points = _json.loads(points_json) if isinstance(points_json, str) else points_json
        bulges = _json.loads(bulges_json) if isinstance(bulges_json, str) else bulges_json
    except ValueError as ex:
        return A._fail(f"bad input: {ex}")
    if not isinstance(points, list) or not isinstance(bulges, list):
        return A._fail("bad input: the path needs a list of points")
    return _create(kind, points, bulges, look_x, look_y, depth, tilt, base)


def _edit(guid: str, change) -> str:
    d = _drawing(guid)
    if d is None:
        return A._fail("not a drawing")

    def action():
        change(d)
        return 1

    return B._dump(B._run(action))


def set_drawing_scale(guid: str, scale) -> str:
    """Set a drawing's scale, 1:`scale` (1-1000). Coarser drawings use the model view options: at
    1:200 and below (D138) the small furnishings are left out. One undo step."""
    try:
        value = int(scale)
    except (TypeError, ValueError):
        return A._fail("bad scale")
    if not 1 <= value <= 1000:
        return A._fail("the scale must be between 1 and 1000")

    def change(d):
        s = G.settings_of(d)
        s["scale"] = value
        G.write_settings(B._model, d, s)

    return _edit(guid, change)


def set_annotation_crop(guid: str, x0=None, y0=None, x1=None, y1=None) -> str:
    """Crop only the annotations of a drawing to a rectangle in paper millimetres (x0, y0, x1, y1);
    all zero clears it. The model keeps its own crop. One undo step."""
    values = [x0, y0, x1, y1]
    rect = None
    if not all(v in (None, "", 0, 0.0) for v in values):
        try:
            ax, ay, bx, by = (float(v) for v in values)
        except (TypeError, ValueError):
            return A._fail("bad annotation crop")
        if not all(math.isfinite(v) for v in (ax, ay, bx, by)):
            return A._fail("bad annotation crop")
        ax, bx = sorted((ax, bx))
        ay, by = sorted((ay, by))
        if bx - ax < 1e-6 or by - ay < 1e-6:
            return A._fail("the annotation crop is too small")
        rect = [ax, ay, bx, by]

    def change(d):
        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        s["annotation_crop"] = rect
        G.write_settings(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_drawing_crop(guid: str, x0=None, y0=None, x1=None, y1=None) -> str:
    """Crop a drawing's view to a rectangle in paper millimetres (x0, y0, x1, y1); all zero clears
    the crop. One undo step."""
    values = [x0, y0, x1, y1]
    rect = None
    if not all(v in (None, "", 0, 0.0) for v in values):
        try:
            ax, ay, bx, by = (float(v) for v in values)
        except (TypeError, ValueError):
            return A._fail("bad crop")
        if not all(math.isfinite(v) for v in (ax, ay, bx, by)):
            return A._fail("bad crop")
        ax, bx = sorted((ax, bx))
        ay, by = sorted((ay, by))
        if bx - ax < 1e-6 or by - ay < 1e-6:
            return A._fail("the crop rectangle is too small")
        rect = [ax, ay, bx, by]

    def change(d):
        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        s["crop"] = rect
        G.write_settings(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_drawing_depth(guid: str, depth) -> str:
    """Horizontal range: depth in metres, < 0 for infinite, 0 for the cut only."""
    try:
        depth = float(depth)
    except (TypeError, ValueError):
        return A._fail("bad depth")

    def change(d):
        s = G.settings_of(d)
        s["depth"] = None if depth < 0 else depth
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.model_bounds(B._model))

    return _edit(guid, change)


def set_drawing_path(guid: str, points_json: str, bulges_json: str = "[]", tilt=None, base=None) -> str:
    """Replace a section or elevation's marker path (world metres) and its bulges (one per segment).
    `tilt` and `base` keep their current values when omitted."""
    try:
        points = json.loads(points_json)
        bulges = json.loads(bulges_json) if bulges_json else []
        if not isinstance(points, list) or len(points) < 2:
            raise ValueError("the path needs two points")
        points = [[float(p[0]), float(p[1])] for p in points]
        bulges = [float(b) for b in bulges]
    except (TypeError, ValueError, IndexError) as ex:
        return A._fail(f"bad path: {ex}")
    if any(math.dist(points[i], points[i + 1]) < 1e-6 for i in range(len(points) - 1)):
        return A._fail("two points of the path are the same")
    if tilt is not None and abs(float(tilt)) >= 89.0:
        return A._fail("the tilt must be less than 89 degrees")

    def change(d):
        s = G.settings_of(d)
        if s is None or s["kind"] == "plan":
            raise ValueError("not a section or elevation")
        s.update({"points": points, "auto": False,
                  "bulges": (bulges + [0.0] * max(0, len(points) - 1))[: len(points) - 1],
                  "tilt": float(s.get("tilt", 0.0)) if tilt is None else float(tilt),
                  "base": float(s.get("base", 0.0)) if base is None else float(base)})
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.model_bounds(B._model))
        G.store_path(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_drawing_tilt(guid: str, degrees) -> str:
    """The cut plane's angle about the marker line (0 = vertical section)."""
    try:
        tilt = float(degrees)
    except (TypeError, ValueError):
        return A._fail("bad angle")
    if not math.isfinite(tilt) or abs(tilt) >= 89.0:
        return A._fail("the tilt must be less than 89 degrees")

    def change(d):
        s = G.settings_of(d)
        if s is None or s["kind"] == "plan":
            raise ValueError("not a section or elevation")
        s["tilt"] = tilt
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.model_bounds(B._model))
        G.store_path(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_drawing_base(guid: str, metres) -> str:
    """The height the marker line lies at: the pivot of an oblique cut plane."""
    try:
        base = float(metres)
    except (TypeError, ValueError):
        return A._fail("bad height")
    if not math.isfinite(base):
        return A._fail("bad height")

    def change(d):
        s = G.settings_of(d)
        if s is None or s["kind"] == "plan":
            raise ValueError("not a section or elevation")
        s["base"] = base
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.model_bounds(B._model))
        G.store_path(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_view_depth(guid: str, depth) -> str:
    """D91: a plan's view depth below its level (metres); < 0 clears the view's own override."""
    try:
        depth = float(depth)
    except (TypeError, ValueError):
        return A._fail("bad depth")
    if depth > 20:
        return A._fail("bad depth")

    def change(d):
        s = G.settings_of(d)
        if s is None or s.get("kind") != "plan":
            raise ValueError("not a plan drawing")
        s["view_depth"] = None if depth < 0 else depth
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.model_bounds(B._model), resolve_view_depth(s["storey"], s))

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def create_dependent_view(parent_guid: str, name: str = "", crop_json: str = "", scale="") -> str:
    """A drawing that inherits its parent's view and stores only its crop and optional scale (W5.6).
    Moving, re-cropping or re-scaling the parent reaches every dependent. One undo step."""
    parent = _drawing(parent_guid)
    if parent is None:
        return A._fail("unknown drawing")
    base = G.settings_of(parent)
    if base is None:
        return A._fail("not a drawing")
    name = (name or "").strip() or f"{parent.Name or 'Drawing'} Dependent"
    taken = {d.Name for d in _drawings()}
    candidate, number = name, 2
    while candidate in taken:
        candidate, number = f"{name} {number}", number + 1
    rect = None
    if crop_json and crop_json.strip():
        try:
            values = json.loads(crop_json)
            if values:
                ax, ay, bx, by = (float(v) for v in values)
                if not all(math.isfinite(v) for v in (ax, ay, bx, by)):
                    raise ValueError
                ax, bx = sorted((ax, bx))
                ay, by = sorted((ay, by))
                if bx - ax < 1e-6 or by - ay < 1e-6:
                    raise ValueError
                rect = [ax, ay, bx, by]
        except (TypeError, ValueError):
            return A._fail("the crop is [x0, y0, x1, y1] in paper millimetres")
    scale_value = None
    if scale not in ("", None):
        try:
            scale_value = int(scale)
        except (TypeError, ValueError):
            return A._fail("the scale must be a number")
        if not 1 <= scale_value <= 1000:
            return A._fail("the scale must be between 1 and 1000")
    made = {}

    def action():
        f = B._model
        child = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=candidate)
        child.ObjectType = "DRAWING"
        child.ObjectPlacement = parent.ObjectPlacement
        pset = ifcopenshell.api.pset.add_pset(f, product=child, name=G.PSET)
        props = {"Kind": base["kind"], "Parent": parent.GlobalId,
                 "Crop": (json.dumps([round(float(v), 3) for v in rect], separators=(",", ":"))
                          if rect else "")}
        if scale_value is not None:
            props["Scale"] = scale_value
        ifcopenshell.api.pset.edit_pset(f, pset=pset, properties=props)
        made["guid"] = child.GlobalId
        return 1, [child.GlobalId], []

    try:
        r = B._run(action)
    except Exception as ex:
        return A._fail(f"{type(ex).__name__}: {ex}")
    return B._dump({**r, "guid": made["guid"], "parent": parent.GlobalId, "name": candidate,
                    "crop": rect, "scale": scale_value if scale_value is not None else base["scale"]})


def dependent_views(parent_guid: str = "") -> str:
    """Every dependent view, or the dependents of one parent, with their crop and scale."""
    out = []
    for drawing in _drawings():
        data = ifcopenshell.util.element.get_pset(drawing, G.PSET) or {}
        parent = data.get("Parent")
        if not parent or (parent_guid and parent != parent_guid):
            continue
        s = G.settings_of(drawing)
        if s is None:
            continue
        out.append({"guid": drawing.GlobalId, "name": drawing.Name or "", "parent": parent,
                    "kind": s.get("kind"), "crop": s.get("crop"), "scale": s.get("scale")})
    return B._dump({"ok": True, "views": out})


def set_drawing_hidden(guid: str, guids_json: str, hide="true") -> str:
    """Hide or show the selected elements in one drawing only (W16.1). One undo step."""
    try:
        guids = json.loads(guids_json or "[]")
        if not isinstance(guids, list):
            raise ValueError
        wanted = {str(value) for value in guids}
    except (TypeError, ValueError):
        return A._fail("the hidden list is a list of GlobalIds")
    hiding = str(hide).strip().lower() in ("1", "true", "yes", "on")

    def change(d):
        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        current = [str(value) for value in (s.get("hidden") or [])]
        if hiding:
            s["hidden"] = list(dict.fromkeys(current + sorted(wanted)))
        else:
            s["hidden"] = [value for value in current if value not in wanted]
        G.write_settings(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def set_drawing_detail(guid: str, level: str) -> str:
    """Set a drawing's detail level (coarse, medium, fine or empty for all). One undo step."""
    level = str(level or "").strip().lower()
    if level not in ("", "coarse", "medium", "fine"):
        return A._fail("the detail level is coarse, medium or fine")

    def change(d):
        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        s["detail"] = level
        G.write_settings(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def drawing_detail(guid: str) -> str:
    """A drawing's detail level (empty when it shows everything)."""
    drawing = _drawing(guid)
    if drawing is None:
        return A._fail("unknown drawing")
    s = G.settings_of(drawing)
    if s is None:
        return A._fail("not a drawing")
    return B._dump({"ok": True, "detail": s.get("detail") or ""})


def clear_drawing_hidden(guid: str) -> str:
    """Show every element hidden in one drawing (view filters and the purpose still apply). One step."""
    def change(d):
        s = G.settings_of(d)
        if s is None:
            raise ValueError("not a drawing")
        s["hidden"] = []
        G.write_settings(B._model, d, s)

    try:
        return _edit(guid, change)
    except ValueError as ex:
        return A._fail(str(ex))


def drawing_hidden(guid: str) -> str:
    """The elements hidden in one drawing by its own list."""
    drawing = _drawing(guid)
    if drawing is None:
        return A._fail("unknown drawing")
    s = G.settings_of(drawing)
    if s is None:
        return A._fail("not a drawing")
    return B._dump({"ok": True, "hidden": s.get("hidden") or []})


def rename_drawing(guid: str, name: str) -> str:
    name = (name or "").strip()
    if not name:
        return A._fail("type a name")

    def change(d):
        d.Name = name

    return _edit(guid, change)


def delete_drawing(guid: str) -> str:
    def change(d):
        from . import sheets  # late: sheets imports this module
        from . import viewdraft

        viewdraft.remove(viewdraft.drawn_on(guid))  # D393: what was drawn on it
        for child in json.loads(dependent_views(guid)).get("views", []):  # W5.6: dependents go too
            child_drawing = _drawing(child["guid"])
            if child_drawing is not None:
                sheets.remove_drawing_placements(child["guid"])
                ifcopenshell.api.root.remove_product(B._model, product=child_drawing)
        marker = _detail_marker(guid)  # a detail's callout goes with it
        if marker is not None:
            ifcopenshell.api.root.remove_product(B._model, product=marker)
        sheets.remove_drawing_placements(guid)  # no broken views left on its sheets
        ifcopenshell.api.root.remove_product(B._model, product=d)

    return _edit(guid, change)


# ---------------------------------------------------------------- detail views (linked, cropped plans)
# A detail is a plan drawing of a source level cropped to a polygonal region (KIMBIM_Drawing Kind
# "detail", Region in world metres, Scale 1:n) plus a plan marker (an IfcAnnotation DETAIL) that
# references it. Its SVG is the plan's own content at the detail's scale, framed by the region's
# bounding box in metres (see drawgen.detail_frame), so it is the same coordinate system as the plan.

DETAIL_KIND = "detail"
DETAIL_MIN_SCALE = 1
DETAIL_MAX_SCALE = 1000


def _detail_settings(drawing):
    s = G.settings_of(drawing) if drawing is not None else None
    return s if s is not None and s.get("kind") == DETAIL_KIND else None


def _detail_marker(guid: str):
    """The detail's plan marker (an IfcAnnotation whose KIMBIM_Annotation.Drawing is `guid`)."""
    if B._model is None:
        return None
    for a in B._model.by_type("IfcAnnotation"):
        if a.ObjectType != "DETAIL":
            continue
        data = ifcopenshell.util.element.get_pset(a, "KIMBIM_Annotation") or {}
        if data.get("Drawing") == guid:
            return a
    return None


def _region(points_json) -> list:
    """A detail's region: [[x, y], ...] world metres, at least three points, no self-crossing."""
    try:
        points = json.loads(points_json) if isinstance(points_json, str) else points_json
        points = [[float(p[0]), float(p[1])] for p in points]
    except (TypeError, ValueError, IndexError, KeyError) as ex:
        raise ValueError(f"bad region: {ex}")
    if len(points) > 1 and math.dist(points[0], points[-1]) < 1e-9:
        points = points[:-1]  # a closed outline's repeated last point
    if len(points) < 3:
        raise ValueError("a detail needs at least three points")
    if any(not (math.isfinite(x) and math.isfinite(y)) for x, y in points):
        raise ValueError("the region's points must be numbers")
    if any(math.dist(points[i], points[(i + 1) % len(points)]) < 1e-9 for i in range(len(points))):
        raise ValueError("two points of the region are the same")
    from . import drafting

    if not drafting.is_simple(points):
        raise ValueError("the region's outline crosses itself")
    return points


def _detail_scale(scale) -> int:
    try:
        value = int(scale)
    except (TypeError, ValueError):
        raise ValueError("bad scale")
    if not DETAIL_MIN_SCALE <= value <= DETAIL_MAX_SCALE:
        raise ValueError("the scale must be between 1 and 1000")
    return value


def _detail_bubble(region):
    """Where a detail marker's bubble sits (just outside the region) and the region point its leader
    reaches (the nearest one on the outline)."""
    xs, ys = [p[0] for p in region], [p[1] for p in region]
    bubble = [(min(xs) + max(xs)) / 2, max(ys) + 1.5]
    best, target = None, (bubble[0], max(ys))
    for i, a in enumerate(region):
        b = region[(i + 1) % len(region)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = dx * dx + dy * dy
        t = 0.0 if length < 1e-12 else max(0.0, min(1.0, ((bubble[0] - a[0]) * dx + (bubble[1] - a[1]) * dy) / length))
        q = (a[0] + dx * t, a[1] + dy * t)
        distance = math.dist(bubble, q)
        if best is None or distance < best:
            best, target = distance, q
    return bubble, target


def _place_marker(marker, at, storey):
    """Inside an action: put a marker's bubble at `at` (world metres) at its level's height."""
    matrix = np.eye(4)
    matrix[0][3], matrix[1][3], matrix[2][3] = at[0], at[1], A._elevation(storey)
    ifcopenshell.api.geometry.edit_object_placement(B._model, product=marker, matrix=matrix, is_si=True)


def _new_detail_marker(storey, label, bubble, target, drawing_guid):
    """Inside an action: the plan callout of a detail (a bubble with its number, a leader to the
    region), its KIMBIM_Annotation.Drawing linking the drawing."""
    from . import annotations as N
    from . import layers, settings

    f = B._model
    marker = ifcopenshell.api.root.create_entity(f, ifc_class="IfcAnnotation", name=label)
    marker.ObjectType = "DETAIL"
    ifcopenshell.api.spatial.assign_container(f, products=[marker], relating_structure=storey)
    _place_marker(marker, bubble, storey)
    N._set(marker, "detail", label,
           [(0.0, 0.0), (target[0] - bubble[0], target[1] - bubble[1])],
           pen=settings.current().get("current_pen"), extra={"Drawing": drawing_guid})
    layers.assign_active(marker)
    return marker


def _detail_label(storey) -> str:
    """The next free number for a detail marker on `storey` (Archicad numbers them 1, 2, 3...)."""
    taken = set()
    for a in B._model.by_type("IfcAnnotation"):
        if a.ObjectType != "DETAIL" or ifcopenshell.util.element.get_container(a) != storey:
            continue
        data = ifcopenshell.util.element.get_pset(a, "KIMBIM_Annotation") or {}
        taken.add((data.get("Text") or "").strip())
    n = 1
    while str(n) in taken:
        n += 1
    return str(n)


def _vector3(value, what: str) -> list[float]:
    try:
        data = json.loads(value) if isinstance(value, str) else value
        values = [float(v) for v in data]
    except (TypeError, ValueError):
        raise ValueError(f"the {what} must be three numbers") from None
    if len(values) != 3 or not all(math.isfinite(v) for v in values):
        raise ValueError(f"the {what} must be three numbers")
    length = math.sqrt(sum(v * v for v in values))
    if length < 1e-9:
        raise ValueError(f"the {what} cannot be zero")
    return [v / length for v in values]


def create_3d(direction_json: str, up_json: str, name: str = "") -> str:
    """A 3D document: an orthographic axonometric of the whole model seen along `direction`
    (a world vector from the viewer) with `up` as screen up, drawn with hidden-line removal and
    placed on sheets like any other drawing. One undo step.

    The camera direction is stored with the drawing, so the document is a fixed view of the model
    (changing the model regenerates it, changing the 3D camera does not)."""
    if B._model is None:
        return A._fail("no model open")
    try:
        direction = _vector3(direction_json, "direction")
        up = _vector3(up_json, "up")
        if abs(sum(a * b for a, b in zip(direction, up))) > 0.999:
            raise ValueError("the up vector cannot be parallel to the direction")
    except ValueError as ex:
        return A._fail(str(ex))
    name = (name or "").strip() or _next_name("3D view")
    s = {"kind": "3d", "points": [], "look": [], "depth": None, "auto": False, "side": "",
         "direction": direction, "up": up, "bulges": [], "tilt": 0.0, "base": 0.0}
    made = {}

    def action():
        drawing = _new(name, s)
        made["guid"] = drawing.GlobalId
        return 1

    r = B._run(action)
    return B._dump({**r, "guid": made["guid"], "name": name})


def create_detail(level_guid: str, points_json: str, scale: int = 20, name: str = "") -> str:
    """An enlarged, cropped plan of `level_guid` over the region `points_json` ([[x, y], ...] world
    metres, at least three points), at 1:`scale` (20 by default), with its plan marker. One undo step.
    Returns {ok, guid, marker, name}."""
    if B._model is None:
        return A._fail("no model open")
    storey = A._by_guid(level_guid)
    if storey is None or not storey.is_a("IfcBuildingStorey"):
        return A._fail("unknown level")
    try:
        region = _region(points_json)
        scale = _detail_scale(scale)
    except ValueError as ex:
        return A._fail(str(ex))
    name = (name or "").strip() or _next_name("Detail")
    s = {"kind": DETAIL_KIND, "points": [], "look": [], "depth": None, "auto": True, "side": "",
         "storey": storey.GlobalId, "cut": G.PLAN_CUT, "view_depth": None, "bulges": [], "tilt": 0.0,
         "base": 0.0, "region": region, "scale": scale}
    made = {}

    def action():
        drawing = _new(name, s, G.EMPTY_BOUNDS)  # the camera frames the region: no model walk
        bubble, target = _detail_bubble(region)
        marker = _new_detail_marker(storey, _detail_label(storey), bubble, target, drawing.GlobalId)
        made.update(guid=drawing.GlobalId, marker=marker.GlobalId)
        return 1

    r = B._run(action)
    return B._dump({**r, "guid": made["guid"], "marker": made["marker"], "name": name})


def detail_info(guid: str) -> str:
    """{ok, kind: "detail", region, scale, source_level, name} for a detail drawing."""
    d = _drawing(guid)
    s = _detail_settings(d)
    if s is None:
        return A._fail("not a detail")
    return B._dump({"ok": True, "kind": DETAIL_KIND,
                    "region": [[round(float(x), 6), round(float(y), 6)] for x, y in s.get("region") or []],
                    "scale": int(s.get("scale") or G.DETAIL_SCALE), "source_level": s.get("storey", ""),
                    "name": d.Name or ""})


def update_detail(guid: str, changes_json: str) -> str:
    """Change a detail's name, scale and/or region ({"name": ..., "scale": ..., "region": [[x, y], ...]}).
    The drawing's camera and its plan marker follow the new region. One undo step."""
    d = _drawing(guid)
    s = _detail_settings(d)
    if s is None:
        return A._fail("not a detail")
    try:
        changes = json.loads(changes_json) if isinstance(changes_json, str) else changes_json
    except ValueError as ex:
        return A._fail(f"bad changes: {ex}")
    if not isinstance(changes, dict):
        return A._fail("bad changes")
    try:
        region = _region(changes["region"]) if "region" in changes else None
        scale = _detail_scale(changes["scale"]) if "scale" in changes else None
    except ValueError as ex:
        return A._fail(str(ex))
    name = None
    if "name" in changes:
        name = str(changes["name"] or "").strip()
        if not name:
            return A._fail("type a name")
    storey = G._storey(d, s)
    if storey is None:
        return A._fail("the detail's level no longer exists")

    def action():
        if name is not None:
            d.Name = name
        if region is not None:
            s["region"] = region
        if scale is not None:
            s["scale"] = scale
        G.write_settings(B._model, d, s)
        G.place(B._model, d, s, G.EMPTY_BOUNDS, resolve_view_depth(s["storey"], s))
        if region is not None:
            marker = _detail_marker(guid)
            if marker is not None:  # the callout follows the region
                bubble, target = _detail_bubble(region)
                from . import annotations as N

                data = ifcopenshell.util.element.get_pset(marker, N.PSET) or {}
                _place_marker(marker, bubble, storey)
                N._set(marker, "detail", data.get("Text") or "",
                       [(0.0, 0.0), (target[0] - bubble[0], target[1] - bubble[1])],
                       float(data.get("Size") or N.TEXT_SIZE), N._pen(data))
        return 1

    return B._dump(B._run(action))


def delete_detail(guid: str) -> str:
    """Remove a detail drawing and its plan marker (one undo step)."""
    d = _drawing(guid)
    if _detail_settings(d) is None:
        return A._fail("not a detail")

    def action():
        from . import sheets  # late: sheets imports this module

        marker = _detail_marker(guid)
        if marker is not None:
            ifcopenshell.api.root.remove_product(B._model, product=marker)
        sheets.remove_drawing_placements(guid)
        ifcopenshell.api.root.remove_product(B._model, product=d)
        return 1

    return B._dump(B._run(action))


def _python() -> str:
    """A Python interpreter for the child process. Inside the app, sys.executable is the app itself."""
    exe = Path(sys.executable or "")
    if exe.name.lower().startswith("python") and exe.exists():
        return str(exe)
    for candidate in (Path(sys.prefix) / "python.exe", Path(sys.prefix) / "bin" / "python3",
                      Path(sys.prefix) / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    raise RuntimeError("no Python interpreter found for drawing generation")


# The model snapshot handed to the child process (the serializer runs there, S6). Writing a large IFC
# is seconds of work (the Centro Educativo, 95 MB: ~20-30 s), so one snapshot per drawing state is kept
# and shared by every drawing generated at that state (creating plans and elevations makes one state).
# A long-lived worker (below) opens each snapshot once, so a second drawing at the same state is quick.
_SNAP_CACHE = 2
_snapshots: dict[tuple, tuple[str, str]] = {}  # state -> (snapshot path, its private temp folder)


def _stop_worker() -> None:
    global _worker
    if _worker is None:
        return
    proc = _worker[0]
    try:
        if proc.poll() is None:
            proc.stdin.write('{"op": "stop"}\n')
            proc.stdin.flush()
            proc.wait(timeout=3)
    except Exception:
        pass
    if proc.poll() is None:
        proc.kill()
    _worker = None


def forget_snapshots() -> None:
    """Drop the cached model snapshots and the generator (a different model was opened, or closing)."""
    _stop_worker()
    for _path_, folder in _snapshots.values():
        shutil.rmtree(folder, ignore_errors=True)
    _snapshots.clear()
    _bounds_cache.clear()
    _building_cache.clear()


def _snapshot() -> str:
    """Path of this model state's IFC snapshot, written once and reused while the state holds."""
    state = _state_key()
    cached = _snapshots.get(state)
    if cached is not None and os.path.exists(cached[0]):
        return cached[0]
    folder = tempfile.mkdtemp(prefix="kimbim-draw-")
    path = os.path.join(folder, "model.ifc")
    try:
        # Always serialize the model in memory. Copying the file on disk looked faster, but a drawing
        # created (or an element changed) in the open model is not in that file yet: the worker then
        # drew an empty drawing. The snapshot must show what the app is showing.
        Path(path).write_text(B._model.to_string(), encoding="utf-8")
    except Exception:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    _snapshots[state] = (path, folder)
    while len(_snapshots) > _SNAP_CACHE:  # the oldest state's snapshot leaves with its folder
        oldest = next(iter(_snapshots))
        folder_old = _snapshots.pop(oldest)[1]
        if folder_old:
            shutil.rmtree(folder_old, ignore_errors=True)
    return path


def _bounds_json() -> list:
    """The model's [lo, hi] in metres, once per state: the generator places the drawing without it."""
    state = _state_key()
    cached = _bounds_cache.get(state)
    if cached is not None:
        return cached
    lo, hi = G.model_bounds(B._model)
    out = [[float(v) for v in lo], [float(v) for v in hi]]
    _bounds_cache.clear()  # one state: the previous bounds are no longer needed
    _bounds_cache[state] = out
    return out


def _read_line(proc, timeout: float):
    """One line from the worker's stdout, or None if it takes longer than `timeout` seconds (0: wait)."""
    box: dict = {}

    def read():
        try:
            box["line"] = proc.stdout.readline()
        except (OSError, ValueError):
            box["line"] = ""

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    thread.join(None if timeout <= 0 else timeout)
    return box.get("line") if not thread.is_alive() else None


def _child_env() -> dict:
    """The environment for the drawing child: `kimbim` must be importable from it. The app does not set
    PYTHONPATH the way `pixi run kimbim` does, so the child failed to start and the drawing came out empty."""
    env = dict(os.environ)
    root = str(Path(__file__).resolve().parent.parent)
    parts = [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    if root not in parts:
        env["PYTHONPATH"] = os.pathsep.join([root, *parts])
    return env


def _worker_generate(snapshot: str, state: tuple, job: dict) -> dict:
    """Generate through the long-lived worker, (re)starting it when the model state changed. The child
    opens the snapshot once, so opening a second drawing on the same state costs nothing. A generation
    that runs past the timeout is abandoned (the worker is killed) and reported as a timeout."""
    global _worker
    if _worker is None or _worker[1] != state:
        _stop_worker()
        proc = subprocess.Popen([_python(), G.__file__, "--worker", snapshot], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", env=_child_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        ready = _read_line(proc, _timeout or 60)
        ack = json.loads(ready) if ready and ready.strip() else {}
        if not ack.get("ready"):
            proc.kill()
            raise RuntimeError(ack.get("error") or "the drawing worker did not start")
        _worker = (proc, state)
    proc = _worker[0]
    proc.stdin.write(json.dumps(job) + "\n")
    proc.stdin.flush()
    line = _read_line(proc, _timeout)
    if line is None:  # the timeout (a setting): the hidden-line pass is too slow on this drawing
        _stop_worker()
        return {"ok": False, "error": f"the drawing timed out after {_timeout:.0f} s"}
    if not line.strip():
        _stop_worker()
        raise RuntimeError("the drawing worker stopped")
    return json.loads(line)


def _generate_once(snapshot: str, job: dict) -> dict:
    """One drawing in its own process (the fallback when the worker cannot be used)."""
    fd, path = tempfile.mkstemp(prefix="kimbim-job-", suffix=".json")
    os.close(fd)
    Path(path).write_text(json.dumps(job), encoding="utf-8")
    try:
        done = subprocess.run([_python(), G.__file__, snapshot, job["drawing"], path],
            capture_output=True, text=True, encoding="utf-8", timeout=(_timeout or None), env=_child_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"the drawing timed out after {_timeout:.0f} s"}
    finally:
        os.remove(path)
    return json.loads(done.stdout) if done.stdout.strip() else \
        {"ok": False, "error": (done.stderr.strip().splitlines() or ["drawing generation failed"])[-1]}


atexit.register(forget_snapshots)


def _without_hidden(include_json: str, hidden) -> str:
    """The include list minus the elements the purpose hides (D73): they are left out of the hidden-line
    pass, so they don't hide what is behind them."""
    if not hidden:
        return include_json
    gone = set(hidden)
    wanted = json.loads(include_json) if include_json else [p.GlobalId for p in G.drawn_products(B._model)]
    visible = sorted(g for g in wanted if g not in gone)
    # An empty include list means "all" to the worker, so signal "nothing" with an unknown id.
    return json.dumps(visible if visible else ["__kimbim_hidden__"])


def raw_drawing(guid: str, include_json: str = "", hidden=()) -> dict:
    """{ok, svg (unstyled), cached, timing}: the drawing's geometry for the current model state, cached.
    include_json: the GlobalIds of the elements to draw (the visible ones, from the app); empty = all.
    hidden: GlobalIds the purpose hides."""
    d = _drawing(guid)
    if d is None:
        return {"ok": False, "error": "not a drawing"}
    from . import viewfilters

    hidden = set(hidden) | viewfilters.hidden_elements(d)  # W5.9: view filters hide elements
    s = G.settings_of(d)
    hidden |= set((s or {}).get("hidden") or [])  # W16.1: elements hidden in this view only
    detail = (s or {}).get("detail") or ""
    if detail in ("coarse", "medium"):  # W1.8: detail level filters small objects
        base = json.loads(include_json) if include_json else [p.GlobalId for p in G.drawn_products(B._model)]
        allowed = {p.GlobalId for p in G.detail_products(B._model, detail)}
        visible = sorted(set(base) & allowed)
        include_json = json.dumps(visible if visible else ["__kimbim_detail__"])
    if not hidden:
        mesh = _cache.get(guid, {}).get((*_state_key(), "mesh-drawing"))
        if mesh is not None:  # drawn from the meshes: reused here for sheets and size queries
            return {"ok": True, "svg": _drafted(mesh, d), "cached": True}
    include_json = _without_hidden(include_json, hidden)
    from . import settings as S
    plan_symbols = bool(S.current().get("plan_symbols", True))
    view_depth = resolve_view_depth(s.get("storey", ""), s) if s and s.get("kind") in ("plan", "detail") \
        else G.PLAN_DEPTH
    scope = (s.get("scope") or "") if s else ""
    scope_bounds = None
    if scope:  # W5.5: the drawing keeps only what its scope box contains
        from . import scopes

        scope_bounds = scopes.scope_bounds(scope)
        if scope_bounds is None:
            scope = ""
    key = (*_state_key(), include_json or "", plan_symbols, view_depth,
           tuple(s.get("crop") or ()), scope,
           tuple(sorted((s.get("filters") or {}).items())),
           tuple(s.get("hidden") or ()), s.get("detail") or "")  # state, elements, D91, D190, W5.5, W5.9, W16.1, W1.8
    hit = _cache.get(guid, {}).get(key)
    if hit is not None:
        return {"ok": True, "svg": _drafted(hit, d), "cached": True}
    try:
        state = _state_key()
        if _worker is not None and _worker[1] != state:  # free the old snapshot before it is replaced
            _stop_worker()
        snapshot = _snapshot()  # written once per state, shared by every drawing at that state
        include = json.loads(include_json) if include_json else None
        if include == []:  # an empty include list means no restriction, not "draw nothing"
            include = None
        job = {"drawing": guid, "include": include,
               "bounds": ([scope_bounds[:3], scope_bounds[3:]] if scope_bounds else _bounds_json()),
               "plan_symbols": plan_symbols, "view_depth": view_depth, "scope": scope_bounds}
        try:
            result = _worker_generate(snapshot, state, job)
        except Exception:  # the worker could not run: one process, one drawing
            result = _generate_once(snapshot, job)
    except Exception as ex:
        return {"ok": False, "error": f"{type(ex).__name__}: {ex}"}
    if not result.get("ok"):
        return result
    entries = _cache.setdefault(guid, {})
    entries[key] = result["svg"]
    while len(entries) > _CACHE_SIZE:
        entries.pop(next(iter(entries)))
    return {"ok": True, "svg": _drafted(result["svg"], d), "cached": False, "timing": result.get("timing")}


def _drafted(svg: str, drawing) -> str:
    """D84: plans get their level's lines, arcs and fills here, not in the drawing process: the
    fill patterns and line types are project settings, so they are drawn as they are now. D87: and
    their tags, room stamps and symbols (tag styles are settings too); sections their levels.
    W12.1: room colour-scheme fills go behind everything, from the project settings."""
    from . import drafting, drawgen as G, fonts, tags

    s = G.settings_of(drawing)
    if s is not None and s["kind"] in ("plan", "detail"):
        storey = G._storey(drawing, s)
        if storey is not None and not G._is_worksheet(storey):
            to_paper = G.paper_mapping(svg)
            if to_paper is not None:
                fills = G.room_fills(storey, to_paper) + G.area_fills(storey, to_paper)
                legend = G.room_legend(svg)
                area_legend = G.area_legend(svg)
                if fills or legend or area_legend:
                    svg = G._under(svg, "\n".join(
                        fills + ([legend] if legend else []) + ([area_legend] if area_legend else [])))
    svg = tags.add_to_drawing(drafting.add_to_drawing(svg, drawing), drawing)  # D87: tags, symbols, stamps
    s = G.settings_of(drawing)
    crop = (s or {}).get("crop")
    if crop and (s or {}).get("kind") != "detail":  # D190: the hand crop applies to every export too
        svg = G.crop_to(svg, crop)
    return fonts.apply(svg)  # D419: the project's fonts, as they are now


def generate_drawing(guid: str, include_json: str = "", purpose: str = "") -> str:
    """{ok, svg, cached, timing}: the drawing's SVG for the current model state, styled by the current
    purpose (D73: pens, line types, overrides; hidden elements left out), or by `purpose` (D102 snapshots)."""
    from . import graphics, viewfilters

    resolved = graphics.resolve(purpose or None)
    drawing = _drawing(guid)
    style_overrides = viewfilters.overrides(drawing) if drawing is not None else {}
    if style_overrides:
        resolved = dict(resolved)
        elements = dict(resolved.get("elements") or {})
        styles = [dict(style) for style in (resolved.get("styles") or [])]
        fallback = {"cut": {"color": graphics.FALLBACK_PEN["color"],
                            "weight": graphics.FALLBACK_PEN["weight"], "dash": []},
                    "projection": {"color": graphics.FALLBACK_PEN["color"],
                                   "weight": graphics.FALLBACK_PEN["weight"], "dash": []},
                    "fill": None, "surface": None, "transparency": None}
        index = {json.dumps(style, sort_keys=True): i for i, style in enumerate(styles)}
        for element_guid, then in style_overrides.items():
            base_index = elements.get(element_guid)
            base = json.loads(json.dumps(styles[base_index] if base_index is not None else fallback))
            if then.get("halftone"):
                for part in ("cut", "projection"):
                    base[part] = {**base[part], "color": "#9a9a9a",
                                  "weight": max(0.05, float(base[part]["weight"]) * 0.6)}
                if not base.get("fill"):
                    base["fill"] = "#eeeeee"
            if then.get("line_color"):
                base["cut"] = {**base["cut"], "color": then["line_color"]}
                base["projection"] = {**base["projection"], "color": then["line_color"]}
            if then.get("line_weight") is not None:
                weight = float(then["line_weight"])
                base["cut"] = {**base["cut"], "weight": weight}
                base["projection"] = {**base["projection"], "weight": weight}
            if then.get("fill"):
                base["fill"] = then["fill"]
            if "transparency" in then:
                base["transparency"] = float(then["transparency"])
            if "surface" in then:
                base["surface"] = then["surface"]
            key = json.dumps(base, sort_keys=True)
            if key not in index:
                index[key] = len(styles)
                styles.append(base)
            elements[element_guid] = index[key]
        resolved["elements"], resolved["styles"] = elements, styles
    r = raw_drawing(guid, include_json, resolved["hidden"])
    if r.get("ok"):
        # A detail's content is in metres (viewBox) at its own scale: a pen's millimetres are that many
        # metres over the scale (graphics.style_svg divides by `k`).
        s = G.settings_of(_drawing(guid))
        k = 1000.0 / max(1, int(s.get("scale") or G.DETAIL_SCALE)) if s and s["kind"] == "detail" else 1.0
        r["svg"] = graphics.style_svg(r["svg"], resolved, k)
    return B._dump(r)


def _clip_half(poly, a, b, c):
    """The part of a 2D polygon where a*x + b*y + c >= 0 (Sutherland-Hodgman)."""
    out = []
    n = len(poly)
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        dp, dq = a * p[0] + b * p[1] + c, a * q[0] + b * q[1] + c
        if dp >= 0:
            out.append(p)
        if (dp > 0 > dq) or (dp < 0 < dq):
            t = dp / (dp - dq)
            out.append((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t))
    return out


def _layer_pieces(guid, loops, to_world):
    """D96: an element's cut loops split into its layers, [(layer index, polygon)], or None when it is
    not layered (or its layers do not cross this cut). `to_world(x, y)` -> world (x, y, z) in metres;
    loops are in the drawing's 2D coordinates."""
    from . import configure, materials

    try:
        if configure.profile_of(B._model.by_guid(guid)):  # D97: one fill for a complex profile
            return None
        bands = materials.layer_bands(B._model.by_guid(guid))
    except Exception:
        return None
    if bands is None:
        return None
    o, axis = np.asarray(bands["origin"]), np.asarray(bands["axis"])
    # the distance along the layer axis is linear in the drawing's x, y: a*x + b*y + c
    p0, px, py = (np.asarray(to_world(*xy)) for xy in ((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)))
    c = float((p0 - o) @ axis)
    a, b = float((px - p0) @ axis), float((py - p0) @ axis)
    if math.hypot(a, b) < 0.5:  # the layers stack across the drawing's plane: one layer shows
        return None
    pieces = []
    for k in range(len(bands["bounds"]) - 1):
        lo, hi = sorted(bands["bounds"][k:k + 2])
        if hi - lo < 1e-6:
            continue
        for loop in loops:
            poly = _clip_half([tuple(map(float, pt)) for pt in loop], a, b, c - lo)
            poly = _clip_half(poly, -a, -b, hi - c) if len(poly) >= 3 else []
            if len(poly) >= 3:
                pieces.append((k, poly))
    return pieces


def _cut_group(guid, loops, to_paper, to_world, path) -> str:
    """A cut element's SVG group: one filled path per layer for a composite (D96), then its outline."""
    pieces = _layer_pieces(guid, loops, to_world)
    if not pieces:
        body = "".join(path(loop) for loop in loops)
        return f'<g ifc:guid="{guid}">{body}</g>' if body else ""
    layers = "".join(path(poly).replace("<path ", f'<path data-layer="{k}" ', 1) for k, poly in pieces)
    outline = "".join(path(loop).replace("<path ", '<path fill="none" ', 1) for loop in loops)
    return f'<g ifc:guid="{guid}">{layers}{outline}</g>'


def _plan_base_svg(g, scale=G.SCALE, hidden=()) -> str:
    """A plan drawing's base SVG from the app's meshes (no hidden-line pass). `g` is the geometry the
    viewport extracted: cut loops (poché) and projection loops, world x,y. Paper millimetres at the
    drawing scale, north up, with the plane/matrix3 the overlay and drafting expect."""
    scale = 1000.0 / scale  # paper millimetres per metre
    x0, y0, x1, y1 = (float(v) for v in g["bounds"])
    plane = [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
    m3 = [[scale, 0, -x0 * scale], [0, scale, y1 * scale], [0, 0, 1]]

    def to_paper(x, y):
        return scale * (x - x0), scale * (y1 - y)

    def paths(loops) -> str:
        out = []
        for loop in loops:
            pts = [to_paper(px, py) for px, py in loop]
            if len(pts) < 3:
                continue
            d = "M" + " L".join(f"{px:.3f},{py:.3f}" for px, py in pts) + " Z"
            out.append(f'<path d="{d}"/>')
        return "".join(out)

    def one(loop) -> str:
        pts = [to_paper(px, py) for px, py in loop]
        if len(pts) < 3:
            return ""
        return '<path d="M' + " L".join(f"{px:.3f},{py:.3f}" for px, py in pts) + ' Z"/>'

    parts = []
    for e in g["cut"]:  # walls and slabs cut by the plane
        if e["guid"] in hidden:
            continue
        group = _cut_group(e["guid"], e["loops"], to_paper, lambda x, y: (x, y, 0.0), one)
        if group:
            parts.append(group)
    for e in g["proj"]:  # below the cut: their top outline, in projection
        if e["guid"] in hidden:
            continue
        body = paths(e["loops"])
        if body:
            parts.append(f'<g class="projection" ifc:guid="{e["guid"]}">{body}</g>')
    plane_json = json.dumps(plane, separators=(",", ":"))
    m3_json = json.dumps(m3, separators=(",", ":"))
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:ifc="http://www.ifcopenshell.org/ns" '
            'width="1mm" height="1mm" viewBox="0 0 1 1">\n'
            f'<g class="section" ifc:plane="{plane_json}" ifc:matrix3="{m3_json}">\n'
            + "\n".join(parts) + "\n</g>\n</svg>\n")


def generate_plan_drawing(guid: str, geometry_json: str) -> str:
    """{ok, svg, cached}: a plan drawing's SVG built from the meshes the app already has (the cut
    outlines and the projection), instead of IfcOpenShell's hidden-line pass, which is far too slow on
    a detailed storey. The overlay (doors, windows, rooms, annotations, markers), the drafting shapes,
    the tags and the purpose styling are the same as for any drawing."""
    from . import graphics

    d = _drawing(guid)
    if d is None:
        return A._fail("not a drawing")
    s = G.settings_of(d)
    if s is None or s.get("kind") not in ("plan", "detail"):
        return A._fail("not a plan drawing")
    detail = s["kind"] == "detail"
    scale = max(1, int(s.get("scale") or (G.DETAIL_SCALE if detail else G.SCALE)))
    hidden = hidden_by_scale(scale)
    key = (*_state_key(), "plan", scale, tuple(sorted(hidden)), hash(geometry_json),
           tuple(s.get("crop") or ()))
    hit = _cache.get(guid, {}).get(key)
    if hit is None:
        try:
            g = json.loads(geometry_json)
            svg = G.overlay(B._model, d, s, _plan_base_svg(g, scale, hidden), None)
            if detail:  # framed before caching: the cache holds what raw_drawing (sheets) measures
                svg = G.detail_frame(B._model, d, s, svg)
        except Exception as ex:
            return A._fail(f"{type(ex).__name__}: {ex}")
        entries = _cache.setdefault(guid, {})
        entries[key] = svg
        entries[(*_state_key(), "mesh-drawing")] = svg  # reused by raw_drawing for sheets and sizes
        while len(entries) > _CACHE_SIZE:
            entries.pop(next(iter(entries)))
        hit = svg
    if detail:  # content in metres: a pen's millimetres are that many metres over the scale
        svg = graphics.style_svg(_drafted(hit, d), graphics.resolve(), 1000.0 / scale)
    else:
        svg = G.crop(_drafted(hit, d))
        if s.get("crop"):  # D190: the hand crop overrides the automatic tight fit
            svg = G.crop_to(svg, s["crop"])
        svg = graphics.style_svg(svg, graphics.resolve(), 1.0)
    return B._dump({"ok": True, "svg": svg, "cached": False})


def _view_base_svg(g, scale=G.SCALE, hidden=()) -> str:
    """A section/elevation's base SVG from the app's meshes (OCCT polygon hidden-line removal). `g` has
    the visible edges per element (`proj`, in the view plane) and, for a section, the cut loops
    (`cut`), plus the view->world matrix (`view`). Paper millimetres at the drawing scale."""
    k = 1000.0 / scale
    flat = g["view"]  # view -> world, row-major (16 numbers)
    plane = [list(flat[i * 4:(i + 1) * 4]) for i in range(4)]
    xs, ys = [], []
    for e in g["proj"]:
        if e["guid"] in hidden:
            continue
        for x1, y1, x2, y2 in e["lines"]:
            xs += [x1, x2]
            ys += [y1, y2]
    for e in g["cut"]:
        if e["guid"] in hidden:
            continue
        for loop in e["loops"]:
            for x, y in loop:
                xs.append(x)
                ys.append(y)
    vx0 = min(xs) if xs else 0.0
    vy1 = max(ys) if ys else 0.0
    m3 = [[k, 0, -k * vx0], [0, k, k * vy1], [0, 0, 1]]

    def to_paper(x, y):  # view-up (larger y) goes up on the sheet (SVG y grows downward)
        return k * (x - vx0), k * (vy1 - y)

    def path(points, closed):
        pts = [to_paper(x, y) for x, y in points]
        if len(pts) < 2:
            return ""
        d = "M" + " L".join(f"{px:.3f},{py:.3f}" for px, py in pts) + (" Z" if closed else "")
        return f'<path d="{d}"/>'

    parts = []
    for e in g["proj"]:
        if e["guid"] in hidden:
            continue
        body = "".join(path([(x1, y1), (x2, y2)], False) for x1, y1, x2, y2 in e["lines"])
        if body:
            parts.append(f'<g class="projection" ifc:guid="{e["guid"]}">{body}</g>')
    plane = np.asarray(g["view"], dtype=float).reshape(4, 4)
    strips = g.get("strips") or [{"view": plane.reshape(-1).tolist(), "x": 0.0}]
    for e in g["cut"]:
        if e["guid"] in hidden:
            continue
        strip = strips[min(int(e.get("strip", 0)), len(strips) - 1)]
        view = np.asarray(strip["view"], dtype=float).reshape(4, 4)
        shift = float(strip.get("x", 0.0))
        group = _cut_group(e["guid"], e["loops"], to_paper,
                           lambda x, y, v=view, s=shift: tuple((v @ np.array([x - s, y, 0.0, 1.0]))[:3]),
                           lambda loop: path([(x, y) for x, y in loop], True))
        if group:
            parts.append(group)
    plane_json = json.dumps(plane.tolist(), separators=(",", ":"))
    m3_json = json.dumps(m3, separators=(",", ":"))
    return ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:ifc="http://www.ifcopenshell.org/ns" '
            'width="1mm" height="1mm" viewBox="0 0 1 1">\n'
            f'<g class="section" ifc:plane="{plane_json}" ifc:matrix3="{m3_json}">\n'
            + "\n".join(parts) + "\n</g>\n</svg>\n")


def generate_view_drawing(guid: str, geometry_json: str) -> str:
    """{ok, svg, cached}: a section or elevation's SVG built from the app's meshes (OCCT polygon
    hidden-line removal), not IfcOpenShell's slow serializer. The tags (level markers) and the purpose
    styling are the same as for any drawing."""
    from . import graphics

    d = _drawing(guid)
    if d is None:
        return A._fail("not a drawing")
    s = G.settings_of(d)
    if s is None or s.get("kind") not in ("section", "elevation", "3d"):
        return A._fail("not a section, elevation or 3D document")
    scale = max(1, int(s.get("scale") or G.SCALE))
    hidden = hidden_by_scale(scale)
    key = (*_state_key(), "view", scale, tuple(sorted(hidden)), hash(geometry_json),
           tuple(s.get("crop") or ()))
    hit = _cache.get(guid, {}).get(key)
    if hit is None:
        try:
            svg = _view_base_svg(json.loads(geometry_json), scale, hidden)
        except Exception as ex:
            return A._fail(f"{type(ex).__name__}: {ex}")
        entries = _cache.setdefault(guid, {})
        entries[key] = svg
        entries[(*_state_key(), "mesh-drawing")] = svg  # reused by raw_drawing for sheets and sizes
        while len(entries) > _CACHE_SIZE:
            entries.pop(next(iter(entries)))
        hit = svg
    svg = G.crop(_drafted(hit, d))
    if s.get("crop"):  # D190: the hand crop overrides the automatic tight fit
        svg = G.crop_to(svg, s["crop"])
    svg = graphics.style_svg(svg, graphics.resolve(), 1.0)
    return B._dump({"ok": True, "svg": svg, "cached": False})
