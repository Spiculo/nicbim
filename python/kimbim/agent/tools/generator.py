# SPDX-License-Identifier: GPL-3.0-or-later
"""Building generator tools (D415): the agent fills in the brief; the plans are calculated, not drawn by it."""
from __future__ import annotations

import json

from ... import generator as G
from ...floorplans import SIDES
from ..catalogue import bridge, tool

_NUMBER = {"type": "number", "minimum": 0}
_BRIEF = {
    "kind": {"type": "string", "enum": list(G.KINDS)},
    "storeys": {"type": "integer", "minimum": 1, "maximum": 10, "description": "A house has 1 to 3."},
    "rooms": {"type": "array", "description": "The rooms of one dwelling, one of them the living room; without corridors and stairs.",
              "items": {"type": "object", "required": ["name", "area"], "properties": {
                  "name": {"type": "string"}, "area": {"type": "number", "description": "m²"},
                  "count": {"type": "integer", "minimum": 1},
                  "kind": {"type": "string", "enum": list(SIDES), "description": "Default: from the name."}}}},
    "per_floor": {"type": "integer", "minimum": 1, "maximum": 2, "description": "Dwellings per floor of apartments (default 2)."},
    "plot": {"oneOf": [{"type": "object", "properties": {"width": _NUMBER, "depth": _NUMBER}}, {"type": "array", "items": {"type": "array"}}],
             "description": "In metres: {width, depth}, or points [[x, y], ...]. Default: the site's boundary."},
    "front": {"type": "integer", "minimum": 0, "description": "The street side: the plot's side that starts at this point (from 0, counter-clockwise)."},
    **{f"setback_{k}": {**_NUMBER, "description": "m"} for k in ("front", "side", "back")},
    "window_distance": {**_NUMBER, "description": "m: windows only on sides this far from the boundary, and to the street."},
    "max_height": {**_NUMBER, "description": "m"}, "max_coverage": {**_NUMBER, "description": "% of the plot"},
    "max_floor_ratio": {**_NUMBER, "description": "Floor area, % of the plot"},
    "floor_height": {**_NUMBER, "description": "m, level to level (default 3)"}, "corridor": {**_NUMBER, "description": "Width, m (default 1)"},
    "window_share": {**_NUMBER, "description": "Window area, % of the room (default 12)"},
    "roof": {"type": "string", "enum": list(G.ROOFS)}, "pitch": {**_NUMBER, "description": "Degrees"},
    "outer_type": {"type": "string", "description": "Wall type, name or GlobalId."}, "inner_type": {"type": "string"},
    "slab_type": {"type": "string"}, "level": {"type": "string", "description": "GlobalId of the ground floor's level."},
    "names": {"type": "object", "description": "Names for what the rooms do not have: corridor, landing, level, roof."},
    "count": {"type": "integer", "minimum": 1, "maximum": G.MAX_OPTIONS, "description": "Options to make (default 6)."},
}


@tool("generator.limits", {})
def generator_limits(session):
    """What a building generated here must follow: the plot of the site and the limits of the project's rules, with the
    defaults of a brief and the wall and slab types."""
    r = bridge(G.building_defaults)
    return {k: r[k] for k in ("plot", "limits", "defaults", "wall_types", "slab_types")}


@tool("generator.options", {"required": ["rooms"], "properties": _BRIEF})
def generator_options(session, **brief):
    """Make options for a house or a small apartment building from a room list and the plot: size, room areas, coverage,
    height, cost and rule issues of each. The model is not changed. Show them to the user before generator.create."""
    r = bridge(G.generate_buildings, json.dumps(brief))
    return {"rules": r["rules"], "options": [
        {**{k: v for k, v in o.items() if k not in ("floors", "outline", "issues")}, "issues": o["issues"][:20],
         "floors": [[{k: room[k] for k in ("name", "area", "asked", "unit")} for room in f["rooms"]] for f in o["floors"]]}
        for o in r["options"]]}


@tool("generator.create", {"required": ["rooms", "option"], "properties": {
    **_BRIEF, "option": {"type": "integer", "minimum": 0, "description": "The id generator.options gave, with the same brief."}}}, writes=True)
def generator_create(session, option, **brief):
    """Build an option as normal, editable elements in one undo step: walls, slabs, stairs, rooms, doors, windows, a roof."""
    return {"created": bridge(G.create_building, json.dumps(brief), option)["changed"]}
