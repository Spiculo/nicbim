# SPDX-License-Identifier: GPL-3.0-or-later
"""Visual script and node graph tools (W11): operations, graphs, custom nodes and packages."""
from __future__ import annotations

import json

from ... import visual as V
from ..catalogue import bridge, tool
from .common import level_guid


@tool("visual.ops", {})
def visual_ops(session):
    """The operations a node graph can use, with their argument names."""
    return bridge(V.pipeline_ops)


@tool("visual.scripts", {})
def visual_scripts(session):
    """Every saved visual script."""
    return bridge(V.pipelines)


@tool("visual.save", {"required": ["name", "steps"], "properties": {
    "name": {"type": "string"},
    "steps": {"type": "array", "items": {"type": "object"},
              "description": "A list of {op, args} steps."}}}, writes=True)
def visual_save(session, name, steps):
    """Save a linear visual script. One undo step."""
    return bridge(V.save_pipeline, name, json.dumps(steps))


@tool("visual.run", {"required": ["name"], "properties": {
    "name": {"type": "string"}, "level": {"type": "string"}}}, writes=True)
def visual_run(session, name, level=""):
    """Run a saved visual script as one undo step."""
    return bridge(V.run_pipeline, name, level_guid(level) if level else "")


@tool("visual.graph_steps", {"required": ["graph"], "properties": {
    "graph": {"type": "object", "description": "Nodes and links."}}})
def visual_graph_steps(session, graph):
    """The steps a node graph runs, in dependency order."""
    return bridge(V.graph_to_steps, json.dumps(graph))


@tool("visual.graph_save", {"required": ["name", "graph"], "properties": {
    "name": {"type": "string"}, "graph": {"type": "object"}}}, writes=True)
def visual_graph_save(session, name, graph):
    """Save a node graph as a visual script. One undo step."""
    return bridge(V.save_graph, name, json.dumps(graph))


@tool("visual.custom_list", {})
def visual_custom_list(session):
    """Every custom node with its version, description and graph."""
    return bridge(V.custom_nodes)


@tool("visual.custom_save", {"required": ["name", "graph"], "properties": {
    "name": {"type": "string"}, "graph": {"type": "object"},
    "version": {"type": "string"}, "description": {"type": "string"}}}, writes=True)
def visual_custom_save(session, name, graph, version="1.0", description=""):
    """Save a node graph as a reusable custom node. One undo step."""
    return bridge(V.save_custom_node, name, json.dumps(graph), version, description)


@tool("visual.custom_delete", {"required": ["name"], "properties": {
    "name": {"type": "string"}}}, writes=True)
def visual_custom_delete(session, name):
    """Remove a custom node. One undo step."""
    return bridge(V.delete_custom_node, name)


@tool("visual.custom_run", {"required": ["name"], "properties": {
    "name": {"type": "string"}, "level": {"type": "string"}}}, writes=True)
def visual_custom_run(session, name, level=""):
    """Run a custom node's graph as one undo step."""
    return bridge(V.run_custom_node, name, level_guid(level) if level else "")


@tool("visual.package_export", {"required": ["path"], "properties": {
    "path": {"type": "string"}, "names": {"type": "array", "items": {"type": "string"},
                                         "description": "Custom nodes to include; empty = all."}}})
def visual_package_export(session, path, names=None):
    """Write custom nodes as a versioned package file."""
    return bridge(V.export_node_package, path, json.dumps(names or []))


@tool("visual.package_import", {"required": ["path"], "properties": {
    "path": {"type": "string"}}}, writes=True)
def visual_package_import(session, path):
    """Load custom nodes from a package file. One undo step."""
    return bridge(V.import_node_package, path)
