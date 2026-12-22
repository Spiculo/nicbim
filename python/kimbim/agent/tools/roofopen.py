# SPDX-License-Identifier: GPL-3.0-or-later
"""Roof opening tools (W8.4)."""
from __future__ import annotations

import json

from ... import roofopen as RO
from ..catalogue import bridge, tool
from .common import point

_POINT = {"type": "array", "items": {"type": ["number", "string"]},
          "description": "[x, y] in project units or strings with units."}


@tool("roof.opening", {"required": ["roof", "points"], "properties": {
    "roof": {"type": "string", "description": "Roof GlobalId."},
    "points": {"type": "array", "minItems": 3, "items": _POINT,
               "description": "Closed opening outline [x, y]."},
    "name": {"type": "string"}}}, writes=True)
def roof_opening(session, roof, points, name="Roof opening"):
    """A polygonal opening cut through a roof. One undo step."""
    outline = [list(point(session, p, "points")) for p in points]
    return bridge(RO.create_roof_opening, roof, json.dumps(outline), name)


@tool("roof.openings", {"properties": {"roof": {"type": "string", "description": "Only this roof."}}})
def roof_openings(session, roof=""):
    """Every roof opening, or the openings of one roof."""
    return bridge(RO.roof_openings, roof)


@tool("roof.delete_opening", {"required": ["opening"], "properties": {
    "opening": {"type": "string", "description": "Opening GlobalId."}}}, writes=True)
def roof_delete_opening(session, opening):
    """Remove a roof opening. One undo step."""
    return bridge(RO.delete_roof_opening, opening)
