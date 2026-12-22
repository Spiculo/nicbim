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


def test_horizontal_and_vertical_faces_are_accepted(house):
    assert call("create_sketch", "Face sketch", "1.0", "face", json.dumps([0, 0, 1]))["ok"]
    assert call("create_sketch", "Tilted sketch", "1.0", "face", json.dumps([1, 0, 0]))["ok"]


def test_a_vertical_face_sketch_becomes_a_panel(house):
    r = call("create_sketch", "Vertical face", "1.0", "face", json.dumps([1, 0, 0]), json.dumps([0, 0, 1]))
    assert r["ok"], r
    guid = r["guid"]
    assert r["plane"]["normal"] == pytest.approx([1.0, 0.0, 0.0])
    shape = call("add_drafting", guid, "polyline",
                 json.dumps([[0, 0], [2, 0], [2, 1], [0, 1]]), json.dumps({"closed": True}))
    assert shape["ok"], shape
    annotation = b._model.by_guid(shape["guid"])
    m = ifcopenshell.util.placement.get_local_placement(annotation.ObjectPlacement)
    assert abs(m[2, 2]) < 1e-6  # the annotation's z axis is the face normal: horizontal
    data = call("annotations", guid)
    assert data["plane"]["normal"] == pytest.approx([1.0, 0.0, 0.0])
    assert data["annotations"][0]["points"] == [[0.0, 0.0], [2.0, 0.0], [2.0, 1.0], [0.0, 1.0]]
    walls = call("convert_sketch", guid, level().GlobalId, "walls")
    assert not walls["ok"] and "horizontal" in walls["error"]
    converted = call("convert_sketch", guid, level().GlobalId, "slab")
    assert converted["ok"], converted
    assert converted["count"] == 1
    panel = b._model.by_guid(converted["created"][0])
    assert panel.is_a("IfcSlab")
    pm = ifcopenshell.util.placement.get_local_placement(panel.ObjectPlacement)
    assert abs(pm[2, 2]) < 1e-6  # the panel's z axis is the face normal: vertical panel
    assert call("undo")["ok"]
    with pytest.raises(RuntimeError):
        b._model.by_guid(converted["created"][0])
    assert call("sketches")["sketches"][0]["guid"] == guid


def test_selected_2d_on_a_vertical_sketch_converts_to_a_panel(house):
    r = call("create_sketch", "Vertical selected", "0", "face", json.dumps([0, 1, 0]), json.dumps([0, 0, 0]))
    assert r["ok"], r
    shape = call("add_drafting", r["guid"], "polyline",
                 json.dumps([[0, 0], [2, 0], [2, 1], [0, 1]]), json.dumps({"closed": True}))["guid"]
    converted = call("convert_shapes", json.dumps([shape]), level().GlobalId, "slab")
    assert converted["ok"] and converted["count"] == 1
    assert abs(ifcopenshell.util.placement.get_local_placement(
        b._model.by_guid(converted["created"][0]).ObjectPlacement)[2, 2]) < 1e-6
    assert call("undo")["ok"]


def _new_wall_project():
    assert call("new_project", "Sketch host")["ok"]
    storey = b._model.by_type("IfcBuildingStorey")[0]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", storey.GlobalId, wall_type, "0", "0", "5", "0", "3.0")["guid"]
    return storey, wall


def test_a_named_work_plane_saves_lists_and_starts_a_sketch(house):
    saved = call("save_work_plane", "Facade grid", json.dumps([1, 2, 3]), json.dumps([0, 1, 0]))
    assert saved["ok"], saved
    assert saved["id"] == "facade-grid"
    listed = call("work_planes")["work_planes"]
    assert any(p["id"] == saved["id"] and p["name"] == "Facade grid" for p in listed)
    r = call("create_sketch", "On the grid", "0", "named", "", "", "", "", "", saved["id"])
    assert r["ok"], r
    assert r["plane"]["source"] == "named"
    assert r["plane"]["origin"] == [1, 2, 3]
    assert r["plane"]["name"] == "Facade grid"
    assert abs(r["plane"]["normal"][1] - 1.0) < 1e-9
    assert call("delete_work_plane", saved["id"])["ok"]
    assert not any(p["id"] == saved["id"] for p in call("work_planes")["work_planes"])
    assert call("delete_sketch", r["guid"])["ok"]


def test_a_named_work_plane_keeps_its_frame_and_refuses_bad_input(house):
    assert not call("save_work_plane", "", json.dumps([0, 0, 0]), "")["ok"]
    assert not call("save_work_plane", "Bad normal", json.dumps([0, 0, 0]), json.dumps([0, 0, 0]))["ok"]
    saved = call("save_work_plane", "Tilted frame", json.dumps([0, 0, 2]), json.dumps([0, 0, 1]),
                 json.dumps([0, 1, 0]), json.dumps([-1, 0, 0]))
    assert saved["ok"], saved
    assert saved["plane"]["x"] == [0, 1, 0]
    assert saved["plane"]["y"] == [-1, 0, 0]
    r = call("create_sketch", "Tilted sketch", "0", "named", "", "", "", "", "", saved["id"])
    assert r["ok"], r
    assert r["plane"]["x"] == [0, 1, 0]
    assert r["plane"]["y"] == [-1, 0, 0]
    assert not call("create_sketch", "No such plane", "0", "named", "", "", "", "", "", "missing")["ok"]
    assert call("delete_work_plane", saved["id"])["ok"]
    assert not call("delete_work_plane", saved["id"])["ok"]
    assert call("delete_sketch", r["guid"])["ok"]


def test_pick_lines_traces_a_wall_and_a_slab_onto_a_sketch(house):
    storey, wall = _new_wall_project()
    r = call("create_sketch", "Picked lines", "0", "level")
    assert r["ok"], r
    picked = call("pick_lines", r["guid"], json.dumps([wall]))
    assert picked["ok"], picked
    assert picked["count"] == 1
    line = b._model.by_guid(picked["created"][0])
    assert line.is_a("IfcAnnotation") and line.ObjectType == "LINE"
    points = b._model.by_guid(picked["created"][0]).ObjectPlacement
    assert points is not None
    assert not call("pick_lines", r["guid"], json.dumps(["missing"]))["ok"]
    assert not call("pick_lines", level().GlobalId, json.dumps([wall]))["ok"]  # not a sketch
    assert call("undo")["ok"]
    assert call("delete_sketch", r["guid"])["ok"]


def test_updating_a_sketch_rebuilds_its_walls_in_one_step(house):
    level_guid = level().GlobalId
    r = call("create_sketch", "Update sketch", "0", "level")
    assert r["ok"], r
    guid = r["guid"]
    assert call("add_drafting", guid, "line", json.dumps([[0, 0], [4, 0]]))["ok"]
    first = call("convert_sketch", guid, level_guid, "walls", "3.0")
    assert first["ok"], first
    assert first["count"] == 1
    before = len(b._model.by_type("IfcWall"))
    assert call("add_drafting", guid, "line", json.dumps([[0, 2], [4, 2]]))["ok"]
    updated = call("update_sketch", guid)
    assert updated["ok"], updated
    assert updated["count"] == 2
    assert len(b._model.by_type("IfcWall")) == before + 1
    assert call("undo")["ok"]  # one step back to the first conversion
    assert len(b._model.by_type("IfcWall")) == before
    assert call("delete_sketch", guid)["ok"]


def test_updating_a_sketch_that_was_never_converted_fails(house):
    r = call("create_sketch", "Never converted", "0", "level")
    assert r["ok"], r
    assert not call("update_sketch", r["guid"])["ok"]
    assert call("delete_sketch", r["guid"])["ok"]


def test_a_closed_loop_on_a_wall_face_becomes_an_opening(house):
    storey, wall = _new_wall_project()
    r = call("create_sketch", "Opening", "0", "face", json.dumps([0, 1, 0]), json.dumps([0, 0, 0]), wall)
    assert r["ok"], r
    assert r["plane"]["host"] == wall
    assert call("add_drafting", r["guid"], "polyline",
                json.dumps([[1, 0], [2, 0], [2, 1], [1, 1]]), json.dumps({"closed": True}))["ok"]
    converted = call("convert_sketch", r["guid"], storey.GlobalId, "opening")
    assert converted["ok"], converted
    assert converted["count"] == 1
    host = b._model.by_guid(wall)
    assert len(host.HasOpenings or []) == 1
    assert call("undo")["ok"]
    assert len(b._model.by_guid(wall).HasOpenings or []) == 0
    assert call("sketches")["sketches"][0]["guid"] == r["guid"]


def test_a_closed_loop_on_a_horizontal_sketch_becomes_a_ceiling(house):
    assert call("new_project", "Sketch ceiling")["ok"]
    storey = b._model.by_type("IfcBuildingStorey")[0]
    r = call("create_sketch", "Ceiling sketch", "2.7", "level")
    assert r["ok"], r
    assert call("add_drafting", r["guid"], "polyline",
                json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]), json.dumps({"closed": True}))["ok"]
    before = len(b._model.by_type("IfcCovering"))
    converted = call("convert_sketch", r["guid"], storey.GlobalId, "ceiling")
    assert converted["ok"], converted
    assert converted["count"] == 1
    ceiling = b._model.by_guid(converted["created"][0])
    assert ceiling.is_a("IfcCovering") and ceiling.PredefinedType == "CEILING"
    assert len(b._model.by_type("IfcCovering")) == before + 1
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcCovering")) == before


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


def test_selected_worksheet_lines_convert_to_walls(house):
    ws = call("create_worksheet", "Free lines")["guid"]
    line = call("add_drafting", ws, "line", json.dumps([[0, 0], [5, 0]]))["guid"]
    poly = call("add_drafting", ws, "polyline", json.dumps([[5, 0], [5, 4], [0, 4], [0, 0]]),
                json.dumps({"closed": True}))["guid"]
    before = len(b._model.by_type("IfcWall"))
    converted = call("convert_shapes", json.dumps([line, poly]), level().GlobalId, "walls", "3.0")
    assert converted["ok"], converted
    assert converted["count"] == 5 and converted["offset"] == 0.0
    assert len(b._model.by_type("IfcWall")) == before + 5
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcWall")) == before
    assert call("worksheets")["worksheets"][0]["guid"] == ws


def test_selected_closed_shapes_convert_to_a_slab(house):
    level_guid = level().GlobalId
    shape = call("add_drafting", level_guid, "polyline",
                 json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]), json.dumps({"closed": True}))["guid"]
    before = len(b._model.by_type("IfcSlab"))
    converted = call("convert_shapes", json.dumps([shape]), level_guid, "slab")
    assert converted["ok"], converted
    assert converted["count"] == 1
    assert len(b._model.by_type("IfcSlab")) == before + 1
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcSlab")) == before


def test_convert_shapes_refuses_mixed_levels_and_non_2d(house):
    level_guid = level().GlobalId
    ws = call("create_worksheet", "Mixed")["guid"]
    a = call("add_drafting", level_guid, "line", json.dumps([[0, 0], [2, 0]]))["guid"]
    b2 = call("add_drafting", ws, "line", json.dumps([[0, 0], [2, 0]]))["guid"]
    mixed = call("convert_shapes", json.dumps([a, b2]), level_guid, "walls")
    assert not mixed["ok"] and "one level" in mixed["error"]
    wall = b._model.by_type("IfcWall")[0].GlobalId
    non2d = call("convert_shapes", json.dumps([wall]), level_guid, "walls")
    assert not non2d["ok"] and "2D" in non2d["error"]


def test_a_grid_axis_becomes_a_work_plane(house):
    assert call("add_grid_axis", level().GlobalId, 5, 0, 5, 10, "A")["ok"]
    r = call("grid_work_plane", level().GlobalId, "A", "Grid A")
    assert r["ok"], r
    assert r["plane"]["origin"] == [5, 0, 0]
    assert r["plane"]["x"] == [0, 1, 0]
    assert abs(r["plane"]["normal"][0] - 1.0) < 1e-9
    assert any(p["id"] == r["id"] for p in call("work_planes")["work_planes"])
    assert not call("grid_work_plane", level().GlobalId, "Z", "")["ok"]
    assert call("delete_work_plane", r["id"])["ok"]
