# SPDX-License-Identifier: GPL-3.0-or-later
"""Tools about the project: info, settings, set_settings, levels (D102)."""
from __future__ import annotations

import json

from ... import app_bridge as B
from ... import authoring as A
from ... import globalparams as GP
from ... import graphics as G
from ... import levels as L
from ... import plugins as P
from ... import settings as S
from ... import sharedparams as SP
from ... import versioning as V
from ..catalogue import AgentError, bridge, tool
from .common import lengths, level_guid


@tool("project.info", {})
def info(session):
    """Describe the open project: name, schema, levels, element counts per kind, the current option and whether
    there are unsaved changes. `unit` is the display unit, `ifc_unit` the IFC file's length unit; tool numbers
    are always metres."""
    counts: dict[str, int] = {}
    for e in G._products(B._model):
        k = G.kind_of(e)
        counts[k] = counts.get(k, 0) + 1
    state = json.loads(V.project_state())
    projects = B._model.by_type("IfcProject")
    import ifcopenshell.util.unit

    scale = ifcopenshell.util.unit.calculate_unit_scale(B._model)  # metres per IFC length unit
    ifc_unit = {1.0: "m", 0.01: "cm", 0.001: "mm"}.get(round(scale, 6), f"{scale:g} m")
    return {"name": (projects[0].Name or "") if projects else "", "schema": B._model.schema,
            "kind": session.kind, "source": session.source,
            # `unit` is the display unit; tool numbers are metres; the IFC file stores lengths in `ifc_unit`
            "unit": session.unit, "ifc_unit": ifc_unit,
            "levels": [{"guid": s["guid"], "name": s["name"], "elevation": s["elevation"]}
                       for s in json.loads(A.storeys())["storeys"]],
            "counts": counts, "option": state.get("option", ""), "options": state.get("options", []),
            "versioned": state.get("versioned", False), "unsaved": bool(state.get("dirty", False)),
            "session": session.stored_id, "worktree": session.work if session.work != session.project_path else "",
            "mode": "live" if session.live else "offline"}


@tool("project.settings", {"properties": {"keys": {"type": "array", "items": {"type": "string"},
                                                    "description": "Only these settings (default: all)."}}})
def settings(session, keys=None):
    """Read the project settings (units, decimals, display options...), all or just the named keys."""
    current = json.loads(S.project_settings())["settings"]
    if keys is not None:
        current = {k: current[k] for k in keys if k in current}
    return current


@tool("_owner_save", {"properties": {"message": {"type": "string", "description": "The version's message."}}})
def owner_save(session, message=""):
    """Internal: save the architect's unsaved work before a session branches away from it (D111). The
    Assistant calls it on the live host, never on its own worktree."""
    if V._project is None or not V._unversioned():
        return {"saved": ""}
    out = json.loads(V.save_version(message or "Before agent"))
    if not out.get("ok"):
        raise AgentError("bridge_error", hint=str(out.get("error") or ""))
    return {"saved": out.get("id", "")}


RESERVED = ("agent_changes", "agent_scripts")  # the review rules: only the architect changes them (spec §4.3)


def _check_settings(session, changes):
    """Refused before a task starts: the review rules, and values settings.py would refuse."""
    reserved = sorted(set(changes) & set(RESERVED))
    if reserved:
        raise AgentError("setting_reserved", key=reserved[0])
    for k, v in changes.items():
        if (err := S._error(k, v)) is not None:
            raise AgentError("bad_input", hint=err)


@tool("project.set_settings", {"required": ["changes"], "properties": {
    "changes": {"type": "object", "description": "Settings to change, {key: value} (keys as project.settings)."}}},
    writes=True, check=_check_settings)
def set_settings(session, changes):
    """Change project settings (units, decimals, display options...) as one undo step."""
    current = bridge(S.set_project_settings, json.dumps(changes))["settings"]
    return {k: current.get(k) for k in changes}


@tool("levels.list", {})
def levels_list(session):
    """List the levels from the lowest: GlobalId, name, elevation, height to the next level and element count."""
    return {"levels": json.loads(L.levels_table())["levels"], "unit": "m"}  # metres, like every tool number


@tool("levels.add", {"required": ["name", "elevation"], "properties": {
    "name": {"type": "string"},
    "elevation": {"type": ["number", "string"], "description": "Project units or a string with units (\"3m\")."}}},
    writes=True)
def levels_add(session, name, elevation):
    """Add a level at an elevation."""
    r = bridge(A.add_storey, name, lengths(session, elevation)[0])
    return {"guid": r["guid"], "name": name}


@tool("levels.edit", {"required": ["level"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."}, "name": {"type": "string"},
    "elevation": {"type": ["number", "string"], "description": "New elevation; the level's elements move with it."},
    "move_above": {"type": "boolean", "description": "Move the levels above by the same amount (default false)."}}},
    writes=True)
def levels_edit(session, level, name=None, elevation=None, move_above=False):
    """Rename a level or move it to a new elevation."""
    if name is None and elevation is None:
        raise AgentError("bad_input", hint="give a name or an elevation")
    guid = level_guid(level)
    target = lengths(session, elevation)[0] if elevation is not None else None
    if name is not None:
        bridge(L.rename_storey, guid, name)
    if target is not None:
        bridge(L.set_storey_elevation, guid, target, bool(move_above))
    return {"guid": guid}


@tool("levels.delete", {"required": ["level"], "properties": {
    "level": {"type": "string", "description": "Level name or GlobalId."},
    "elements": {"type": "string", "enum": ["refuse", "delete", "move"], "description":
                 "What to do with the level's elements: refuse (default), delete them, or move them to move_to."},
    "move_to": {"type": "string", "description": "Level that receives the elements when elements is move."}}},
    writes=True)
def levels_delete(session, level, elements="refuse", move_to=""):
    """Delete a level."""
    if elements == "move" and not move_to:
        raise AgentError("bad_input", hint="elements \"move\" needs move_to")
    bridge(L.delete_storey, level_guid(level), elements, level_guid(move_to) if move_to else "")
    return {"deleted": level}


# ---------------------------------------------------------------- plugin registry (W11.7)

@tool("plugins.list", {})
def plugins_list(session):
    """Installed plugins with version, permissions, enabled state and a hash check."""
    return bridge(P.verify_plugins)


@tool("plugins.install", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "A .py file or a folder with plugin.json."},
    "name": {"type": "string"}, "version": {"type": "string"},
    "permissions": {"type": "array", "items": {"type": "string"}}}}, writes=True)
def plugins_install(session, path, name="", version="1.0", permissions=None):
    """Copy a plugin into the plugins folder and record its hash."""
    return bridge(P.install_plugin, path, name, version, json.dumps(permissions or []))


@tool("plugins.enable", {"required": ["name", "enabled"], "properties": {
    "name": {"type": "string"}, "enabled": {"type": "boolean"}}}, writes=True)
def plugins_enable(session, name, enabled):
    """Enable or disable an installed plugin (disabled plugins do not load)."""
    return bridge(P.set_plugin_enabled, name, "true" if enabled else "false")


@tool("plugins.uninstall", {"required": ["name"], "properties": {"name": {"type": "string"}}}, writes=True)
def plugins_uninstall(session, name):
    """Remove an installed plugin's file and registry entry."""
    return bridge(P.uninstall_plugin, name)


# ---------------------------------------------------------------- shared parameters (W1.3)

@tool("parameters.shared_list", {})
def shared_list(session):
    """Every shared parameter definition with its kind, property set and group."""
    return bridge(SP.shared_parameters)


@tool("parameters.shared_save", {"required": ["id", "name", "kind", "pset"], "properties": {
    "id": {"type": "string"}, "name": {"type": "string"},
    "kind": {"type": "string", "enum": ["text", "number", "integer", "boolean", "length", "area", "volume"]},
    "pset": {"type": "string", "description": "Property set name."},
    "group": {"type": "string"}, "description": {"type": "string"}}}, writes=True)
def shared_save(session, id, name, kind, pset, group="", description=""):
    """Create or replace a shared parameter definition. One undo step."""
    return bridge(SP.save_shared_parameter, id, name, kind, pset, group, description)


@tool("parameters.shared_delete", {"required": ["parameter"], "properties": {
    "parameter": {"type": "string", "description": "Definition id."}}}, writes=True)
def shared_delete(session, parameter):
    """Remove a shared parameter definition. One undo step."""
    return bridge(SP.delete_shared_parameter, parameter)


@tool("parameters.shared_apply", {"required": ["elements", "parameter", "value"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}, "description": "Element GlobalIds."},
    "parameter": {"type": "string", "description": "Definition id."},
    "value": {"description": "Text, number, integer or boolean, matching the kind."}}}, writes=True)
def shared_apply(session, elements, parameter, value):
    """Write a shared parameter value on elements. One undo step."""
    return bridge(SP.apply_shared_parameter, json.dumps(elements), parameter, json.dumps(value))


@tool("parameters.shared_remove", {"required": ["elements", "parameter"], "properties": {
    "elements": {"type": "array", "items": {"type": "string"}, "description": "Element GlobalIds."},
    "parameter": {"type": "string", "description": "Definition id."}}}, writes=True)
def shared_remove(session, elements, parameter):
    """Remove a shared parameter value from elements. One undo step."""
    return bridge(SP.remove_shared_parameter, json.dumps(elements), parameter)


@tool("project.open_partial", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "IFC file to open."},
    "levels": {"type": "array", "items": {"type": "string"},
               "description": "Level names or GlobalIds; empty keeps every level."},
    "zones": {"type": "array", "items": {"type": "string"},
              "description": "Zone names or GlobalIds; empty keeps every zone."},
    "kinds": {"type": "array", "items": {"type": "string"},
              "description": "architecture, structure, mep or IFC classes; empty keeps all."}}})
def project_open_partial(session, path, levels=None, zones=None, kinds=None):
    """Open an IFC with only selected levels, zones and disciplines. Not undoable."""
    return bridge(B.open_model_partial, path, json.dumps(levels or []), json.dumps(zones or []),
                  json.dumps(kinds or []))


@tool("view.render_lod_skip", {"required": ["classes"], "properties": {
    "classes": {"type": "array", "items": {"type": "string"},
                "description": "Extra IFC classes the simplified 3D display skips."}}}, writes=True)
def view_render_lod_skip(session, classes):
    """Choose IFC classes the simplified 3D display also skips. One undo step (a setting)."""
    return bridge(B.set_render_lod_skip, json.dumps(classes))


@tool("view.render_lod", {"required": ["level"], "properties": {
    "level": {"type": "string", "enum": ["full", "simplified"],
              "description": "Simplified skips furniture and small MEP objects."}}}, writes=True)
def view_render_lod(session, level):
    """Set the 3D display level (full or simplified). One undo step (a setting)."""
    return bridge(B.set_render_lod, level)


# ---------------------------------------------------------------- global parameters (W1.3)

@tool("parameters.global_list", {})
def global_list(session):
    """Every global parameter with its numeric value."""
    return bridge(GP.global_parameters)


@tool("parameters.global_set", {"required": ["name", "value"], "properties": {
    "name": {"type": "string", "description": "Letter-led name, e.g. wall_height."},
    "value": {"type": "number"}}}, writes=True)
def global_set(session, name, value):
    """Create or replace a numeric global parameter used by object formulas. One undo step."""
    return bridge(GP.set_global_parameter, name, json.dumps(value))


@tool("parameters.global_delete", {"required": ["name"], "properties": {
    "name": {"type": "string"}}}, writes=True)
def global_delete(session, name):
    """Remove a global parameter. One undo step."""
    return bridge(GP.delete_global_parameter, name)
