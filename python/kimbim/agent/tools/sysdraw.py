# SPDX-License-Identifier: GPL-3.0-or-later
"""MEP system drawing tools (W6.7): single-line, double-line, riser and schematic SVG."""
from __future__ import annotations

from ... import sysdraw as SD
from ..catalogue import bridge, tool
from .common import level_guid

_LEVEL = {"type": "string", "description": "Level name or GlobalId."}
_SYSTEM = {"type": "string", "description": "System kind, e.g. supply_air; empty = all."}
_SCALE = {"type": "number", "description": "Pixels per metre (default 50)."}


@tool("mep.single_line_plan", {"properties": {"level": _LEVEL, "system": _SYSTEM, "scale": _SCALE}})
def mep_single_line_plan(session, level="", system="", scale=50):
    """A single-line MEP plan as SVG, with riser circles."""
    return bridge(SD.single_line_plan, level_guid(level) if level else "", system, float(scale))


@tool("mep.double_line_plan", {"properties": {"level": _LEVEL, "system": _SYSTEM, "scale": _SCALE}})
def mep_double_line_plan(session, level="", system="", scale=50):
    """A double-line MEP plan as SVG, with the real segment widths."""
    return bridge(SD.double_line_plan, level_guid(level) if level else "", system, float(scale))


@tool("mep.riser_diagram", {"properties": {"level": _LEVEL, "system": _SYSTEM, "scale": _SCALE}})
def mep_riser_diagram(session, level="", system="", scale=50):
    """A riser diagram as SVG, with each segment at its real heights."""
    return bridge(SD.riser_diagram, level_guid(level) if level else "", system, float(scale))


@tool("mep.schematic", {"properties": {"system": _SYSTEM, "scale": _SCALE}})
def mep_schematic(session, system="", scale=50):
    """A network schematic as SVG: unique segment ends as nodes, segments as edges."""
    return bridge(SD.schematic, system, float(scale))
