# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.3: shared parameter definitions applied to elements."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def wall():
    assert call("new_project", "Shared")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    return call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]


def test_a_shared_parameter_is_applied_and_removed(wall):
    saved = call("save_shared_parameter", "fire", "FireRating", "text", "Pset_Shared", "Fire")
    assert saved["ok"], saved
    listing = call("shared_parameters")["parameters"]
    assert listing[0]["id"] == "fire" and listing[0]["kind"] == "text"
    applied = call("apply_shared_parameter", json.dumps([wall]), "fire", json.dumps("60"))
    assert applied["ok"], applied
    assert applied["id"] == "fire"
    element = b._model.by_guid(wall)
    assert ifcopenshell.util.element.get_pset(element, "Pset_Shared")["FireRating"] == "60"
    assert not call("apply_shared_parameter", json.dumps([wall]), "fire", json.dumps(60))["ok"]
    assert call("remove_shared_parameter", json.dumps([wall]), "fire")["ok"]
    assert "FireRating" not in (ifcopenshell.util.element.get_pset(element, "Pset_Shared") or {})
    assert call("delete_shared_parameter", "fire")["ok"]
    assert call("shared_parameters")["parameters"] == []


def test_shared_parameters_refuse_bad_input(wall):
    assert not call("save_shared_parameter", "", "Name", "text", "Pset_Shared")["ok"]
    assert not call("save_shared_parameter", "x", "", "text", "Pset_Shared")["ok"]
    assert not call("save_shared_parameter", "x", "Name", "colour", "Pset_Shared")["ok"]
    assert not call("apply_shared_parameter", json.dumps([wall]), "missing", json.dumps("x"))["ok"]
    assert not call("delete_shared_parameter", "missing")["ok"]
