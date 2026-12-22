# SPDX-License-Identifier: GPL-3.0-or-later
"""Fabrication and spool tools (W6.6): parts, spool assemblies, a BOM, a drawing and deletion."""
from __future__ import annotations

import json

from ... import spools as SP
from ..catalogue import AgentError, bridge, tool
from .common import lengths, level_guid

_LENGTH = {"type": ["number", "string"], "description": "Project units or a string with units (\"50cm\")."}
_POINT3 = {"type": "array", "items": _LENGTH, "minItems": 3, "maxItems": 3,
           "description": "[x, y, z] in project units or strings with units."}
_LEVEL = {"type": "string", "description": "Level name or GlobalId."}


def _point3(session, p, name):
    if not isinstance(p, (list, tuple)) or len(p) != 3:
        raise AgentError("bad_input", hint=f"{name} must be [x, y, z]")
    return lengths(session, *p)


@tool("spool.part", {"required": ["level", "kind", "start", "end"], "properties": {
    "level": _LEVEL,
    "kind": {"type": "string", "enum": ["duct", "pipe", "tray", "generic"]},
    "start": _POINT3, "end": _POINT3,
    "width": {**_LENGTH, "description": "Section width (default 30 cm)."},
    "height": {**_LENGTH, "description": "Section height (default 20 cm)."},
    "material": {"type": "string"}}}, writes=True)
def spool_part(session, level, kind, start, end, width="30cm", height="20cm", material=""):
    """A generic fabrication part between two points. One undo step."""
    x1, y1, z1 = _point3(session, start, "start")
    x2, y2, z2 = _point3(session, end, "end")
    return bridge(SP.create_fabrication_part, level_guid(level), kind, x1, y1, z1, x2, y2, z2,
                  lengths(session, width)[0], lengths(session, height)[0], material)


@tool("spool.create", {"required": ["name", "parts"], "properties": {
    "name": {"type": "string"},
    "parts": {"type": "array", "items": {"type": "string"},
              "description": "Fabrication part GlobalIds from one level."}}}, writes=True)
def spool_create(session, name, parts):
    """An assembly of fabrication parts. One undo step."""
    return bridge(SP.create_spool, name, json.dumps(parts))


@tool("spool.list", {"properties": {"level": _LEVEL}})
def spool_list(session, level=""):
    """Every spool, or the spools on one level."""
    return bridge(SP.spools, level_guid(level) if level else "")


@tool("spool.bom", {"required": ["spool"], "properties": {
    "spool": {"type": "string", "description": "Spool assembly GlobalId."}}})
def spool_bom(session, spool):
    """A spool's parts grouped by kind, size and material."""
    return bridge(SP.spool_bom, spool)


@tool("spool.sheet", {"required": ["spool"], "properties": {
    "spool": {"type": "string", "description": "Spool assembly GlobalId."},
    "paper": {"type": "string", "description": "Paper size (default A3)."}}}, writes=True)
def spool_sheet(session, spool, paper="A3"):
    """A spool sheet with a detail view and the bill of materials. One undo step."""
    return bridge(SP.spool_drawing, spool, paper)


@tool("spool.delete", {"required": ["spool"], "properties": {
    "spool": {"type": "string", "description": "Spool assembly GlobalId."},
    "keep_parts": {"type": "boolean", "description": "Keep the parts (default true)."}}}, writes=True)
def spool_delete(session, spool, keep_parts=True):
    """Remove a spool, keeping or deleting its parts. One undo step."""
    return bridge(SP.delete_spool, spool, "true" if keep_parts else "false")
