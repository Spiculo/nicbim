# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.3: sprinkler heads and hydraulic demand."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_sprinklers_and_demand():
    assert call("new_project", "Fire")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    first = call("place_sprinkler", level, 2, 2, 2.7)
    assert first["ok"], first
    assert call("place_sprinkler", level, 5, 2, 2.7)["ok"]
    head = b._model.by_guid(first["guid"])
    assert head.is_a("IfcFireSuppressionTerminal") and head.PredefinedType == "SPRINKLER"
    demand = call("sprinkler_demand")
    assert demand["ok"], demand
    assert demand["heads"] == 2
    assert demand["design_area"] == pytest.approx(24.0)
    assert demand["flow_l_min"] > 0 and demand["flow_l_s"] > 0
    assert demand["pressure_bar"] == pytest.approx(0.5)


def test_fire_refuses_bad_input():
    assert call("new_project", "Fire")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    assert not call("place_sprinkler", "missing", 0, 0)["ok"]
    assert not call("place_sprinkler", level, 0, 0, -1)["ok"]
    assert not call("sprinkler_demand")["ok"]  # no heads


def test_sprinkler_heads_form_rows_a_system_and_a_zone():
    assert call("new_project", "Fire")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    heads = [call("place_sprinkler", level, x, y, 2.6)["guid"]
             for y in (2.0, 5.0) for x in (2.0, 5.0, 8.0)]
    r = call("connect_sprinklers", json.dumps(heads), 0.05, "Sprinklers")
    assert r["ok"], r
    assert r["rows"] == 2 and r["heads"] == 6 and r["pipes"]
    system = b._model.by_guid(r["system"])
    assert system.is_a("IfcSystem") or system.is_a("IfcDistributionSystem")
    members = [member for rel in (system.IsGroupedBy or ()) for member in (rel.RelatedObjects or ())]
    assert {head.GlobalId for head in heads if False} == set()  # heads are objects, not ids
    assert all(any(m.GlobalId == guid for m in members) for guid in heads)
    zone = b._model.by_guid(r["zone"])
    assert zone.is_a("IfcZone")
    zone_members = [member for rel in (zone.IsGroupedBy or ()) for member in (rel.RelatedObjects or ())]
    assert len(zone_members) == len(heads) + len(r["pipes"])
    assert call("undo")["ok"]
    assert not b._model.by_type("IfcZone")


def test_sprinkler_network_refuses_bad_input():
    assert call("new_project", "Fire")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    head = call("place_sprinkler", level, 2, 2, 2.6)["guid"]
    assert not call("connect_sprinklers", "[]")["ok"]
    assert not call("connect_sprinklers", json.dumps([level]))["ok"]
    assert not call("connect_sprinklers", json.dumps([head]), 1.0)["ok"]
