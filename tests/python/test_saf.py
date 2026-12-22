# SPDX-License-Identifier: GPL-3.0-or-later
"""W9.3: SAF export of structural members."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "SAF")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    column_type = call("column_types")["types"][0]["guid"]
    beam_type = call("beam_types")["types"][0]["guid"]
    column = call("create_column", l1, column_type, 2, 2, 3.0)["guid"]
    beam = call("create_beam", l1, beam_type, 0, 0, 5, 0, 3.0)["guid"]
    return {"l1": l1, "column": column, "beam": beam}


def test_saf_export_has_nodes_materials_sections_and_members(project, tmp_path):
    out = tmp_path / "model.saf"
    r = call("export_saf", str(out))
    assert r["ok"], r
    assert r["members"] == 2
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["PROJECT"]["AUTHOR"] == "NicBim"
    assert len(data["NODES"]) >= 3
    assert len(data["MATERIALS"]) >= 1 and len(data["SECTIONS"]) >= 1
    kinds = {e["TYPE"] for e in data["STRUCTURAL_ELEMENTS"]}
    assert kinds == {"COLUMN", "BEAM"}
    for element in data["STRUCTURAL_ELEMENTS"]:
        assert element["NODE_START"] != element["NODE_END"]


def test_saf_refuses_an_empty_model(tmp_path):
    assert call("new_project", "Empty")["ok"]
    assert not call("export_saf", str(tmp_path / "empty.saf"))["ok"]


def test_saf_import_creates_columns_and_beams(project, tmp_path):
    out = tmp_path / "model.saf"
    assert call("export_saf", str(out))["ok"]
    assert call("new_project", "Imported")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    r = call("import_saf", str(out), level)
    assert r["ok"], r
    assert r["count"] == 2
    assert len(b._model.by_type("IfcColumn")) == 1
    assert len(b._model.by_type("IfcBeam")) == 1
