# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.4: two roofs that share an edge get a valley or ridge member."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_two_adjacent_roofs_join_at_their_shared_edge():
    assert call("new_project", "Roof joins")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    first = call("create_roof", level, json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]),
                 "flat", 0, 0.2, 0)["guid"]
    second = call("create_roof", level, json.dumps([[6, 0], [12, 0], [12, 4], [6, 4]]),
                  "flat", 0, 0.2, 0)["guid"]
    join = call("join_roofs", first, second, "valley", 0.15)
    assert join["ok"], join
    assert join["length"] == pytest.approx(4.0)
    assert join["point"] == pytest.approx([6.0, 2.0, 0.1])
    member = b._model.by_guid(join["guid"])
    assert member.is_a("IfcMember") and member.Representation is not None
    data = ifcopenshell.util.element.get_pset(member, "KIMBIM_RoofJoin")
    assert data["RoofA"] == first and data["RoofB"] == second and data["Kind"] == "valley"
    listed = call("roof_joins", first)["joins"]
    assert len(listed) == 1 and listed[0]["length"] == pytest.approx(4.0)
    assert call("delete_roof_join", join["guid"])["ok"]
    assert call("roof_joins")["joins"] == []
    assert call("undo")["ok"]
    assert len(call("roof_joins")["joins"]) == 1
    other = call("create_roof", level, json.dumps([[20, 20], [24, 20], [24, 24], [20, 24]]),
                 "flat", 0, 0.2, 0)["guid"]
    assert not call("join_roofs", first, other)["ok"]
    assert not call("join_roofs", first, first)["ok"]
    assert not call("join_roofs", first, second, "hip")["ok"]
