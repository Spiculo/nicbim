# SPDX-License-Identifier: GPL-3.0-or-later
"""W16.4: a picked face becomes a wall (vertical face) or a slab/roof (horizontal face)."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Faces")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", l1, wall_type, 0, 0, 9, 0, 3.0)["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", l1, slab_type, json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.0)["guid"]
    return {"l1": l1, "wall": wall, "slab": slab}


def test_a_vertical_face_becomes_a_wall_along_its_base(project):
    before = len(b._model.by_type("IfcWall"))
    r = call("wall_from_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0)
    assert r["ok"], r
    assert r["length"] == pytest.approx(9.0) and r["height"] == pytest.approx(3.0)
    assert len(b._model.by_type("IfcWall")) == before + 1
    wall = b._model.by_guid(r["guid"])
    assert wall.is_a("IfcWall")


def test_a_horizontal_face_becomes_a_slab_or_roof(project):
    before = len(b._model.by_type("IfcSlab"))
    r = call("slab_from_face", project["slab"], 2, 2, 0, 0, 0, 1, "slab")
    assert r["ok"], r
    assert r["area"] == pytest.approx(24.0)
    assert len(b._model.by_type("IfcSlab")) == before + 1
    roof = call("slab_from_face", project["slab"], 2, 2, 0, 0, 0, 1, "roof")
    assert roof["ok"], roof
    assert b._model.by_guid(roof["guid"]).is_a("IfcRoof")


def test_face_build_refuses_the_wrong_face_kind(project):
    assert not call("wall_from_face", project["slab"], 2, 2, 0, 0, 0, 1)["ok"]
    assert not call("slab_from_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0)["ok"]
    assert not call("wall_from_face", project["l1"], 2, 0.1, 1.5, 0, 1, 0)["ok"]


def test_a_vertical_face_becomes_a_curtain_wall(project):
    """W8.3: a picked vertical face becomes a curtain wall along its base."""
    r = call("curtain_from_face", project["wall"], 2, 0.1, 1.5, 0, 1, 0)
    assert r["ok"], r
    assert r["length"] == pytest.approx(9.0) and r["height"] == pytest.approx(3.0)
    wall = b._model.by_guid(r["guid"])
    assert wall.is_a("IfcCurtainWall")
    info = call("curtain_wall_info", r["guid"])
    assert info["height"] == pytest.approx(3.0) and info["spacing"] == pytest.approx(1.5)
    assert not call("curtain_from_face", project["slab"], 2, 2, 0, 0, 0, 1)["ok"]
    assert not call("curtain_from_face", project["l1"], 2, 0.1, 1.5, 0, 1, 0)["ok"]
