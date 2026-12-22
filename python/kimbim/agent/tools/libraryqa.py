# SPDX-License-Identifier: GPL-3.0-or-later
"""Library QA and manufacturer package tools (W13.5/W13.6)."""
from __future__ import annotations

from ... import libraryqa as LQ
from ... import manufacturer as MF
from ..catalogue import bridge, tool


@tool("library.qa", {})
def library_qa(session):
    """Check every library object and report errors, warnings, categories and content hashes."""
    return bridge(LQ.qa)


@tool("library.check_package", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Package JSON file."}}})
def library_check_package(session, path):
    """Validate a manufacturer package and return its QA report."""
    return bridge(MF.check_package, path)


@tool("library.install_pack", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Package JSON file."},
    "folder": {"type": "string",
               "description": "Library folder; default: the active office folder."}}}, writes=True)
def library_install_pack(session, path, folder=""):
    """Import a package and register it with its licence. One undo step for the registry."""
    return bridge(MF.install_pack, path, folder)


@tool("library.content_packs", {})
def library_content_packs(session):
    """The project's registered content packs with their licence and object ids."""
    return bridge(MF.content_packs)


@tool("library.remove_pack", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Registered package path."}}}, writes=True)
def library_remove_pack(session, path):
    """Remove a content pack from the project registry. One undo step."""
    return bridge(MF.remove_pack, path)


@tool("library.import_package", {"required": ["path"], "properties": {
    "path": {"type": "string", "description": "Package JSON file."},
    "folder": {"type": "string",
               "description": "Library folder; default: the active office folder."}}}, writes=True)
def library_import_package(session, path, folder=""):
    """Import a valid manufacturer package into a library folder."""
    return bridge(MF.import_package, path, folder)
