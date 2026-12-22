# SPDX-License-Identifier: GPL-3.0-or-later
"""W4.1: assemblies group selected elements of one level into an IfcElementAssembly."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "Assembly")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    walls = [call("create_wall", l1, wall_type, x, 0, x + 3, 0, 3.0)["guid"] for x in (0, 4)]
    return {"l1": l1, "walls": walls, "type": wall_type}


def test_an_assembly_groups_elements_and_lists_them(flat):
    r = call("create_assembly", "Frame", json.dumps(flat["walls"]))
    assert r["ok"], r
    assembly = b._model.by_guid(r["guid"])
    assert assembly.is_a("IfcElementAssembly") and assembly.Name == "Frame"
    assert {m.GlobalId for m in assembly.IsDecomposedBy[0].RelatedObjects} == set(flat["walls"])
    listed = call("assemblies")["assemblies"]
    assert listed[0]["name"] == "Frame" and listed[0]["count"] == 2
    assert {m["guid"] for m in listed[0]["members"]} == set(flat["walls"])
    assert listed[0]["volume"] > 0
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcElementAssembly")
    assert len(b._model.by_type("IfcWall")) == 2


def test_an_assembly_needs_elements_of_one_level(flat):
    l2 = call("add_storey", "Level 2", 3.0)["guid"]
    other = call("create_wall", l2, flat["type"], 0, 0, 3, 0, 3.0)["guid"]
    assert not call("create_assembly", "Mixed", json.dumps([flat["walls"][0], other]))["ok"]
    assert not call("create_assembly", "", json.dumps(flat["walls"]))["ok"]
    assert not call("create_assembly", "Empty", "[]")["ok"]
    assert not call("create_assembly", "Not a wall", json.dumps([flat["l1"]]))["ok"]


def test_deleting_an_assembly_keeps_or_removes_its_members(flat):
    r = call("create_assembly", "Frame", json.dumps(flat["walls"]))
    assert r["ok"]
    assert call("delete_assembly", r["guid"], "true")["ok"]
    assert len(b._model.by_type("IfcWall")) == 2
    assert not b._model.by_type("IfcElementAssembly")
    assert call("undo")["ok"]
    assert b._model.by_type("IfcElementAssembly")
    assert call("delete_assembly", r["guid"], "false")["ok"]
    assert len(b._model.by_type("IfcWall")) == 0
    assert not b._model.by_type("IfcElementAssembly")


def test_assembly_views_are_created_and_listed(flat):
    r = call("create_assembly", "Frame", json.dumps(flat["walls"]))
    assert r["ok"], r
    views = call("create_assembly_views", r["guid"])
    assert views["ok"], views
    assert views["count"] == 4
    names = {b._model.by_guid(g).Name for g in views["views"]}
    assert names == {"Frame Plan", "Frame Section", "Frame Elevation", "Frame 3D"}
    listed = call("assembly_views", r["guid"])["views"]
    assert {v["guid"] for v in listed} == set(views["views"])
    assert call("undo")["ok"]
    assert not call("assembly_views", r["guid"])["views"]


def test_assembly_bom_and_part_marks(flat):
    r = call("create_assembly", "Frame", json.dumps(flat["walls"]))
    assert r["ok"], r
    bom = call("assembly_bom", r["guid"])
    assert bom["ok"], bom
    assert bom["count"] == 2
    assert bom["rows"][0]["count"] == 2 and bom["rows"][0]["quantity"] > 0
    assert call("divide_parts", json.dumps(flat["walls"]), "2")["ok"]
    marks = call("mark_parts", r["guid"], "P")
    assert marks["ok"], marks
    assert marks["count"] == 4
    assert set(marks["marks"].values()) == {"P1", "P2", "P3", "P4"}
    assert b._model.by_guid(next(iter(marks["marks"]))).Tag in {"P1", "P2", "P3", "P4"}
    assert not call("mark_parts", flat["walls"][0])["ok"]  # not an assembly


def test_an_assembly_sheet_places_its_views(flat):
    r = call("create_assembly", "Frame", json.dumps(flat["walls"]))
    assert r["ok"], r
    sheet = call("create_assembly_sheet", r["guid"], "A2")
    assert sheet["ok"], sheet
    assert sheet["views"] == 4 and sheet["tables"] == 1 and sheet["paper"] == "A2"
    info = next(s for s in call("sheets")["sheets"] if s["number"] == sheet["sheet"])
    assert info["paper"] == "A2" and len(info["views"]) == 4 and info["has_tables"]
    title = info["title_block"]["fields"]["title"]
    assert title == "Frame Assembly"
    svg = call("sheet_svg", sheet["sheet"])["svg"]
    assert "Bill of materials" in svg and "Quantity" in svg
    assert call("undo")["ok"]  # views, sheet, placements and title block in one step
    assert not call("sheets")["sheets"]
    assert not call("assembly_views", r["guid"])["views"]
    assert not call("create_assembly_sheet", flat["walls"][0])["ok"]
