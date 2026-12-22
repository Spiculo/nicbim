# SPDX-License-Identifier: GPL-3.0-or-later
"""Curving a placed straight wall and straightening it again (W16.5 first part)."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b
from kimbim import authoring as A
from kimbim import curved_walls, layers, renovation


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Curves")["ok"]
    level = b._model.by_type("IfcBuildingStorey")[0]
    wall_type = call("wall_types")["types"][0]
    return level.GlobalId, wall_type["guid"]


def wall(level, wall_type, p1=(0, 0), p2=(5, 0)):
    r = call("create_wall", level, wall_type, str(p1[0]), str(p1[1]), str(p2[0]), str(p2[1]), "3.0")
    assert r["ok"], r
    return r["guid"]


def test_curve_and_straighten_keep_settings_and_are_one_step(project):
    level, wall_type = project
    guid = wall(level, wall_type)

    def name_it():
        w = b._model.by_guid(guid)
        w.Name, w.Tag = "Curved test", "W1"
        return 1

    assert b._run(name_it)["ok"]
    assert call("set_property", json.dumps([guid]), "Pset_WallCommon", "IsExternal", "true")["ok"]
    assert call("set_property", json.dumps([guid]), "Custom", "Rating", '"EI60"')["ok"]
    assert call("create_layer", "Walls")["ok"]
    assert call("assign_layer", json.dumps([guid]), "Walls")["ok"]
    assert call("set_status", json.dumps([guid]), "existing")["ok"]

    curved = call("curve_wall", guid, "10", "left")
    assert curved["ok"], curved
    assert curved["sagitta"] == pytest.approx(0.317542, abs=1e-5)
    new = b._model.by_guid(curved["guid"])
    assert curved_walls.is_curved(new)
    assert new.Name == "Curved test" and new.Tag == "W1"
    assert ifcopenshell.util.element.get_pset(new, "Pset_WallCommon")["IsExternal"] is True
    assert ifcopenshell.util.element.get_pset(new, "Custom")["Rating"] == "EI60"
    assert layers.element_layer(new).Name == "Walls"
    assert renovation.status_of(new) == "existing"
    assert A._wall_height(new) == pytest.approx(3.0)
    with pytest.raises(RuntimeError):
        b._model.by_guid(guid)

    # One undo restores the old wall and removes the curved one.
    assert call("undo")["ok"]
    old = b._model.by_guid(guid)
    assert not curved_walls.is_curved(old) and old.Name == "Curved test"
    with pytest.raises(RuntimeError):
        b._model.by_guid(curved["guid"])

    # Curve again, then straighten: the same settings come back on a straight wall.
    curved = call("curve_wall", guid, "10", "left")
    assert curved["ok"], curved
    straight = call("straighten_wall", curved["guid"])
    assert straight["ok"], straight
    back = b._model.by_guid(straight["guid"])
    assert not curved_walls.is_curved(back)
    assert back.Name == "Curved test" and back.Tag == "W1"
    assert ifcopenshell.util.element.get_pset(back, "Custom")["Rating"] == "EI60"
    assert call("undo")["ok"]
    assert curved_walls.is_curved(b._model.by_guid(curved["guid"]))


def test_a_radius_must_be_more_than_half_the_wall(project):
    level, wall_type = project
    guid = wall(level, wall_type, (0, 0), (6, 0))
    bad = call("curve_wall", guid, "3", "left")
    assert not bad["ok"] and "half" in bad["error"]
    bad = call("curve_wall", guid, "4", "sideways")
    assert not bad["ok"] and "side" in bad["error"]


def test_a_wall_with_openings_is_refused(project):
    level, wall_type = project
    guid = wall(level, wall_type)
    r = call("create_wall_opening", guid, "2.5", "1.0", "2.1", "0")
    assert r["ok"], r
    refused = call("curve_wall", guid, "10", "left")
    assert not refused["ok"] and "doors or windows" in refused["error"]


def test_curving_keeps_the_join_to_the_next_wall(project):
    level, wall_type = project
    first = wall(level, wall_type, (0, 0), (5, 0))
    second = call("create_wall", level, wall_type, "5", "0", "5", "5", "3.0", first, "")["guid"]
    assert second
    curved = call("curve_wall", first, "10", "left")
    assert curved["ok"], curved
    new = b._model.by_guid(curved["guid"])
    neighbours = {j["wall"] for j in curved_walls.arc_joins(new)}
    neighbours |= {rel.RelatedElement.GlobalId if rel.RelatingElement == new else rel.RelatingElement.GlobalId
                   for rel in list(new.ConnectedTo or ()) + list(new.ConnectedFrom or ())
                   if rel.is_a("IfcRelConnectsPathElements")}
    assert second in neighbours
    assert call("undo")["ok"]
    assert b._model.by_guid(first).GlobalId == first


def test_straighten_refuses_a_straight_wall(project):
    level, wall_type = project
    guid = wall(level, wall_type)
    r = call("straighten_wall", guid)
    assert not r["ok"] and "already straight" in r["error"]
