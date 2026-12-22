# SPDX-License-Identifier: GPL-3.0-or-later
"""Stable public Python API (W11.5).

The functions in ``__all__`` are the supported surface for scripts and integrations. They follow
semantic versioning through ``API_VERSION``: a function is deprecated for at least one minor release
(with a ``DeprecationWarning``) before it is removed. ``kimbim.app_bridge`` is the internal command
table used by the app and the agent, and may change without notice.
"""
from __future__ import annotations

import json
import warnings

from . import app_bridge as _bridge

API_VERSION = "1.0"
_DEPRECATED: dict[str, str] = {}


def command(name: str, *args) -> dict:
    """Call a bridge command by name and decode its JSON result. For advanced use only."""
    return json.loads(getattr(_bridge, name)(*args))


def deprecated(name: str, replacement: str = "") -> None:
    """Warn once per call that a public function is deprecated."""
    message = f"kimbim.api.{name} is deprecated"
    if replacement:
        message += f"; use {replacement}"
    warnings.warn(message, DeprecationWarning, stacklevel=2)
    _DEPRECATED[name] = replacement


# ---------------------------------------------------------------- project and model

def new_project(name: str = "Project") -> dict:
    """Start an empty project (IFC4) and return ``{"ok": True}``."""
    return command("new_project", name)


def open_model(path: str) -> dict:
    """Open an IFC or .nic model."""
    return command("open_model", str(path))


def save_model(path: str) -> dict:
    """Save the open model."""
    return command("save_model", str(path))


def levels() -> list[dict]:
    """Every level with its GlobalId, name and elevation."""
    return command("storeys")["storeys"]


def wall_types() -> list[dict]:
    """The wall types available in the project."""
    return command("wall_types")["types"]


def create_wall(level: str, wall_type: str, start, end, height: float = 3.0,
                join_start: str = "", join_end: str = "", reference: str = "") -> dict:
    """A wall from ``start`` to ``end`` (x, y tuples) on a level."""
    return command("create_wall", level, wall_type, start[0], start[1], end[0], end[1],
                   height, join_start, join_end, reference)


def create_room(level: str, at, name: str = "Room") -> dict:
    """A room filling the wall-enclosed region around ``at`` (x, y)."""
    return command("create_room", level, at[0], at[1], name)


def rooms(level: str) -> list[dict]:
    """The rooms on one level."""
    return command("rooms", level)["rooms"]


# ---------------------------------------------------------------- drawings, schedules, export

def drawings() -> list[dict]:
    """Every drawing with its GlobalId, name and kind."""
    return command("drawings")["drawings"]


def generate_drawing(drawing: str) -> dict:
    """The drawing's SVG for the current model state."""
    return command("generate_drawing", drawing, "")


def schedule(scheme) -> dict:
    """Run a schedule by id, or by a scheme dict/JSON string."""
    return command("schedule", scheme if isinstance(scheme, str) else json.dumps(scheme))


def export_ifc(path: str) -> dict:
    """Write the model to an IFC file."""
    return command("export_ifc", str(path))


def export_cobie(path: str) -> dict:
    """Write the model as a COBie workbook."""
    return command("export_cobie", str(path))


__all__ = [
    "API_VERSION", "command", "deprecated",
    "new_project", "open_model", "save_model", "levels", "wall_types",
    "create_wall", "create_room", "rooms",
    "drawings", "generate_drawing", "schedule", "export_ifc", "export_cobie",
]
