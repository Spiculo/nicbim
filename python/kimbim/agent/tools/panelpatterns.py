# SPDX-License-Identifier: GPL-3.0-or-later
"""Curtain-wall panel pattern tools (W8.1)."""
from __future__ import annotations

import json

from ... import panelpatterns as PP
from ..catalogue import bridge, tool


@tool("curtain.pattern", {"required": ["wall"], "properties": {
    "wall": {"type": "string", "description": "Curtain wall GlobalId."},
    "pattern": {"type": "string", "enum": ["checker", "bands", "solid", "glass"]},
    "options": {"type": "object", "additionalProperties": {},
                "description": "bands: every, kind, thickness; solid: thickness."}}}, writes=True)
def curtain_pattern(session, wall, pattern="checker", options=None):
    """Apply a repeating panel pattern to a curtain wall. One undo step."""
    return bridge(PP.apply_panel_pattern, wall, pattern, json.dumps(options or {}))


@tool("curtain.patterns", {})
def curtain_patterns(session):
    """The available panel patterns and their options."""
    return bridge(PP.panel_patterns)
