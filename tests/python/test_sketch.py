# SPDX-License-Identifier: GPL-3.0-or-later
"""Sketches on a plane, first slice (W16): a worksheet used as a free 2D drawing surface, converted to
walls, a slab or a flat roof. Level and horizontal-face planes only; tilted planes are the next slice."""
import json
import sys
from pathlib import Path

import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import pytest

from kimbim import app_bridge as b
from kimbim import curved_walls

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_house  # noqa: E402


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture(scope="module")
def house_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("house") / "house.ifc"
    make_house.build(str(path))
    return str(path)


@pytest.fixture
def house(house_file):
    assert call("open_model", house_file)["ok"]


def level():
    return b._model.by_type("IfcBuildingStorey")[0]


def test_a_sketch_is_a_worksheet_and_is_listed(house):
    r = call("create_sketch", "Detail sketch", "1.0", "level")
    assert r["ok"], r
    listed = call("worksheets")["worksheets"]
    sketch = next(w for w in listed if w["guid"] == r["guid"])
    assert sketch["sketch"] is True and sketch["name"] == "Detail sketch"
    assert call("sketches")["sketches"][0]["plane"]["origin"][2] == pytest.approx(1.0)
    assert not call("create_sketch", "Detail sketch", "0", "level")["ok"]  # unique name
    assert call("delete_sketch", r["guid"])["ok"]


def test_lines_and_a_closed_polyline_become_joined_walls_in_one_step(house):
    level_guid = level().GlobalId
    before = len(b._model.by_type("IfcWall"))
    r = call("create_sketch", "Wall sketch", "0", "level")
    assert r["ok"], r
    guid = r["guid"]
    assert call("add_drafting", guid, "line", json.dumps([[0, 0], [5, 0]]))["ok"]
    assert call("add_drafting", guid, "polyline", json.dumps([[5, 0], [5, 4], [0, 4], [0, 0]]),
                json.dumps({"closed": True}))["ok"]
    converted = call("convert_sketch", guid, level_guid, "walls", "3.0")
    assert converted["ok"], converted
    assert converted["count"] == 5
    assert len(b._model.by_type("IfcWall")) == before + 5
    # The four sides of the closed polyline are joined to each other.
    walls = [b._model.by_guid(g) for g in converted["created"][1:]]
    assert all(wall.ConnectedTo or wall.ConnectedFrom for wall in walls)
    # One undo step removes the five walls and leaves the sketch.
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcWall")) == before
    assert call("sketches")["sketches"][0]["converted"] == []


def test_an_arc_becomes_a_curved_wall(house):
    r = call("create_sketch", "Arc sketch", "0", "level")
    guid = r["guid"]
    assert call("add_drafting", guid, "arc", json.dumps([[0, 0], [1, 1], [2, 0]]))["ok"]
    converted = call("convert_sketch", guid, level().GlobalId, "walls")
    assert converted["ok"] and converted["count"] == 1
    assert curved_walls.is_curved(b._model.by_guid(converted["created"][0]))
    assert call("undo")["ok"]


def test_a_closed_loop_becomes_a_slab_at_the_sketch_height(house):
    r = call("create_sketch", "Slab sketch", "1.0", "level")
    guid = r["guid"]
    assert call("add_drafting", guid, "polyline", json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]),
                json.dumps({"closed": True}))["ok"]
    before = len(b._model.by_type("IfcSlab"))
    converted = call("convert_sketch", guid, level().GlobalId, "slab")
    assert converted["ok"] and converted["count"] == 1
    assert converted["offset"] == pytest.approx(1.0)
    slab = b._model.by_guid(converted["created"][0])
    assert slab.is_a("IfcSlab")
    assert len(b._model.by_type("IfcSlab")) == before + 1
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcSlab")) == before


def test_a_closed_loop_becomes_a_flat_roof(house):
    r = call("create_sketch", "Roof sketch", "0.5", "level")
    guid = r["guid"]
    assert call("add_drafting", guid, "polyline", json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]),
                json.dumps({"closed": True}))["ok"]
    before = len(b._model.by_type("IfcRoof"))
    converted = call("convert_sketch", guid, level().GlobalId, "roof")
    assert converted["ok"] and converted["count"] == 1
    assert len(b._model.by_type("IfcRoof")) == before + 1
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcRoof")) == before


def test_a_horizontal_face_is_accepted_and_a_tilted_one_is_refused(house):
    assert call("create_sketch", "Face sketch", "1.0", "face", json.dumps([0, 0, 1]))["ok"]
    bad = call("create_sketch", "Tilted sketch", "1.0", "face", json.dumps([1, 0, 0]))
    assert not bad["ok"] and "horizontal" in bad["error"]


def test_the_target_must_be_a_building_level(house):
    r = call("create_sketch", "Target sketch", "0", "level")
    guid = r["guid"]
    assert call("add_drafting", guid, "line", json.dumps([[0, 0], [2, 0]]))["ok"]
    other = call("create_sketch", "Other sketch", "0", "level")["guid"]
    assert not call("convert_sketch", guid, other, "walls")["ok"]
    assert not call("convert_sketch", guid, "not-a-level", "walls")["ok"]


def test_a_sketch_with_nothing_drawn_says_so(house):
    guid = call("create_sketch", "Empty sketch", "0", "level")["guid"]
    r = call("convert_sketch", guid, level().GlobalId, "walls")
    assert not r["ok"] and "draw" in r["error"].lower()


def test_deleting_a_sketch_keeps_the_converted_elements(house):
    r = call("create_sketch", "Delete sketch", "0", "level")
    guid = r["guid"]
    assert call("add_drafting", guid, "line", json.dumps([[0, 0], [2, 0]]))["ok"]
    converted = call("convert_sketch", guid, level().GlobalId, "walls")
    assert converted["ok"]
    wall = converted["created"][0]
    assert call("delete_sketch", guid)["ok"]
    assert b._model.by_guid(wall).is_a("IfcWall")
    assert call("sketches")["sketches"] == []
