# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.2: a diagonal mitre plate joins two curtain walls at a shared corner."""
import json

import ifcopenshell.util.element
import ifcopenshell.util.placement
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_mitre_plate_joins_two_curtain_walls():
    assert call("new_project", "Curtain mitres")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    first = call("create_curtain_wall", level, 0, 0, 6, 0, 3.0)["guid"]
    second = call("create_curtain_wall", level, 6, 0, 6, 4, 3.0)["guid"]
    mitre = call("create_mitre", first, second, 0.1, 0.02, "Steel")
    assert mitre["ok"], mitre
    assert mitre["point"] == [6.0, 0.0]
    assert mitre["direction"][0] == pytest.approx(-0.7071068, abs=1e-6)
    assert mitre["direction"][1] == pytest.approx(0.7071068, abs=1e-6)
    plate = b._model.by_guid(mitre["guid"])
    assert plate.is_a("IfcPlate") and plate.Representation is not None
    matrix = ifcopenshell.util.placement.get_local_placement(plate.ObjectPlacement)
    assert matrix[0][0] == pytest.approx(-0.7071068, abs=1e-6)
    data = ifcopenshell.util.element.get_pset(plate, "KIMBIM_CurtainMitre")
    assert data["WallA"] == first and data["WallB"] == second
    listed = call("curtain_mitres", first)["mitres"]
    assert len(listed) == 1 and listed[0]["size"] == pytest.approx(0.1)
    assert call("delete_mitre", mitre["guid"])["ok"]
    assert call("curtain_mitres")["mitres"] == []
    assert call("undo")["ok"]
    assert len(call("curtain_mitres")["mitres"]) == 1
    third = call("create_curtain_wall", level, 20, 20, 24, 20, 3.0)["guid"]
    assert not call("create_mitre", first, third)["ok"]
    assert not call("create_mitre", first, first)["ok"]
    collinear = call("create_curtain_wall", level, 6, 0, 12, 0, 3.0)["guid"]
    assert not call("create_mitre", first, collinear)["ok"]
    assert not call("create_mitre", first, second, 0.001)["ok"]
