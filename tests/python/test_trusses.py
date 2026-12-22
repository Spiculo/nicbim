# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.5: a parametric parallel-chord truss."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Trusses")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_a_truss_has_chords_webs_and_an_assembly(level):
    r = call("create_truss", level, 0, 0, 6, 0, 2.0, 4, 0.12, "Steel")
    assert r["ok"], r
    assert r["members"] == 2 + 3 + 4
    assembly = b._model.by_guid(r["guid"])
    assert assembly.is_a("IfcElementAssembly")
    members = [m for rel in (assembly.IsDecomposedBy or ()) for m in (rel.RelatedObjects or ())]
    assert len(members) == 9 and all(m.is_a("IfcMember") for m in members)
    assert sum(1 for m in members if m.Name == "Top chord") == 1
    assert sum(1 for m in members if (m.Name or "").startswith("Diagonal")) == 4
    assert all(ifcopenshell.util.element.get_material(m) is not None for m in members)
    data = ifcopenshell.util.element.get_pset(assembly, "KIMBIM_Truss")
    assert data["Span"] == pytest.approx(6.0) and data["Panels"] == 4
    listed = call("trusses", level)["trusses"]
    assert listed[0]["guid"] == r["guid"] and listed[0]["material"] == "Steel"
    assert call("delete_truss", r["guid"])["ok"]
    assert call("trusses", level)["trusses"] == []
    assert call("undo")["ok"]
    assert call("trusses", level)["trusses"][0]["guid"] == r["guid"]


def test_trusses_refuse_bad_input(level):
    assert not call("create_truss", "missing", 0, 0, 6, 0)["ok"]
    assert not call("create_truss", level, 0, 0, 0.2, 0)["ok"]
    assert not call("create_truss", level, 0, 0, 6, 0, 0.1, 4)["ok"]
    assert not call("create_truss", level, 0, 0, 6, 0, 2.0, 1)["ok"]
    assert not call("create_truss", level, 0, 0, 6, 0, 2.0, 4, 0.01)["ok"]
    assert not call("delete_truss", level)["ok"]


def test_truss_joints_and_point_loads(level):
    r = call("create_truss", level, 0, 0, 6, 0, 2.0, 4, 0.12, "Steel")
    joints = call("truss_joints", r["guid"])
    assert joints["ok"], joints
    assert joints["count"] == 10
    assert joints["joints"][0]["x"] == pytest.approx(0.0)
    assert joints["joints"][0]["z"] == pytest.approx(0.0)
    assert joints["joints"][1]["z"] == pytest.approx(2.0)
    assert joints["joints"][-2]["x"] == pytest.approx(6.0)
    load = call("add_truss_load", r["guid"], 1, 0, 0, -10, "Dead")
    assert load["ok"], load
    assert load["index"] == 0
    loads = call("truss_loads", r["guid"])
    assert loads["count"] == 1
    assert loads["loads"][0]["joint"] == 1 and loads["loads"][0]["z"] == pytest.approx(2.0)
    assert loads["loads"][0]["fz"] == pytest.approx(-10) and loads["loads"][0]["case"] == "Dead"
    assert not call("add_truss_load", r["guid"], 99, 0, 0, -10)["ok"]
    assert call("delete_truss_load", r["guid"], 0)["ok"]
    assert call("truss_loads", r["guid"])["loads"] == []
    assert call("undo")["ok"]
    assert call("truss_loads", r["guid"])["count"] == 1
    assert not call("truss_joints", level)["ok"]
    assert not call("delete_truss_load", r["guid"], 9)["ok"]
