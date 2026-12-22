# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.4: a polygonal opening is cut through a roof and can be removed."""
import json

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_roof_openings_cut_and_delete():
    assert call("new_project", "Roof openings")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    roof = call("create_roof", level, json.dumps([[0, 0], [8, 0], [8, 6], [0, 6]]),
                "flat", 0, 0.2, 0)["guid"]
    r = call("create_roof_opening", roof, json.dumps([[2, 2], [4, 2], [4, 4], [2, 4]]))
    assert r["ok"], r
    assert r["area"] == 4.0
    opening = b._model.by_guid(r["guid"])
    assert opening.is_a("IfcOpeningElement")
    assert any(rel.RelatingBuildingElement.GlobalId == roof for rel in opening.VoidsElements)
    listed = call("roof_openings", roof)["openings"]
    assert len(listed) == 1 and listed[0]["host"] == roof
    assert call("delete_roof_opening", r["guid"])["ok"]
    assert call("roof_openings", roof)["openings"] == []
    assert call("undo")["ok"]
    assert len(call("roof_openings", roof)["openings"]) == 1
    assert not call("create_roof_opening", level, json.dumps([[0, 0], [1, 0], [1, 1]]))["ok"]
    assert not call("create_roof_opening", roof, json.dumps([[0, 0], [1, 0]]))["ok"]
    assert not call("create_roof_opening", roof, json.dumps([[20, 20], [21, 20], [21, 21]]))["ok"]
