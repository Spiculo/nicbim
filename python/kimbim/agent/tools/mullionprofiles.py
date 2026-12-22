# SPDX-License-Identifier: GPL-3.0-or-later
"""Mullion profile family tools (W8.2)."""
from __future__ import annotations

from ... import mullionprofiles as MP
from ..catalogue import bridge, tool
from .common import lengths


@tool("curtain.mullion_family", {"required": ["wall"], "properties": {
    "wall": {"type": "string", "description": "Curtain wall GlobalId."},
    "family": {"type": "string", "enum": ["rectangle", "circle", "L", "T", "I"]},
    "thickness": {"type": ["number", "string"],
                  "description": "Profile wall thickness (default 10 mm)."}}}, writes=True)
def curtain_mullion_family(session, wall, family="L", thickness="10mm"):
    """Change every mullion of a curtain wall to rectangle, circle, L, T or I. One undo step."""
    return bridge(MP.set_mullion_family, wall, family, lengths(session, thickness)[0])


@tool("curtain.mullion_family_info", {"required": ["wall"], "properties": {
    "wall": {"type": "string", "description": "Curtain wall GlobalId."}}})
def curtain_mullion_family_info(session, wall):
    """The mullion family and profile wall thickness of a curtain wall."""
    return bridge(MP.mullion_family, wall)
