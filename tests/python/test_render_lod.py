# SPDX-License-Identifier: GPL-3.0-or-later
"""W14.3: simplified 3D display skips small objects."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def shown_guids():
    assert call("start_meshing", "1")["ok"]
    guids = []
    while True:
        parts = b.next_mesh_chunk(200)
        if parts is None:
            break
        meta = json.loads(parts[0])
        guids.extend(meta.get("guids", []))
    return guids


def test_simplified_render_lod_skips_furniture():
    assert call("new_project", "LOD")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    chair = call("place_object", level, "chair", "", 2, 2)["guid"]
    full = shown_guids()
    assert wall in full and chair in full
    assert call("set_render_lod", "simplified")["ok"]
    simplified = shown_guids()
    assert wall in simplified and chair not in simplified
    assert call("set_render_lod", "full")["ok"]
    assert chair in shown_guids()
    assert not call("set_render_lod", "coarse")["ok"]


def test_simplified_mode_can_skip_chosen_types():
    assert call("new_project", "LOD types")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    chair = call("place_object", level, "chair", "", 2, 2)["guid"]
    assert call("set_render_lod", "simplified")["ok"]
    first = shown_guids()
    assert wall in first and chair not in first
    assert call("set_render_lod_skip", json.dumps(["IfcWall"]))["ok"]
    simplified = shown_guids()
    assert wall not in simplified and chair not in simplified
    assert not call("set_render_lod_skip", json.dumps(["Wall"]))["ok"]
    assert call("undo")["ok"]
    assert wall in shown_guids()
    assert call("set_render_lod", "full")["ok"]
    full = shown_guids()
    assert wall in full and chair in full
