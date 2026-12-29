# SPDX-License-Identifier: GPL-3.0-or-later
"""Project font tools (D419): the font files kept with the project and the families its roles use.

`fonts.list` only reads; adding or removing a file and setting the roles change the project settings,
so they are write tools (they go into the task's option like any other change).
"""
from __future__ import annotations

import json

from ... import annotations as N
from ... import fonts as F
from ..catalogue import AgentError, bridge, tool


@tool("fonts.list", {})
def fonts_list(session):
    """The project's font roles (body, heading and its own), the family each one prints with, and the font
    files kept with the project with their family and style."""
    return bridge(F.fonts)


@tool("fonts.add", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "A .ttf or .otf file to keep with the project."}}}, writes=True)
def fonts_add(session, path):
    """Keep a font file with the project, so every version, .nic file and PDF export carries it. Returns its
    family; use fonts.set to give that family a role."""
    r = bridge(F.add_font_file, path)
    return {k: r[k] for k in ("file", "family", "style")}


@tool("fonts.remove", {"required": ["file"], "properties": {
    "file": {"type": "string", "description": "The stored file name fonts.list shows (<sha1>.ttf)."}}}, writes=True)
def fonts_remove(session, file):
    """Stop keeping a font file with the project (older versions keep it)."""
    return {"removed": bridge(F.remove_font_file, file)["removed"]}


@tool("fonts.set", {"required": ["roles"], "properties": {
    "roles": {"type": ["object", "string"], "description":
              'Role -> family, e.g. {"body": "Barlow", "heading": "Barlow Condensed"}. Roles are short '
              "lowercase names; an empty family clears a role. Heading falls back to body, body to sans-serif."}}},
    writes=True)
def fonts_set(session, roles):
    """Choose the families the project prints with: body (notes, dimensions, tags, tables, title block),
    heading (drawing titles, the project name, sheet titles, legend and table titles) and any own role."""
    text = roles if isinstance(roles, str) else json.dumps(roles)
    r = bridge(F.set_fonts, text)
    return {"roles": r["roles"], "resolved": r["resolved"]}


@tool("fonts.annotation", {"required": ["element", "font"], "properties": {
    "element": {"type": "string", "description": "The annotation's GlobalId."},
    "font": {"type": "string", "description": "A font role (body, heading, own) or a family name; empty "
                                              "returns it to the body font."}}}, writes=True)
def fonts_annotation(session, element, font):
    """Set the font of one text, mark, leader or dimension annotation."""
    if not isinstance(element, str) or not element:
        raise AgentError("bad_input", hint="element is a GlobalId")
    bridge(N.set_annotation_font, element, font)
    return {"element": element, "font": font}
