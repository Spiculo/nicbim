# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.5: per-fitting K factors and the system browser."""
import json

import ifcopenshell.api.root
import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Fittings")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    assert call("create_mep_system", "Supply", "supply_air")["ok"]
    duct = call("create_mep_segment3d", l1, "duct", 0, 0, 2.7, 5, 0, 2.7, 0.4, 0.3, "Supply")["guid"]
    return {"l1": l1, "duct": duct}


def test_a_fitting_k_factor_is_stored_and_the_system_browser_lists_elements(project):
    fitting = ifcopenshell.api.root.create_entity(b._model, ifc_class="IfcDuctFitting")
    r = call("set_fitting_loss", fitting.GlobalId, 1.5)
    assert r["ok"], r
    data = ifcopenshell.util.element.get_pset(fitting, "KIMBIM_MEP")
    assert data["KFactor"] == pytest.approx(1.5)
    browser = call("system_browser", "Supply")
    assert browser["ok"], browser
    assert browser["system"] == "Supply"
    assert any(e["guid"] == project["duct"] for e in browser["elements"])
    assert not call("set_fitting_loss", project["duct"], 1.0)["ok"]  # a duct is not a fitting
    assert not call("set_fitting_loss", fitting.GlobalId, -1)["ok"]
