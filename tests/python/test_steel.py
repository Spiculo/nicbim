# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.6: bolted and welded steel connection assemblies."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def level():
    assert call("new_project", "Steel")["ok"]
    return call("storeys")["storeys"][0]["guid"]


def test_a_bolted_connection_has_a_plate_and_bolts(level):
    r = call("create_connection", level, 0, 0, 1.0, "bolted", 0.3, 0.2, 0.01, 4, "Steel")
    assert r["ok"], r
    assert r["parts"] == 5 and r["bolts"] == 4
    assembly = b._model.by_guid(r["guid"])
    assert assembly.is_a("IfcElementAssembly")
    parts = [part for rel in (assembly.IsDecomposedBy or ()) for part in (rel.RelatedObjects or ())]
    assert len(parts) == 5
    assert sum(1 for part in parts if part.is_a("IfcPlate")) == 1
    assert sum(1 for part in parts if part.is_a("IfcMechanicalFastener")) == 4
    assert all(ifcopenshell.util.element.get_material(part) is not None for part in parts)
    data = ifcopenshell.util.element.get_pset(assembly, "KIMBIM_SteelConnection")
    assert data["Kind"] == "bolted" and data["Bolts"] == 4
    listed = call("connections", level)["connections"]
    assert listed[0]["guid"] == r["guid"] and listed[0]["kind"] == "bolted"


def test_a_welded_connection_has_a_weld_bead(level):
    r = call("create_connection", level, 2, 0, 1.0, "welded", 0.2, 0.2, 0.01, 0)
    assert r["ok"], r
    assembly = b._model.by_guid(r["guid"])
    parts = [part for rel in (assembly.IsDecomposedBy or ()) for part in (rel.RelatedObjects or ())]
    assert any((part.Name or "") == "Weld" for part in parts)
    assert not any(part.is_a("IfcMechanicalFastener") for part in parts)
    assert call("delete_connection", r["guid"])["ok"]
    assert call("connections", level)["connections"] == []
    assert call("undo")["ok"]
    assert call("connections", level)["connections"][0]["guid"] == r["guid"]


def test_connection_refuses_bad_input(level):
    assert not call("create_connection", "missing", 0, 0, 0)["ok"]
    assert not call("create_connection", level, 0, 0, 0, "glued")["ok"]
    assert not call("create_connection", level, 0, 0, 0, "bolted", 0.01, 0.2)["ok"]
    assert not call("create_connection", level, 0, 0, 0, "bolted", 0.2, 0.2, 0.001)["ok"]
    assert not call("delete_connection", level)["ok"]


def test_a_bolted_connection_passes_and_fails_a_force_check(level):
    r = call("create_connection", level, 0, 0, 1.0, "bolted", 0.3, 0.2, 0.01, 4, "Steel")
    check = call("check_connection", r["guid"], 0, 0, -100)
    assert check["ok"], check
    assert check["kind"] == "bolted" and check["governing"] == "bolt shear"
    assert check["capacity_kN"] == pytest.approx(173.716, abs=0.01)
    assert check["utilization"] < 1 and check["pass"]
    heavy = call("check_connection", r["guid"], 0, 0, -1000)
    assert not heavy["pass"] and heavy["utilization"] > 1
    listed = call("connections", level)["connections"]
    assert listed[0]["check"]["utilization"] == pytest.approx(heavy["utilization"])
    assert call("undo")["ok"]
    assert call("connections", level)["connections"][0]["check"]["utilization"] == pytest.approx(
        check["utilization"])


def test_a_welded_connection_check(level):
    r = call("create_connection", level, 0, 0, 1.0, "welded", 0.2, 0.2, 0.01, 0)
    check = call("check_connection", r["guid"], 50, 0, 0)
    assert check["ok"], check
    assert check["kind"] == "welded" and check["governing"] == "weld"
    assert check["capacity_kN"] == pytest.approx(185.368, abs=0.01)
    assert check["utilization"] == pytest.approx(50 / check["capacity_kN"], abs=1e-4)
    assert not call("check_connection", level, 1, 0, 0)["ok"]
