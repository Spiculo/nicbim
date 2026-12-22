# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.6: fabrication parts, spool assemblies, a BOM and a spool drawing."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_fabrication_parts_spool_bom_and_drawing():
    assert call("new_project", "Spools")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    duct = call("create_fabrication_part", level, "duct", 0, 0, 1, 4, 0, 1, 0.4, 0.2, "Steel")
    assert duct["ok"], duct
    assert duct["length"] == pytest.approx(4.0)
    pipe = call("create_fabrication_part", level, "pipe", 0, 1, 1, 3, 1, 1, 0.15, 0.15, "Steel")
    assert pipe["ok"] and pipe["length"] == pytest.approx(3.0)
    for guid in (duct["guid"], pipe["guid"]):
        part = b._model.by_guid(guid)
        assert part.is_a("IfcBuildingElementProxy") and part.Representation is not None
        assert ifcopenshell.util.element.get_pset(part, "KIMBIM_Fabrication")["Kind"] in ("duct", "pipe")
    spool = call("create_spool", "Spool A", json.dumps([duct["guid"], pipe["guid"]]))
    assert spool["ok"], spool
    assert spool["parts"] == 2 and spool["length"] == pytest.approx(7.0)
    assembly = b._model.by_guid(spool["guid"])
    assert assembly.is_a("IfcElementAssembly")
    members = [m for rel in (assembly.IsDecomposedBy or ()) for m in (rel.RelatedObjects or ())]
    assert len(members) == 2
    assert call("spools", level)["spools"][0]["guid"] == spool["guid"]
    bom = call("spool_bom", spool["guid"])
    assert bom["ok"] and bom["totals"]["count"] == 2
    assert bom["totals"]["length"] == pytest.approx(7.0)
    assert {row["kind"] for row in bom["rows"]} == {"duct", "pipe"}
    drawing = call("spool_drawing", spool["guid"], "A3")
    assert drawing["ok"], drawing
    assert drawing["views"] == 1 and drawing["tables"] == 1
    info = next(s for s in call("sheets")["sheets"] if s["number"] == drawing["sheet"])
    assert len(info["views"]) == 1 and info["has_tables"]
    assert "Bill of materials" in call("sheet_svg", drawing["sheet"])["svg"]
    assert call("undo")["ok"]
    assert not call("sheets")["sheets"]
    assert call("delete_spool", spool["guid"], "true")["ok"]
    assert call("spools", level)["spools"] == []
    assert b._model.by_guid(duct["guid"]).is_a("IfcBuildingElementProxy")
    assert call("undo")["ok"]
    assert call("spools", level)["spools"][0]["guid"] == spool["guid"]
    assert call("delete_spool", spool["guid"], "false")["ok"]
    assert not b._model.by_type("IfcElementAssembly")
    assert not b._model.by_type("IfcBuildingElementProxy")
    assert call("undo")["ok"]
    assert call("spools", level)["spools"][0]["guid"] == spool["guid"]


def test_spools_refuse_bad_input():
    assert call("new_project", "Spools bad")["ok"]
    levels = call("storeys")["storeys"]
    level = levels[0]["guid"]
    assert not call("create_fabrication_part", level, "cable", 0, 0, 0, 1, 0, 0)["ok"]
    assert not call("create_fabrication_part", level, "duct", 0, 0, 0, 0.01, 0, 0)["ok"]
    assert not call("create_fabrication_part", level, "duct", 0, 0, 0, 1, 0, 0, 0.001)["ok"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    assert not call("create_spool", "Bad", json.dumps([wall]))["ok"]
    duct = call("create_fabrication_part", level, "duct", 0, 0, 1, 1, 0, 1)["guid"]
    assert not call("create_spool", "Mixed", json.dumps([duct, wall]))["ok"]
    assert not call("delete_spool", wall)["ok"]
