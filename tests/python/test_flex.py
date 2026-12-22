# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.2: flexible duct and pipe runs."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Flex")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_a_flex_duct_is_one_smooth_segment_with_ports(level):
    points = [[0, 0, 2.5], [2, 1.5, 2.5], [4, 0, 2.5]]
    r = call("create_flex_run3d", level, "duct", json.dumps(points), 0.3)
    assert r["ok"], r
    duct = b._model.by_guid(r["guid"])
    assert duct.is_a("IfcDuctSegment") or duct.is_a("IfcFlowSegment")
    if b._model.schema != "IFC2X3":
        assert duct.PredefinedType == "FLEXIBLESEGMENT"
    assert duct.Representation is not None
    assert len(ifcopenshell.util.system.get_ports(duct)) == 2
    assert r["length"] > 4.0  # smoothing bends the run
    assert r["points"] > 3
    pset = ifcopenshell.util.element.get_pset(duct, "KIMBIM_MEP")
    assert pset["Flex"] is True and pset["Kind"] == "duct"
    assert call("undo")["ok"]
    assert not any(e.GlobalId == r["guid"] for e in b._model.by_type("IfcElement"))


def test_a_flex_pipe_and_system(level):
    system = call("create_mep_system", "Heating", "hot_water")
    assert system["ok"], system
    r = call("create_flex_run3d", level, "pipe", json.dumps([[0, 0, 0.5], [3, 0, 0.5]]), 0.05,
             "Heating")
    assert r["ok"], r
    pipe = b._model.by_guid(r["guid"])
    assert pipe.is_a("IfcPipeSegment") or pipe.is_a("IfcFlowSegment")
    group = b._model.by_guid(system["guid"])
    members = [member for rel in (group.IsGroupedBy or ()) for member in (rel.RelatedObjects or ())]
    assert pipe in members


def test_flex_runs_refuse_bad_input(level):
    assert not call("create_flex_run3d", level, "cable_tray", json.dumps([[0, 0, 0], [1, 0, 0]]))["ok"]
    assert not call("create_flex_run3d", level, "duct", json.dumps([[0, 0, 0]]))["ok"]
    assert not call("create_flex_run3d", level, "duct", json.dumps([[0, 0, 0], [1, 0, 0]]), 0.0)["ok"]
    assert not call("create_flex_run3d", "missing", "duct", json.dumps([[0, 0, 0], [1, 0, 0]]))["ok"]
