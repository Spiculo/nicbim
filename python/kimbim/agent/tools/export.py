# SPDX-License-Identifier: GPL-3.0-or-later
"""Export tools (D102): write the model as an IFC file with a scope and property mapping. The export
writes a file, not the model, so it is not a write tool."""
from __future__ import annotations

import json

from ... import cobie as CO
from ... import results as RS
from ... import saf as SF
from ... import gbxml as GX
from ... import exchange as X
from ... import ifcexport as E
from ..catalogue import bridge, tool

_PATH = {"type": "string", "description": "Path of the IFC file to write."}
_OPTIONS = {"type": ["object", "string"],
            "description": "Export options: scope (all, selection, level, class), guids, levels, classes, "
                           "include_annotations, include_spaces, include_openings, property_map. "
                           "export.options lists the model's classes and levels."}


def _json(options) -> str:
    return options if isinstance(options, str) else json.dumps(options or {})


@tool("export.options", {})
def options(session):
    """List what an IFC export can include: scopes, product classes with counts, levels and defaults."""
    r = bridge(E.export_options)
    return {k: r[k] for k in ("scopes", "classes", "levels", "defaults")}


@tool("export.ifc", {"required": ["path"], "properties": {"path": _PATH, "options": _OPTIONS}})
def ifc(session, path, options=None):
    """Export the model as an IFC file. Scope all (default), selection (GlobalIds), level or class;
    optionally drop annotations, spaces or openings and rename properties through property_map."""
    r = bridge(E.export_ifc, path, _json(options))
    return {k: r[k] for k in ("path", "products", "removed", "classes", "bytes")}


@tool("export.gbxml", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Where to write the gbXML file."}}})
def gbxml(session, path):
    """Export the model's rooms as gbXML (spaces, floors, roofs, walls) for energy analysis."""
    return bridge(GX.export_gbxml, path)


@tool("export.cobie", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Where to write the COBie workbook (.xlsx)."}}})
def cobie(session, path):
    """Export the model as a COBie workbook (facility, floors, spaces, types, components, attributes)."""
    return bridge(CO.export_cobie, path)


@tool("results.import", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "JSON list of {guid, MaxUtilisation, Status, ...}."}}}, writes=True)
def results_import(session, path):
    """Store member analysis results from a JSON file. One undo step."""
    return bridge(RS.import_results, path)


@tool("results.list", {})
def results_list(session):
    """Every element with stored analysis results."""
    return bridge(RS.results)


@tool("export.saf", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Where to write the SAF JSON file."}}})
def saf(session, path):
    """Export the columns, beams and members as SAF JSON for structural analysis."""
    return bridge(SF.export_saf, path)


@tool("import.gbxml", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "gbXML file to read."},
    "level": {"type": "string", "description": "Level for the rooms (default: first)."}}}, writes=True)
def import_gbxml(session, path, level=""):
    """Create rooms from a gbXML file's spaces. One undo step."""
    return bridge(GX.import_gbxml, path, level)


@tool("import.saf", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "SAF JSON file to read."},
    "level": {"type": "string", "description": "Level for the members (default: first)."}}}, writes=True)
def import_saf(session, path, level=""):
    """Create columns and beams from a SAF file. One undo step."""
    return bridge(SF.import_saf, path, level)


@tool("export.validate_cobie", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "COBie workbook (.xlsx) to validate."}}})
def validate_cobie(session, path):
    """Check a COBie workbook's required sheets, columns and keys."""
    return bridge(CO.validate_cobie, path)


@tool("exchange.review", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "The IFC file that came back."},
    "sent": {"type": "string", "description": "The IFC file that was sent: only what the other program changed is listed."},
    "limit": {"type": "integer", "minimum": 1, "description": "Changes to list (default 200)."}}})
def exchange_review(session, path, sent="", limit=200):
    """Compare an IFC file that comes back from Revit, Archicad or another program with the model: moved, other shape,
    properties, new and missing elements. conflict: it was changed here too. on: safe to accept."""
    r = bridge(X.review_file, path, sent)
    return {**{k: r[k] for k in ("program", "schema", "elements", "identity", "counts", "total", "notes")},
            "changes": r["changes"][:limit]}


@tool("exchange.apply", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "The IFC file that came back."},
    "sent": {"type": "string", "description": "As in exchange.review."},
    "ids": {"type": "array", "items": {"type": "integer"}, "description": "The changes, by the id exchange.review gave."},
    "kinds": {"type": "array", "items": {"type": "string", "enum": list(X.KINDS)},
              "description": "Without ids: the changes of these kinds that are safe to accept (default all kinds)."}}}, writes=True)
def exchange_apply(session, path, sent="", ids=None, kinds=None):
    """Merge changes of a returned IFC file into the model, as one undo step. Ask the user about conflicts and missing
    elements first."""
    r = bridge(X.review_file, path, sent)  # the same files give the same ids
    if ids is None:
        ids = [c["id"] for c in r["changes"] if c["on"] and (not kinds or c["kind"] in kinds)]
    if not ids:
        return {"applied": 0, "failed": []}
    done = bridge(X.apply_changes, json.dumps(ids))
    return {k: done[k] for k in ("applied", "failed")}
