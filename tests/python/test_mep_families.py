# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.1: authorable MEP families with ports and design values."""
import json

import ifcopenshell.util.element

from kimbim import app_bridge as b
from kimbim import mep


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


FAMILY = {
    "label": "Linear diffuser", "cls": "IfcAirTerminal", "predefined": "DIFFUSER",
    "role": "terminal", "z": 2.7, "size": [1.2, 0.2, 0.1],
    "ports": [{"system": "supply_air", "offset": [0.0, 0.0, 0.05], "direction": "SINK"}],
    "design": {"Flow": 0.0, "NeckDiameter": 0.15},
}


def test_an_authorable_mep_family_is_saved_placed_and_deleted():
    assert call("new_project", "MEP families")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    saved = call("save_mep_family", "linear_diffuser", json.dumps(FAMILY))
    assert saved["ok"], saved
    listed = call("mep_families")["families"]
    assert len(listed) == 1 and listed[0]["kind"] == "linear_diffuser"
    assert listed[0]["design"]["NeckDiameter"] == 0.15
    catalog = call("mep_catalogue")["kinds"]
    assert any(row["kind"] == "linear_diffuser" for row in catalog)
    placed = call("place_mep_terminal", "linear_diffuser", level, 1, 2)
    assert placed["ok"], placed
    element = b._model.by_guid(placed["guid"])
    assert element.is_a("IfcAirTerminal")
    design = ifcopenshell.util.element.get_pset(element, "KIMBIM_MEPDesign")
    assert design["Kind"] == "linear_diffuser" and design["NeckDiameter"] == 0.15
    ports = mep.port_points(element)
    assert ports and mep.port_kind(ports[0][0]) == "supply_air"
    assert call("delete_mep_family", "linear_diffuser")["ok"]
    assert call("mep_families")["families"] == []
    assert not call("place_mep_terminal", "linear_diffuser", level, 1, 2)["ok"]
    assert call("undo")["ok"]
    assert len(call("mep_families")["families"]) == 1
    assert call("place_mep_terminal", "linear_diffuser", level, 1, 2)["ok"]


def test_bad_mep_families_are_refused():
    assert call("new_project", "MEP families bad")["ok"]
    assert not call("save_mep_family", "supply_diffuser", json.dumps(FAMILY))["ok"]
    for change in ({"cls": "IfcWall"}, {"size": [1.2, 0.2]},
                   {"ports": [{"system": "unknown", "offset": [0, 0, 0]}]},
                   {"design": {"Flow": True}}, {"role": "wall"}, {"z": -1}):
        family = {**FAMILY, **change}
        assert not call("save_mep_family", "linear_diffuser", json.dumps(family))["ok"], change
    assert not call("delete_mep_family", "linear_diffuser")["ok"]
