# SPDX-License-Identifier: GPL-3.0-or-later
"""Project settings (step 2, D72): values that belong to the project, not the computer. They live in
the `.nic` / project folder and in every version's tree (settings.json), so going back to a version
brings back its settings. Unknown keys are kept, so an older NicBim never drops a newer one's settings.

Same protocol as app_bridge for the bridge functions (strings in, JSON out, never raise).
"""
from __future__ import annotations

import copy
import json
import math
import re

from . import app_bridge as B

_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")

DEFAULTS = {
    "plan_cut_height": 1.2,
    "plan_cut_levels": {},  # D91: per-level overrides of the plan slice (level guid -> metres)
    "view_depth": 0.5,  # D91: how far below a plan's level it still sees (Revit's view range)
    "view_depth_levels": {},  # D91: per-level overrides of the view depth (level guid -> metres)
    "hidden_layers": [],
    "locked_layers": [],
    "drawing_scale": 100,
    "scales": [500, 100, 50, 20],  # D93: the scales a drawing can be placed at; users add more
    "sheet_paper": "A1",
    "length_unit": "m",
    "length_decimals": 2,
    "document_language": "en",  # D400: the headings and totals of the tables on sheets: "en" or "es"
    "area_unit": "m²",  # D92: how areas are shown (project setting)
    "level_reference": "project",  # D92: level dimensions from project zero, the level or sea level
    "north_arrow_style": "circle",  # D92: the plan north arrow's symbol
    "scale_bar_style": "bar",  # D92: the plan scale bar's symbol
    "sea_level": 0.0,  # D92: the project zero's elevation above sea level (m)
    "angle_decimals": 2,   # D92: decimals for angles in annotations
    "radius_decimals": 2,  # D92: decimals for radii and diameters
    "orphan_tags": "delete",  # D92: what a tag whose element is gone does: "delete" or "keep"
    "pen_sets": {},
    "line_types": {},
    "fill_patterns": {},  # D84: the project's fill patterns (empty: the built-ins)
    "element_styles": {},
    "visibility_sets": {},
    "override_sets": {},
    "layer_combinations": {},
    "purposes": {},
    "renovation_filters": {},
    "renovation_styles": {},  # D93: renovation look presets (pen, line, fill, colour) by status
    "renovation_preset": "Uruguay",  # D93: the active renovation-styles preset
    "legend_mode": "auto",  # D91: sheet legends: "auto" (all rules when they fit), "all" or "used"
    "plan_symbols": True,  # D91: plans show library objects' 2D plan symbol (else the 3D body)
    "object_last_used": {},  # D100: per object ref, what a click places: {"version": id} or {"values": {...}}
    "purpose": "",
    "current_pen": 23,
    "sheet_purposes": {},
    "status_for_new": "new",
    "ifc_status_default": "existing",  # D91: the status offered for unmarked elements of an opened IFC
    "schedules": {},  # schedule schemes by id: the project's own and its edited built-ins (D77)
    "room_colors": {"field": "name", "entries": {}, "default": ""},  # W12.1: room fill scheme
    "key_schedules": {},  # W5.4: named keys assigning shared property values
    "scope_boxes": {},  # W5.5: named 3D boxes that scope views
    "view_filters": {},  # W5.9: named filters used by views
    "selection_criteria": {},
    "selection_sets": {},
    "ids_files": {},  # IDS files by name: their XML, kept in the project so it is versioned (D81)
    "clash_sets": {},  # clash detection sets by name (D81)
    "check_rules": {},  # D413: the project's rules by name (rules.py)
    "live_checks": True,  # D413: rules and clash sets are checked after each edit
    "precommit_checks": [],  # M6: [{"check", "mode" ("warn"|"block"), "options"}] run on Save version
    "underlays": [],  # DXF, PDF and image underlays on levels: file, placement, display (D85)
    "sheet_files": [],  # D98: the picture files placed on sheets (so versions and .nic files keep them)
    "texture_files": [],  # D96: the surfaces' texture pictures (likewise)
    "fonts": {},  # D419: role -> font family ("body", "heading", own roles); empty: sans-serif
    "font_files": [],  # D419: the font files kept with the project (likewise)
    "tag_styles": {},  # tag styles by id: the project's own and its edited built-ins (D87)
    "title_block_templates": {},  # reusable title blocks / master layouts by id (D116)
    "keynotes": {},  # the keynote table: code -> {code, text, category}
    "model_view_options": {},  # D138: detail level by drawing scale (empty: the defaults)
    "stair_rules": {},  # building-code limits for stair and ramp warnings (D88; empty: the defaults)
    "check_tolerance": 0.002,   # D92: clash hard tolerance (m)
    "check_clearance": 0.05,    # D92: clash clearance (m)
    "check_ignore_joined": True,  # D92: walls joined to each other do not clash
    "check_partial_duplicates": False,  # D92: also flag elements that only partly overlap
    "imported_walls": "rebuild",  # D92: splitting an imported wall rebuilds it (default) or keeps its shape and cuts it
    "stair_riser": 0.175,  # D92: a new stair's target riser (m)
    "stair_tread": 0.28,  # D92: a new stair's tread when fixed (m)
    "stair_tread_mode": "fixed",  # D92: a new stair's tread is fixed or from 2 risers + tread = 625 mm
    "stair_arrow": "top",  # D92: the plan symbol's arrow: top (default), bottom or both
    "stair_riser_numbers": False,  # D92: number the risers on the plan
    "construction_grid": {"spacing": 1.0, "subdivisions": 4, "angle": 0.0, "origin": [0.0, 0.0]},  # D98
    "work_plane": {"enabled": False, "z": 0.0, "angle": 0.0, "tilt": 0.0, "bearing": 0.0},  # D219
    "work_planes": {},  # W16: named reference planes {id: {name, origin, x, y, normal}}
    "user_origin": [0.0, 0.0],  # D232: where typed absolute x, y are measured from (plan metres)
    "phases": ["Existing", "New Construction"],  # D234: Revit-style phases, in order
    "phase_view": {"phase": "New Construction", "filter": "all"},  # D234: what the views show
    "wall_reference_line": "Outside face",
    "layers_in_3d": True,
    "render_lod": "full",  # W14.3: full or simplified 3D display
    "render_lod_skip": [],  # W14.3: extra IFC classes the simplified display skips
    "member_material_scope": "element",  # D97: a column's or beam's material: its own (Archicad) or its type's (Revit)
    "wall_profiles": {},
    "favourites": {},
    "agent_changes": "option",  # D102: agent edits go to a design option, "direct", or "agent_decides"
    "agent_scripts": False,  # D102: agents may run Python scripts (script.run); only the architect sets it
    "revisions": [],  # D171: revision records {code, date, description}
    "sheet_sets": {},  # D172: named sheet subsets for batch publishing {name: [numbers]}
    "drafting_blocks": {},  # D196: reusable 2D blocks by name {shapes: [{kind, points, extra, pen}]}
    "guide_lines": [],  # D202: permanent construction guide lines {id, x1, y1, x2, y2}
    "cost_rates": {},  # D213, D412: prices by type name {rate, unit, labour, material, equipment}
    "currency": "",  # D400, D412: of the prices, an ISO 4217 code or a sign ("" = not chosen)
    "construction_phases": [],  # D214: 4D phases {id, name, start, end}
    "energy_settings": {"wall_u": 0.25, "roof_u": 0.20, "floor_u": 0.25, "window_u": 1.40,
                        "glazing_transmittance": 0.70, "air_changes": 0.50,
                        "heating_degree_days": 2200.0, "lighting_power_density": 8.0,
                        "occupancy_hours": 2500.0},  # D222: early-stage energy/daylight inputs
    "walkthroughs": {},  # D249: camera paths by name {cameras: [{eye, target, fov}], seconds, fps, smooth, closed, size}
    "visual_scripts": {},  # D223: linear visual scripts by name {steps: [{op, args}]}
    "mep_families": {},  # W6.1: authorable MEP families by kind
    "content_packs": {},  # W13: installed manufacturer content packs by path
    "sketch_solver": "libslvs",  # W1.2: reserved for the constraint solver (libslvs or planegcs)
    "mep_settings": {}, "hvac_settings": {}, "plumbing_settings": {}, "fire_settings": {},  # D242-D247: engineering overrides
    "drainage_settings": {}, "electrical_settings": {}, "structure_settings": {},  # (engsettings.get merges)
    "sun": {},  # D96: the sun for 3D light and shadows (sun.DEFAULT fills it in)  # D97: Archicad's Favourites, by name: {tool, fields {object name: value}, object?}  # D97: complex wall sections by name: [[across, up], ...] metres from the base line  # D96: walls and slabs show each layer on their ends and tops in 3D  # D97: where a new wall's clicked line is (Archicad default)
}
UNITS = {"m": 1.0, "cm": 100.0, "mm": 1000.0, "ft": 1 / 0.3048, "in": 1 / 0.0254}
AREA_UNITS = {"m²": 1.0, "cm²": 10000.0, "mm²": 1000000.0,
              "ft²": 1 / 0.3048 ** 2, "in²": 1 / 0.0254 ** 2}

_current: dict = copy.deepcopy(DEFAULTS)
_saved: dict = copy.deepcopy(DEFAULTS)
kept = False  # set by documents: the settings are saved with the open document (.nic or folder)


def current() -> dict:
    return copy.deepcopy(_current)


def load(data: dict | None, dirty: bool = False) -> None:
    """The open document's settings (defaults filled in). `dirty`: they differ from what is saved."""
    global _current, _saved
    _current = {**copy.deepcopy(DEFAULTS), **copy.deepcopy(data or {})}
    if not dirty:
        _saved = copy.deepcopy(_current)


def mark_saved() -> None:
    global _saved
    _saved = copy.deepcopy(_current)


def restore(data: dict) -> None:
    """Put back a snapshot of `current()` (D92: undo/redo of a settings-only step, e.g. an underlay
    edit). `_saved` is left alone, so the dirty state follows."""
    global _current
    _current = copy.deepcopy(data)


def is_dirty() -> bool:
    return _current != _saved


def to_bytes(d: dict | None = None) -> bytes:
    return (json.dumps(_current if d is None else d, sort_keys=True, indent=1, ensure_ascii=False) + "\n").encode("utf-8")


def from_bytes(b: bytes | None) -> dict:
    try:
        data = json.loads(b) if b else {}
    except ValueError:
        data = {}
    return {**copy.deepcopy(DEFAULTS), **(data if isinstance(data, dict) else {})}


def changed_keys(a: dict, b: dict) -> list[str]:
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def merge(base: dict, ours: dict, theirs: dict) -> tuple[dict, list[str]]:
    """Key by key against the common version: a key changed on one side takes that side; changed
    differently on both, ours wins and the key is reported."""
    merged, conflicts = {}, []
    for k in sorted(set(base) | set(ours) | set(theirs)):
        b, o, t = base.get(k), ours.get(k), theirs.get(k)
        if k == "underlays" and o != t:  # D85: underlay by underlay, so two options can each add one
            from .underlays import merge_entries

            value, clash = merge_entries(b or [], o or [], t or [])
            merged[k] = value
            if clash:
                conflicts.append(k)
            continue
        if o == t or t == b:
            value = o
        elif o == b:
            value = t
        else:
            value = o
            conflicts.append(k)
        if value is not None:
            merged[k] = value
    return merged, conflicts


def _error(key: str, value) -> str | None:
    from .sheets import PAPERS

    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if key == "plan_cut_height" and not (number and 0 < value <= 20):
        return "the plan cut height must be between 0 and 20 m"
    if key == "view_depth" and not (number and 0 <= value <= 20):
        return "the view depth below must be between 0 and 20 m"
    if key == "view_depth_levels" and not (isinstance(value, dict) and all(
            isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 20
            for k, v in value.items())):
        return "the per-level view depths must be numbers between 0 and 20 m"
    if key == "plan_cut_levels" and not (isinstance(value, dict) and all(
            isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= 20
            for k, v in value.items())):
        return "the per-level plan cut heights must be numbers between 0 and 20 m"
    if key == "drawing_scale" and not (isinstance(value, int) and not isinstance(value, bool) and value > 0):
        return "the drawing scale must be a whole number above 0"
    if key == "scales" and not (isinstance(value, list) and value and all(
            isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in value)):
        return "the scales must be a non-empty list of whole numbers above 0"
    if key == "phases" and not (isinstance(value, list) and value and all(isinstance(v, str) and v.strip() for v in value)
                                and len(set(value)) == len(value)):
        return "the phases are a list of different, non-empty names"
    if key == "phase_view" and not (isinstance(value, dict) and isinstance(value.get("phase"), str)
                                    and value.get("filter") in ("all", "complete", "new", "existing")):
        return "the phase view is {phase, filter} with filter all, complete, new or existing"
    if key == "user_origin" and not (isinstance(value, list) and len(value) == 2 and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= 1e7 for v in value)):
        return "the user origin is [x, y] in metres"
    if key == "sheet_paper" and value not in PAPERS:
        return f"unknown paper size {value}"
    if key == "length_unit" and value not in UNITS:
        return f"unknown length unit {value}"
    if key == "document_language" and value not in ("en", "es"):
        return f"unknown document language {value}"
    if key == "currency" and not (isinstance(value, str) and len(value) <= 8):
        return "the currency is a short text"
    if key == "area_unit" and value not in AREA_UNITS:
        return f"unknown area unit {value}"
    if key == "level_reference" and value not in ("project", "level", "sea"):
        return f"unknown level dimension reference {value}"
    if key == "north_arrow_style" and value not in ("circle", "needle", "arrow"):
        return f"unknown north arrow style {value}"
    if key == "scale_bar_style" and value not in ("bar", "line"):
        return f"unknown scale bar style {value}"
    if key == "sea_level" and not (number and -10000 <= value <= 10000):
        return "the sea level must be between -10000 and 10000 m"
    if key in ("angle_decimals", "radius_decimals") and not (isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 4):
        return f"{key} must be between 0 and 4"
    if key == "agent_changes" and value not in ("option", "direct", "agent_decides"):
        return f"unknown agent changes choice {value}"
    if key == "agent_scripts" and not isinstance(value, bool):
        return "agent_scripts must be true or false"
    if key == "orphan_tags" and value not in ("delete", "keep"):
        return f"unknown orphan tag choice {value}"
    if key == "length_decimals" and not (isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 4):
        return "decimals must be between 0 and 4"
    if key in ("hidden_layers", "locked_layers") and not (isinstance(value, list) and all(isinstance(x, str) for x in value)):
        return f"{key} must be a list of layer names"
    if key == "status_for_new" and value not in ("existing", "demolish", "new", "temporary", "auxiliary"):
        return f"unknown renovation status {value}"
    if key == "ifc_status_default" and value not in ("existing", "demolish", "leave"):
        return f"unknown default for unmarked elements {value}"
    if key == "renovation_preset" and not isinstance(value, str):
        return "the renovation style preset is a name"
    if key == "legend_mode" and value not in ("auto", "all", "used"):
        return f"unknown legend mode {value}"
    if key == "plan_symbols" and not isinstance(value, bool):
        return "plan symbols is true or false"
    if key == "object_last_used" and not (isinstance(value, dict) and all(
            isinstance(k, str) and isinstance(v, dict) for k, v in value.items())):
        return "the last used objects are a table by object of {version} or {values}"
    if key == "schedules":  # schedule schemes by id (D77)
        from .schedules import table_error

        return table_error(value)
    if key == "tag_styles":  # D87
        from .tags import table_error as tag_table_error

        return tag_table_error(value)
    if key == "model_view_options":
        from . import drawings

        return drawings.view_options_error(value)
    if key in ("selection_criteria", "selection_sets"):
        from . import queries

        return queries.validate(key, value)
    if key == "underlays":
        from . import underlays

        return underlays.validate(value)
    if key in ("sheet_files", "texture_files") and not (isinstance(value, list) and all(isinstance(v, str) for v in value)):
        return f"{key} is a list of file names"
    if key == "fonts":
        from . import fonts

        return fonts.validate_roles(value)
    if key == "font_files":
        from . import fonts

        return fonts.validate_files(value)
    if key == "stair_rules":
        from . import stairs

        return stairs.validate_rules(value)
    if key in ("check_tolerance", "check_clearance") and not (number and 0 <= value <= 10):
        return f"{key} must be between 0 and 10 m"
    if key == "check_ignore_joined" and not isinstance(value, bool):
        return "check_ignore_joined must be true or false"
    if key == "check_partial_duplicates" and not isinstance(value, bool):
        return "check_partial_duplicates must be true or false"
    if key == "imported_walls" and value not in ("rebuild", "keep"):
        return f"unknown imported wall choice {value}"
    if key == "stair_riser" and not (number and 0.05 <= value <= 0.5):
        return "the stair riser target must be between 0.05 and 0.5 m"
    if key == "stair_tread" and not (number and 0.05 <= value <= 1.0):
        return "the stair tread must be between 0.05 and 1.0 m"
    if key == "stair_tread_mode" and value not in ("fixed", "blondel"):
        return f"unknown stair tread mode {value}"
    if key == "stair_arrow" and value not in ("top", "bottom", "both"):
        return f"unknown stair arrow position {value}"
    if key == "stair_riser_numbers" and not isinstance(value, bool):
        return "stair_riser_numbers must be true or false"
    if key == "construction_grid":
        g = value if isinstance(value, dict) else {}

        def num(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool)

        if not (num(g.get("spacing")) and 0.001 <= g["spacing"] <= 10000):
            return "the grid spacing must be between 0.001 and 10000 m"
        if not (isinstance(g.get("subdivisions"), int) and not isinstance(g.get("subdivisions"), bool)
                and 1 <= g["subdivisions"] <= 100):
            return "the grid subdivisions must be 1-100"
        if not num(g.get("angle")):
            return "the grid angle is a number of degrees"
        o = g.get("origin")
        if not (isinstance(o, list) and len(o) == 2 and all(num(v) for v in o)):
            return "the grid origin is [x, y]"
    if key == "work_plane":  # D219: free work plane, plan rotation and an arbitrary tilt
        if not isinstance(value, dict):
            return "the work plane is a table: enabled, z, angle, tilt, bearing"
        for name, lo, hi in (("z", -1000.0, 1000.0), ("angle", -360.0, 360.0),
                             ("tilt", 0.0, 85.0), ("bearing", 0.0, 360.0)):
            v = value.get(name, 0.0)
            if not (isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi):
                return f"the work plane's {name} must be between {lo:g} and {hi:g}"
    if key == "work_planes":  # W16: named reference planes
        if not isinstance(value, dict):
            return "named work planes must map ids to planes"
        for pid, plane in value.items():
            if not (isinstance(pid, str) and pid) or not isinstance(plane, dict):
                return "a named work plane needs an id and an object"
            if not isinstance(plane.get("name"), str) or not plane["name"].strip():
                return f"named work plane {pid} needs a name"
            for field in ("origin", "x", "y", "normal"):
                vector = plane.get(field)
                if not (isinstance(vector, list) and len(vector) == 3 and all(
                        isinstance(v, (int, float)) and not isinstance(v, bool) for v in vector)):
                    return f"named work plane {pid}: {field} must be [x, y, z]"
    if key == "view_filters":  # W5.9: named filters used by views
        if not isinstance(value, dict):
            return "view filters are a table by id"
        for fid, flt in value.items():
            if not isinstance(fid, str) or not fid:
                return "a view filter needs an id"
            if not isinstance(flt, dict) or not isinstance(flt.get("name"), str) or not flt["name"].strip():
                return f"view filter {fid} needs a name"
            rules = flt.get("rules", [])
            if not isinstance(rules, list):
                return f"view filter {fid}: rules must be a list"
            for rule in rules:
                if not isinstance(rule, dict) or not isinstance(rule.get("when"), dict) \
                        or not isinstance(rule.get("then"), dict):
                    return f"view filter {fid}: each rule needs when and then objects"
        return None
    if key == "scope_boxes":  # W5.5: named 3D boxes that scope views
        if not isinstance(value, dict):
            return "scope boxes are a table by id"
        for bid, box in value.items():
            if not isinstance(bid, str) or not bid:
                return "a scope box needs an id"
            if not isinstance(box, dict) or not isinstance(box.get("name"), str) or not box["name"].strip():
                return f"scope box {bid} needs a name"
            for field in ("min", "max"):
                vector = box.get(field)
                if not (isinstance(vector, list) and len(vector) == 3 and all(
                        isinstance(v, (int, float)) and not isinstance(v, bool) for v in vector)):
                    return f"scope box {bid}: {field} must be [x, y, z]"
            if any(float(box["min"][i]) >= float(box["max"][i]) for i in range(3)):
                return f"scope box {bid}: min must be below max"
    if key == "global_parameters":  # W1.3: named numeric values for object formulas
        if not isinstance(value, dict):
            return "global parameters are a table by name"
        from . import globalparams

        for name, number in value.items():
            if not isinstance(name, str) or not globalparams._NAME.match(name) \
                    or name.lower() in globalparams._RESERVED:
                return f"the global parameter {name!r} needs a letter-led name"
            if not isinstance(number, (int, float)) or isinstance(number, bool) or not math.isfinite(number):
                return f"global parameter {name}: value must be a finite number"
        return None
    if key == "shared_parameters":  # W1.3: named project parameter definitions
        if not isinstance(value, dict):
            return "shared parameters are a table by id"
        from . import sharedparams

        for pid, entry in value.items():
            if not isinstance(pid, str) or not pid.strip() or not isinstance(entry, dict):
                return "each shared parameter needs an id and a table"
            if (error := sharedparams._valid(entry)) is not None:
                return f"shared parameter {pid}: {error}"
        return None
    if key == "key_schedules":  # W5.4: named keys assigning shared property values
        if not isinstance(value, dict):
            return "key schedules are a table by id"
        for sid, schedule in value.items():
            if not isinstance(sid, str) or not sid:
                return "a key schedule needs an id"
            if not isinstance(schedule, dict) or not isinstance(schedule.get("name"), str) \
                    or not schedule["name"].strip():
                return f"key schedule {sid} needs a name"
            keys = schedule.get("keys", {})
            if not isinstance(keys, dict):
                return f"key schedule {sid}: keys must be a table"
            for key, values in keys.items():
                if not isinstance(key, str) or not key.strip() or not isinstance(values, dict):
                    return f"key schedule {sid}: each key needs a name and a table of psets"
                for pset, props in values.items():
                    if not isinstance(pset, str) or not isinstance(props, dict):
                        return f"key schedule {sid}: {key} needs pset tables"
        return None
    if key == "room_colors":  # W12.1: room fill scheme by name, number or long name
        if not isinstance(value, dict):
            return "room colours are a table: field, entries, default"
        if value.get("field", "name") not in ("name", "number", "longname"):
            return "the room colour field is name, number or longname"
        entries = value.get("entries", {})
        if not isinstance(entries, dict):
            return "room colour entries map room values to colours"
        for name, colour in entries.items():
            if not isinstance(name, str):
                return "room colour values must be text"
            if not (isinstance(colour, str) and _HEX_COLOUR.match(colour)):
                return f"the room colour for {name} must be #rrggbb"
        if value.get("default") and not (isinstance(value["default"], str) and _HEX_COLOUR.match(value["default"])):
            return "the default room colour must be #rrggbb"
        if "legend" in value and not isinstance(value["legend"], bool):
            return "the room colour legend flag must be true or false"
        if "legend_title" in value and not isinstance(value["legend_title"], str):
            return "the room colour legend title must be text"
    if key == "area_colors":  # W12.2: area fill scheme by scheme or name
        if not isinstance(value, dict):
            return "area colours are a table: by, entries, default"
        if value.get("by", "scheme") not in ("scheme", "name"):
            return "the area colour field is scheme or name"
        entries = value.get("entries", {})
        if not isinstance(entries, dict):
            return "area colour entries map area values to colours"
        for name, colour in entries.items():
            if not isinstance(name, str):
                return "area colour values must be text"
            if not (isinstance(colour, str) and _HEX_COLOUR.match(colour)):
                return f"the area colour for {name} must be #rrggbb"
        if value.get("default") and not (isinstance(value["default"], str) and _HEX_COLOUR.match(value["default"])):
            return "the default area colour must be #rrggbb"
        if "legend" in value and not isinstance(value["legend"], bool):
            return "the area colour legend flag must be true or false"
        if "legend_title" in value and not isinstance(value["legend_title"], str):
            return "the area colour legend title must be text"
    if key in ("mep_settings", "hvac_settings", "plumbing_settings", "fire_settings", "drainage_settings",
               "electrical_settings", "structure_settings"):  # D242-D247
        from . import engsettings

        return engsettings.validate(key, value)
    if key == "energy_settings":  # D222
        if not isinstance(value, dict):
            return "the energy settings are a table of U-values and use figures"
        ranges = {"wall_u": (0.0, 5.0), "roof_u": (0.0, 5.0), "floor_u": (0.0, 5.0),
                  "window_u": (0.0, 5.0), "glazing_transmittance": (0.0, 1.0),
                  "air_changes": (0.0, 20.0), "heating_degree_days": (0.0, 10000.0),
                  "lighting_power_density": (0.0, 50.0), "occupancy_hours": (0.0, 8760.0)}
        for name, (lo, hi) in ranges.items():
            v = value.get(name, 0.0)
            if not (isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi):
                return f"the energy setting {name} must be between {lo:g} and {hi:g}"
    if key == "visual_scripts":  # D223
        if not isinstance(value, dict):
            return "the visual scripts are a table by name"
        for name, steps in value.items():
            if not isinstance(name, str) or not name.strip():
                return "a visual script needs a name"
            if not isinstance(steps, list) or not steps:
                return f"the visual script {name!r} needs at least one step"
            for step in steps:
                if not isinstance(step, dict) or not isinstance(step.get("op"), str):
                    return f"the visual script {name!r} has a step without an op"
                if step.get("args") is not None and not isinstance(step.get("args"), dict):
                    return f"the visual script {name!r} has a step whose args is not a table"
    if key == "mep_families":  # W6.1
        if not isinstance(value, dict):
            return "the MEP families are a table by kind"
        from . import mep

        for kind, entry in value.items():
            if not isinstance(kind, str) or not kind or kind != kind.lower() \
                    or not kind[0].isalpha() or not kind.replace("_", "").isalnum():
                return "an MEP family kind is lower-case letters, digits and _"
            if kind in mep.CATALOGUE:
                return f"{kind} is a built-in MEP family"
            if not isinstance(entry, dict):
                return f"MEP family {kind}: an object"
            for field in ("label", "cls", "predefined", "role", "z", "size", "ports", "design"):
                if field not in entry:
                    return f"MEP family {kind}: {field} is required"
            if not isinstance(entry["label"], str) or not entry["label"].strip():
                return f"MEP family {kind}: label must be text"
            if entry["cls"] not in mep.FAMILY_CLASSES:
                return f"MEP family {kind}: unknown IFC class"
            if entry["role"] not in mep.FAMILY_ROLES:
                return f"MEP family {kind}: role is {', '.join(mep.FAMILY_ROLES)}"
            if not isinstance(entry["predefined"], str) or not entry["predefined"].strip():
                return f"MEP family {kind}: predefined type must be text"
            try:
                z = float(entry["z"])
                size = [float(v) for v in entry["size"]]
            except (TypeError, ValueError):
                return f"MEP family {kind}: z and size are numbers"
            if not 0.0 <= z <= 100.0:
                return f"MEP family {kind}: z must be 0 to 100 m"
            if len(size) != 3 or any(not 0.001 <= v <= 20.0 for v in size):
                return f"MEP family {kind}: size is three values from 1 mm to 20 m"
            if not isinstance(entry["ports"], list):
                return f"MEP family {kind}: ports is a list"
            for index, port in enumerate(entry["ports"]):
                if not isinstance(port, dict):
                    return f"MEP family {kind}: port {index + 1} is an object"
                if port.get("system") not in mep.SYSTEM_KINDS:
                    return f"MEP family {kind}: port {index + 1} has an unknown system"
                offset = port.get("offset")
                if not isinstance(offset, (list, tuple)) or len(offset) != 3:
                    return f"MEP family {kind}: port {index + 1} offset is [x, y, z]"
                try:
                    [float(v) for v in offset]
                except (TypeError, ValueError):
                    return f"MEP family {kind}: port {index + 1} offset is [x, y, z]"
                if port.get("direction", "SINK") not in ("SINK", "SOURCE"):
                    return f"MEP family {kind}: port {index + 1} direction is SINK or SOURCE"
            if not isinstance(entry["design"], dict) or any(
                    not isinstance(v, (int, float, str)) or isinstance(v, bool)
                    for v in entry["design"].values()):
                return f"MEP family {kind}: design values are numbers or text"
        return None
    if key == "content_packs":  # W13
        if not isinstance(value, dict):
            return "content packs are a table by path"
        for path, entry in value.items():
            if not isinstance(path, str) or not path.strip():
                return "a content pack needs a path"
            if not isinstance(entry, dict):
                return f"content pack {path}: an object"
            for field in ("manufacturer", "product", "version", "licence"):
                if not isinstance(entry.get(field), str) or not entry[field].strip():
                    return f"content pack {path}: {field} is required"
            if "source" in entry and not isinstance(entry["source"], str):
                return f"content pack {path}: source must be text"
            ids = entry.get("ids")
            if not isinstance(ids, list) or any(not isinstance(i, str) for i in ids):
                return f"content pack {path}: ids is a list of object ids"
        return None
    if key == "sketch_solver":  # W1.2
        if value not in ("libslvs", "planegcs"):
            return "the sketch solver is libslvs or planegcs"
        return None
    if key == "custom_nodes":  # W11.3
        if not isinstance(value, dict):
            return "custom nodes are a table by name"
        from . import visual

        for name, entry in value.items():
            if not isinstance(name, str) or not name.strip():
                return "a custom node needs a name"
            if not isinstance(entry, dict) or not isinstance(entry.get("graph"), dict):
                return f"custom node {name!r} needs a graph"
            if not isinstance(entry.get("version", "1.0"), str):
                return f"custom node {name!r}: version must be text"
            if not isinstance(entry.get("description", ""), str):
                return f"custom node {name!r}: description must be text"
            parsed = json.loads(visual.graph_to_steps(json.dumps(entry["graph"])))
            if not parsed.get("ok"):
                return f"custom node {name!r}: {parsed.get('error')}"
        return None
    if key == "walkthroughs":  # D249
        from . import walkthrough

        return walkthrough.settings_error(value)
    if key == "sun":
        from . import sun

        return sun.error(value)
    if key == "drafting_blocks":  # D196
        if not isinstance(value, dict):
            return "2D blocks are a table by name"
        for name, block in value.items():
            if not (isinstance(name, str) and name.strip() and isinstance(block, dict)):
                return "2D blocks are a table by name"
            shapes = block.get("shapes")
            if not (isinstance(shapes, list) and shapes):
                return f"the 2D block {name} holds at least one shape"
            for s in shapes:
                if not (isinstance(s, dict) and isinstance(s.get("kind"), str)
                        and isinstance(s.get("points"), list) and len(s["points"]) >= 2):
                    return f"a shape of the 2D block {name} needs a kind and points"
    if key == "guide_lines":  # D202
        if not isinstance(value, list):
            return "guide lines are a list"
        for g in value:
            if not (isinstance(g, dict) and isinstance(g.get("id"), str) and g["id"]
                    and all(isinstance(g.get(k), (int, float)) and not isinstance(g.get(k), bool)
                            for k in ("x1", "y1", "x2", "y2"))):
                return "a guide line needs an id and two points"
    if key == "cost_rates":  # D213
        if not isinstance(value, dict):
            return "cost rates are a table by type name"
        for name, entry in value.items():
            if not (isinstance(name, str) and name.strip() and isinstance(entry, dict)
                    and isinstance(entry.get("rate"), (int, float)) and not isinstance(entry.get("rate"), bool)
                    and entry["rate"] >= 0 and entry.get("unit") in ("m3", "m2", "m", "pcs")):
                return "a cost rate needs a type name, a non-negative rate and a unit"
            for part in ("labour", "material", "equipment"):  # D412
                v = entry.get(part, 0)
                if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                    return f"the {part} of a cost rate is a non-negative number"
    if key == "construction_phases":  # D214
        import datetime as _dt

        if not isinstance(value, list):
            return "construction phases are a list"
        seen = set()
        for phase in value:
            if not (isinstance(phase, dict) and isinstance(phase.get("id"), str) and phase["id"]
                    and phase["id"] not in seen and isinstance(phase.get("name"), str) and phase["name"].strip()):
                return "every phase needs a unique id and a name"
            seen.add(phase["id"])
            try:
                start = _dt.date.fromisoformat(str(phase.get("start")))
                end = _dt.date.fromisoformat(str(phase.get("end")))
            except ValueError:
                return "phase dates are YYYY-MM-DD"
            if end < start:
                return "a phase ends before it starts"
    if key == "favourites":
        if not isinstance(value, dict) or not all(
                isinstance(k, str) and k.strip() and isinstance(v, dict) and isinstance(v.get("tool"), str)
                and isinstance(v.get("fields", {}), dict) for k, v in value.items()):
            return "favourites are a table by name of {tool, fields}"
        return None
    if key == "wall_profiles":
        from . import configure

        return configure.profiles_error(value)
    if key == "member_material_scope" and value not in ("element", "type"):
        return "member_material_scope must be element or type"
    if key == "layers_in_3d" and not isinstance(value, bool):
        return "layers_in_3d must be true or false"
    if key == "render_lod" and value not in ("full", "simplified"):
        return "render_lod must be full or simplified"
    if key == "render_lod_skip":
        if not isinstance(value, list) or not all(
                isinstance(v, str) and v.startswith("Ifc") for v in value):
            return "render_lod_skip must be a list of IFC classes"
    if key == "wall_reference_line":
        from . import configure

        if value not in configure.REFERENCES:
            return f"unknown wall reference line {value}"
    if key == "check_rules":  # D413
        from . import rules

        return rules.validate(value)
    if key == "live_checks" and not isinstance(value, bool):
        return "live_checks must be true or false"
    if key in ("ids_files", "clash_sets", "precommit_checks"):
        from . import checks

        return checks.validate(key, value)
    from . import graphics

    if key in graphics.TABLES or key in ("purpose", "current_pen", "sheet_purposes"):
        return graphics.validate(key, value)
    return None


def format_length(metres: float, unit: bool = True, decimals: int | None = None) -> str:
    u = _current.get("length_unit", "m")
    d = int(_current.get("length_decimals", 2)) if decimals is None else int(decimals)
    text = f"{metres * UNITS.get(u, 1.0):.{d}f}"
    return f"{text} {u}" if unit else text


def format_area(square_metres: float, unit: bool = True) -> str:
    """An area in the project's area unit (D92), like format_length for lengths."""
    u = _current.get("area_unit", "m²")
    text = f"{square_metres * AREA_UNITS.get(u, 1.0):.{int(_current.get('length_decimals', 2))}f}"
    return f"{text} {u}" if unit else text


# ---------------------------------------------------------------- bridge

def project_settings() -> str:
    from .documents import state_fields

    return B._dump({"ok": True, "settings": current(), "defaults": copy.deepcopy(DEFAULTS),
                    "kept": state_fields()["kept"]})


def set_project_settings(changes_json: str) -> str:
    global _current
    try:
        changes = json.loads(changes_json)
    except ValueError as ex:
        return B._dump({"ok": False, "error": f"bad input: {ex}"})
    if not isinstance(changes, dict):
        return B._dump({"ok": False, "error": "bad input: expected an object"})
    for k, v in changes.items():
        if (err := _error(k, v)) is not None:
            return B._dump({"ok": False, "error": err})
    _current = {**_current, **copy.deepcopy(changes)}
    if {"stair_arrow", "stair_riser_numbers"} & set(changes):  # D92: stairs keep their plan data current
        from . import stairs

        stairs.refresh_plan_settings()
    return B._dump({"ok": True, "settings": current(), "dirty": B._dirty()})


def load_settings_file(path: str) -> str:
    """D102: a project's settings.json put in place for the open model, as opening its project does
    (the snapshot server renders with the project's purposes, pens and materials)."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as ex:
        return B._dump({"ok": False, "error": f"cannot read {path}: {ex}"})
    load(from_bytes(data))
    return B._dump({"ok": True, "settings": current()})


def work_plane() -> str:
    """The free work plane: a user height, plan rotation and arbitrary tilt/bearing independent of
    the active level."""
    value = current().get("work_plane") or DEFAULTS["work_plane"]
    return B._dump({"ok": True, "enabled": bool(value.get("enabled")),
                    "z": float(value.get("z", 0.0)), "angle": float(value.get("angle", 0.0)),
                    "tilt": float(value.get("tilt", 0.0)), "bearing": float(value.get("bearing", 0.0))})


def set_work_plane(z, enabled="true", angle="0", tilt="0", bearing="0") -> str:
    try:
        height = float(z)
        rotation = float(angle)
        slope = float(tilt)
        direction = float(bearing)
    except (TypeError, ValueError) as ex:
        return B._dump({"ok": False, "error": f"bad height, angle, tilt or bearing: {ex}"})
    on = str(enabled).strip().lower() in ("1", "true", "yes", "on")
    result = json.loads(set_project_settings(json.dumps(
        {"work_plane": {"enabled": on, "z": height, "angle": rotation, "tilt": slope, "bearing": direction}})))
    return B._dump({**result, "enabled": on, "z": height, "angle": rotation, "tilt": slope, "bearing": direction})
