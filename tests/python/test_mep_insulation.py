# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.2: insulation on MEP runs."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Insulation")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    duct = call("create_mep_segment3d", l1, "duct", 0, 0, 2.7, 5, 0, 2.7, 0.4, 0.3)["guid"]
    return {"l1": l1, "duct": duct}


def test_insulation_is_stored_and_shown_in_the_schedule(project):
    r = call("set_insulation", json.dumps([project["duct"]]), 0.05, "Rock wool")
    assert r["ok"], r
    duct = b._model.by_guid(project["duct"])
    data = ifcopenshell.util.element.get_pset(duct, "KIMBIM_MEP")
    assert data["InsulationThickness"] == pytest.approx(0.05)
    assert data["InsulationMaterial"] == "Rock wool"
    from kimbim import schedules

    rows = schedules.compute("ducts")["rows"]
    assert rows and rows[0]["values"][rows[0]["values"].index(0.05)] == pytest.approx(0.05)
    assert call("set_insulation", json.dumps([project["duct"]]), 0, "")["ok"]
    assert ifcopenshell.util.element.get_pset(duct, "KIMBIM_MEP")["InsulationThickness"] == 0


def test_insulation_refuses_bad_input(project):
    assert not call("set_insulation", "[]", 0.05)["ok"]
    assert not call("set_insulation", json.dumps([project["duct"]]), 2.0)["ok"]
    assert not call("set_insulation", json.dumps([project["l1"]]), 0.05)["ok"]
