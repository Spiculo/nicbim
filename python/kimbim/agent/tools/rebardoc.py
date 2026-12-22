# SPDX-License-Identifier: GPL-3.0-or-later
"""Rebar documentation tools (W3.3): tags, a bending detail and a reinforcement sheet."""
from __future__ import annotations

from ... import rebardoc as RD
from ..catalogue import bridge, tool


@tool("rebar.tags", {"required": ["host"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "style": {"type": "string", "description": "Tag style id; default: the plain label."}}}, writes=True)
def rebar_tags(session, host, style=""):
    """Tag every bar of a host. One undo step."""
    return bridge(RD.tag_rebars, host, style)


@tool("rebar.bending", {"properties": {"host": {"type": "string", "description": "Only this host."}}})
def rebar_bending(session, host=""):
    """The bending schedule rows: shape, segment lengths, bends and count."""
    return bridge(RD.bending_detail, host)


@tool("rebar.sheet", {"required": ["host"], "properties": {
    "host": {"type": "string", "description": "Host element GlobalId."},
    "paper": {"type": "string", "description": "Paper size (default A3)."}}}, writes=True)
def rebar_sheet(session, host, paper="A3"):
    """A reinforcement sheet with a detail view, bar schedule and bending schedule. One undo step."""
    return bridge(RD.create_rebar_sheet, host, paper)
