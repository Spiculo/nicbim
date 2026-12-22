# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.4: key schedules assign shared property values to elements and label them with the key."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "Keys")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    walls = [call("create_wall", l1, wall_type, x, 0, x + 3, 0, 3.0)["guid"] for x in (0, 4)]
    return {"l1": l1, "walls": walls}


def test_a_key_applies_shared_values_and_labels_the_elements(flat):
    r = call("save_key_schedule", "walls", "Wall keys", json.dumps({
        "Fire wall": {"Pset_WallCommon": {"FireRating": "EI60", "IsExternal": True}},
        "Partition": {"Pset_WallCommon": {"FireRating": "EI30", "IsExternal": False}}}))
    assert r["ok"], r
    listed = call("key_schedules")["schedules"]
    assert listed["walls"]["name"] == "Wall keys" and len(listed["walls"]["keys"]) == 2
    applied = call("apply_key", "walls", "Fire wall", json.dumps([flat["walls"][0]]))
    assert applied["ok"], applied
    assert applied["count"] == 1
    wall = b._model.by_guid(flat["walls"][0])
    assert ifcopenshell.util.element.get_pset(wall, "Pset_WallCommon")["FireRating"] == "EI60"
    key = ifcopenshell.util.element.get_pset(wall, "KIMBIM_Key")
    assert key["Key"] == "Fire wall" and key["Schedule"] == "Wall keys"
    assert call("undo")["ok"]
    assert ifcopenshell.util.element.get_pset(b._model.by_guid(flat["walls"][0]), "KIMBIM_Key") is None


def test_clearing_a_key_keeps_the_values(flat):
    assert call("save_key_schedule", "walls", "Wall keys", json.dumps({
        "Fire wall": {"Pset_WallCommon": {"FireRating": "EI60"}}}))["ok"]
    assert call("apply_key", "walls", "Fire wall", json.dumps(flat["walls"]))["ok"]
    assert call("clear_key", json.dumps(flat["walls"]))["ok"]
    wall = b._model.by_guid(flat["walls"][0])
    assert ifcopenshell.util.element.get_pset(wall, "KIMBIM_Key") is None
    assert ifcopenshell.util.element.get_pset(wall, "Pset_WallCommon")["FireRating"] == "EI60"


def test_keys_refuse_bad_input(flat):
    assert not call("save_key_schedule", "", "Name", "{}")["ok"]
    assert not call("save_key_schedule", "x", "Name", "[]")["ok"]
    assert not call("save_key_schedule", "x", "Name", json.dumps({"": {}}))["ok"]
    assert not call("apply_key", "missing", "key", json.dumps(flat["walls"]))["ok"]
    assert not call("delete_key_schedule", "missing")["ok"]
