# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.7: precast erection marks, segmented columns and joints."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Precast")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_a_segmented_precast_column_has_marks(level):
    column_type = call("column_types")["types"][0]["guid"]
    r = call("create_precast_column", level, column_type, 0, 0, 6.0, 2, "PC")
    assert r["ok"], r
    assert r["segments"] == 2 and r["marks"] == ["PC1", "PC2"]
    columns = [b._model.by_guid(guid) for guid in r["guids"]]
    assert all(column.is_a("IfcColumn") and column.Tag for column in columns)
    assert [column.Tag for column in columns] == ["PC1", "PC2"]
    schedule = call("precast_schedule", level)
    assert schedule["count"] == 2
    assert [row["mark"] for row in schedule["rows"]] == ["PC1", "PC2"]
    assert all(row["class"] == "IfcColumn" for row in schedule["rows"])


def test_precast_joint_and_mark(level):
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    marked = call("set_erection_mark", json.dumps([wall]), "W")
    assert marked["ok"], marked
    assert marked["marks"][0]["mark"] == "W1"
    assert b._model.by_guid(wall).Tag == "W1"
    joint = call("create_precast_joint", level, 2, 0, 3.0, 0.3, 0.2, 0.02, "Grout")
    assert joint["ok"], joint
    plate = b._model.by_guid(joint["guid"])
    assert plate.is_a("IfcPlate") and plate.Representation is not None
    assert ifcopenshell.util.element.get_material(plate) is not None
    assert call("delete_precast_joint", joint["guid"])["ok"]
    assert call("undo")["ok"]
    assert b._model.by_guid(joint["guid"]).is_a("IfcPlate")


def test_precast_refuses_bad_input(level):
    assert not call("set_erection_mark", "[]")["ok"]
    assert not call("create_precast_column", level, "missing", 0, 0, 3.0)["ok"]
    assert not call("create_precast_joint", "missing", 0, 0, 0)["ok"]
    assert not call("create_precast_joint", level, 0, 0, 0, 0.01, 0.2)["ok"]
    assert not call("delete_precast_joint", level)["ok"]


def test_precast_lifts_and_a_shop_drawing(level):
    column_type = call("column_types")["types"][0]["guid"]
    r = call("create_precast_column", level, column_type, 0, 0, 6.0, 2, "PC")
    guid = r["guids"][0]
    lift = call("add_lift", guid, 0, 0, 1.5, 25)
    assert lift["ok"], lift
    assert lift["index"] == 0
    listed = call("lifts", guid)
    assert listed["count"] == 1 and listed["lifts"][0]["capacity"] == 25
    assert not call("add_lift", "missing", 0, 0, 0)["ok"]
    sheet = call("create_precast_sheet", guid, "A3")
    assert sheet["ok"], sheet
    assert sheet["views"] == 3 and sheet["table"] == 1
    info = next(s for s in call("sheets")["sheets"] if s["number"] == sheet["sheet"])
    assert info["paper"] == "A3" and len(info["views"]) == 3 and info["has_tables"]
    svg = call("sheet_svg", sheet["sheet"])["svg"]
    assert "Precast schedule" in svg
    assert call("delete_lift", guid, 0)["ok"]
    assert call("lifts", guid)["count"] == 0
    assert call("undo")["ok"]
    assert call("lifts", guid)["count"] == 1
    assert call("undo")["ok"]  # the shop drawing
    assert not call("sheets")["sheets"]


def test_split_a_placed_precast_column(level):
    column_type = call("column_types")["types"][0]["guid"]
    r = call("create_precast_column", level, column_type, 0, 0, 6.0, 1, "PC")
    guid = r["guids"][0]
    split = call("split_precast", guid, 0, 0, 2.5)
    assert split["ok"], split
    assert len(split["guids"]) == 2
    assert split["heights"] == pytest.approx([2.5, 3.5])
    columns = b._model.by_type("IfcColumn")
    assert len(columns) == 2
    assert {column.Tag for column in columns} == set(split["marks"])
    assert call("undo")["ok"]
    assert len(b._model.by_type("IfcColumn")) == 1
    assert not call("split_precast", guid, 0, 0, 0.1)["ok"]
