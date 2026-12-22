# SPDX-License-Identifier: GPL-3.0-or-later
"""Roof join tools (W8.4)."""
from __future__ import annotations

from ... import roofjoin as RJ
from ..catalogue import bridge, tool
from .common import lengths


@tool("roof.join", {"required": ["roof_a", "roof_b"], "properties": {
    "roof_a": {"type": "string", "description": "First roof GlobalId."},
    "roof_b": {"type": "string", "description": "Second roof GlobalId."},
    "kind": {"type": "string", "enum": ["valley", "ridge"]},
    "width": {"type": ["number", "string"], "description": "Join width (default 15 cm)."}}}, writes=True)
def roof_join(session, roof_a, roof_b, kind="valley", width="15cm"):
    """A valley or ridge member along the edge two roofs share. One undo step."""
    return bridge(RJ.join_roofs, roof_a, roof_b, kind, lengths(session, width)[0])


@tool("roof.joins", {"properties": {
    "roof": {"type": "string", "description": "Only joins that touch this roof."}}})
def roof_joins(session, roof=""):
    """Every roof join, or the joins that touch one roof."""
    return bridge(RJ.roof_joins, roof)


@tool("roof.delete_join", {"required": ["join"], "properties": {
    "join": {"type": "string", "description": "Join member GlobalId."}}}, writes=True)
def roof_delete_join(session, join):
    """Remove a roof join. One undo step."""
    return bridge(RJ.delete_roof_join, join)
