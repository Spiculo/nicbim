# SPDX-License-Identifier: GPL-3.0-or-later
"""W12.5: paint a planar face with a thin IfcPlate and a building material."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Paint")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", l1, wall_type, 0, 0, 9, 0, 3.0)["guid"]
    assert call("add_standard_materials")["ok"]
    return {"l1": l1, "wall": wall}


def test_paint_a_wall_face_and_remove_it(project):
    r = call("paint_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0, "Brick")
    assert r["ok"], r
    plate = b._model.by_guid(r["guid"])
    assert plate.is_a("IfcPlate") and plate.Name == "Paint Brick"
    assert ifcopenshell.util.element.get_pset(plate, "KIMBIM_Paint")["Host"] == project["wall"]
    assert ifcopenshell.util.element.get_material(plate) is not None
    listed = call("painted_faces")["painted"]
    assert listed[0]["guid"] == r["guid"] and listed[0]["material"] == "Brick"
    assert call("unpaint", r["guid"])["ok"]
    assert not call("painted_faces")["painted"]
    assert call("undo")["ok"]
    assert call("painted_faces")["painted"][0]["guid"] == r["guid"]


def test_paint_refuses_a_bad_material_or_face(project):
    assert not call("paint_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0, "No such material")["ok"]
    assert not call("paint_face", project["l1"], 2, 0.1, 1.5, 0, 1, 0, "Brick")["ok"]
    assert not call("paint_face", project["wall"], 2, 9, 1.5, 0, 1, 0, "Brick")["ok"]


def test_split_face_into_two_painted_regions(project):
    r = call("split_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0,
             4.5, 0.1, 0.5, 4.5, 0.1, 2.5, "Brick", "Plaster")
    assert r["ok"], r
    assert len(r["guids"]) == 2 and r["materials"] == ["Brick", "Plaster"]
    assert r["areas"][0] > 0 and r["areas"][1] > 0
    assert r["areas"][0] + r["areas"][1] == pytest.approx(27.0, abs=0.1)
    listed = call("painted_faces")["painted"]
    assert {row["region"] for row in listed} == {"A", "B"}
    assert {row["material"] for row in listed} == {"Brick", "Plaster"}
    for guid, material in zip(r["guids"], ("Brick", "Plaster")):
        plate = b._model.by_guid(guid)
        assert ifcopenshell.util.element.get_pset(plate, "KIMBIM_Paint")["Host"] == project["wall"]
        assert ifcopenshell.util.element.get_material(plate) is not None
    assert call("undo")["ok"]  # both regions in one step
    assert not call("painted_faces")["painted"]
    assert not call("split_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0,
                    4.5, 0.1, 1.5, 4.5, 0.1, 1.5, "Brick", "Plaster")["ok"]
    assert not call("split_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0,
                    4.5, 0.1, 0.5, 4.5, 0.1, 2.5, "Brick", "No such material")["ok"]
