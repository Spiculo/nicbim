# SPDX-License-Identifier: GPL-3.0-or-later
"""Curtain-corner tools (W8.2)."""
from __future__ import annotations

from ... import mullions as MU
from ..catalogue import bridge, tool
from .common import lengths


@tool("curtain.corner", {"required": ["wall_a", "wall_b"], "properties": {
    "wall_a": {"type": "string", "description": "First curtain wall GlobalId."},
    "wall_b": {"type": "string", "description": "Second curtain wall GlobalId."},
    "size": {"type": ["number", "string"], "description": "Post size (default 8 cm)."},
    "material": {"type": "string"}}}, writes=True)
def curtain_corner(session, wall_a, wall_b, size="8cm", material=""):
    """A square corner post where two curtain walls share an end. One undo step."""
    return bridge(MU.create_corner, wall_a, wall_b, lengths(session, size)[0], material)


@tool("curtain.corners", {"properties": {
    "wall": {"type": "string", "description": "Only corners that touch this wall."}}})
def curtain_corners(session, wall=""):
    """Every curtain corner, or the corners that touch one wall."""
    return bridge(MU.curtain_corners, wall)


@tool("curtain.delete_corner", {"required": ["corner"], "properties": {
    "corner": {"type": "string", "description": "Corner post GlobalId."}}}, writes=True)
def curtain_delete_corner(session, corner):
    """Remove a curtain corner. One undo step."""
    return bridge(MU.delete_corner, corner)


@tool("curtain.mitre", {"required": ["wall_a", "wall_b"], "properties": {
    "wall_a": {"type": "string", "description": "First curtain wall GlobalId."},
    "wall_b": {"type": "string", "description": "Second curtain wall GlobalId."},
    "size": {"type": ["number", "string"], "description": "Mitre plate size (default 8 cm)."},
    "thickness": {"type": ["number", "string"], "description": "Plate thickness (default 2 cm)."},
    "material": {"type": "string"}}}, writes=True)
def curtain_mitre(session, wall_a, wall_b, size="8cm", thickness="2cm", material=""):
    """A diagonal mitre plate where two curtain walls share a corner. One undo step."""
    return bridge(MU.create_mitre, wall_a, wall_b, lengths(session, size)[0],
                  lengths(session, thickness)[0], material)


@tool("curtain.mitres", {"properties": {
    "wall": {"type": "string", "description": "Only mitres that touch this wall."}}})
def curtain_mitres(session, wall=""):
    """Every curtain mitre, or the mitres that touch one wall."""
    return bridge(MU.curtain_mitres, wall)


@tool("curtain.delete_mitre", {"required": ["mitre"], "properties": {
    "mitre": {"type": "string", "description": "Mitre plate GlobalId."}}}, writes=True)
def curtain_delete_mitre(session, mitre):
    """Remove a curtain mitre. One undo step."""
    return bridge(MU.delete_mitre, mitre)
