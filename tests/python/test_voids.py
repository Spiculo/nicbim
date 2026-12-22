# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.4: rectangular wall voids."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def wall():
    assert call("new_project", "Voids")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    return call("create_wall", level, wall_type, 0, 0, 6, 0, 3.0)["guid"]


def test_a_void_cuts_a_wall_and_can_be_removed(wall):
    r = call("create_void", wall, 2.0, 0.1, 1.0, 1.0, 1.5, "Service void")
    assert r["ok"], r
    assert r["along"] == pytest.approx(2.0)
    opening = b._model.by_guid(r["guid"])
    assert opening.is_a("IfcOpeningElement")
    data = ifcopenshell.util.element.get_pset(opening, "KIMBIM_Void")
    assert data["Host"] == wall and data["Width"] == pytest.approx(1.0)
    assert call("voids", wall)["voids"][0]["guid"] == r["guid"]
    assert call("delete_void", r["guid"])["ok"]
    assert call("voids", wall)["voids"] == []
    assert call("undo")["ok"]
    assert call("voids", wall)["voids"][0]["guid"] == r["guid"]


def test_voids_refuse_bad_input(wall):
    assert not call("create_void", "missing", 2, 0, 1.0)["ok"]
    assert not call("create_void", wall, 20, 0, 1.0)["ok"]
    assert not call("create_void", wall, 2, 0, -1.0)["ok"]
    assert not call("create_void", wall, 2, 0, 1.0, 0.0)["ok"]
    assert not call("delete_void", wall)["ok"]
