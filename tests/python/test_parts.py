# SPDX-License-Identifier: GPL-3.0-or-later
"""W4.3: divide a straight wall or a slab into IfcBuildingElementPart slices."""
import json

import ifcopenshell.util.representation
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Parts")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", l1, wall_type, 0, 0, 9, 0, 3.0)["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", l1, slab_type, json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.0)["guid"]
    return {"l1": l1, "wall": wall, "slab": slab}


def _parts(element):
    return [o for rel in (element.IsDecomposedBy or ())
            for o in rel.RelatedObjects if o.is_a("IfcBuildingElementPart")]


def test_a_wall_divides_into_parts_and_merges_back(project):
    r = call("divide_parts", json.dumps([project["wall"]]), "3")
    assert r["ok"], r
    assert r["count"] == 3
    wall = b._model.by_guid(project["wall"])
    assert len(_parts(wall)) == 3
    assert all(rep.RepresentationIdentifier != "Body" for rep in wall.Representation.Representations)
    listed = call("parts")["parts"]
    assert listed[0]["guid"] == project["wall"] and listed[0]["count"] == 3
    assert call("merge_parts", project["wall"])["ok"]
    wall = b._model.by_guid(project["wall"])
    assert any(rep.RepresentationIdentifier == "Body" for rep in wall.Representation.Representations)
    assert not _parts(wall)
    assert not call("parts")["parts"]


def test_a_slab_divides_into_strips_and_undo_restores_it(project):
    r = call("divide_parts", json.dumps([project["slab"]]), "2", "x")
    assert r["ok"], r
    assert r["count"] == 2
    assert call("parts")["parts"][0]["axis"] == "x"
    assert call("undo")["ok"]
    assert not call("parts")["parts"]
    slab = b._model.by_guid(project["slab"])
    assert any(rep.RepresentationIdentifier == "Body" for rep in slab.Representation.Representations)


def test_parts_refuse_bad_input(project):
    assert not call("divide_parts", json.dumps([project["wall"]]), "1")["ok"]
    assert not call("divide_parts", json.dumps([project["wall"]]), "2", "z")["ok"]
    assert not call("divide_parts", json.dumps([project["l1"]]), "2")["ok"]
    assert not call("divide_parts", "[]", "2")["ok"]


def test_parts_appear_in_the_parts_schedule_and_can_be_tagged(project):
    r = call("divide_parts", json.dumps([project["wall"]]), "2")
    assert r["ok"], r
    from kimbim import schedules

    data = schedules.compute("parts")
    assert data["ok"], data
    assert data["count"] == 2
    part = b._model.by_guid(r["created"][0])
    t = call("add_tag", part.GlobalId, json.dumps({"style": "part"}))
    assert t["ok"], t
    shown = {a["guid"]: a for a in call("annotations", project["l1"])["annotations"]}
    assert shown[t["guid"]]["text"] == part.Name
    assert call("tag_styles")["styles"]["part"]["name"] == "Part tag"


def test_parts_visibility_toggles_the_original_body(project):
    r = call("divide_parts", json.dumps([project["wall"]]), "2")
    assert r["ok"], r
    wall = b._model.by_guid(project["wall"])
    part = b._model.by_guid(r["created"][0])
    assert all(rep.RepresentationIdentifier != "Body" for rep in wall.Representation.Representations)
    assert call("set_parts_visible", project["wall"], "false")["ok"]
    assert any(rep.RepresentationIdentifier == "Body" for rep in wall.Representation.Representations)
    assert all(rep.RepresentationIdentifier != "Body" for rep in part.Representation.Representations)
    assert call("set_parts_visible", project["wall"], "true")["ok"]
    assert all(rep.RepresentationIdentifier != "Body" for rep in wall.Representation.Representations)
    assert any(rep.RepresentationIdentifier == "Body" for rep in part.Representation.Representations)
    assert call("parts")["parts"][0]["show_parts"] is True
