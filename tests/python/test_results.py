# SPDX-License-Identifier: GPL-3.0-or-later
"""W9.4: import analysis results onto structural members."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Results")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    column_type = call("column_types")["types"][0]["guid"]
    column = call("create_column", l1, column_type, 1, 1, 3.0)["guid"]
    return {"l1": l1, "column": column}


def test_results_import_and_list(project, tmp_path):
    path = tmp_path / "results.json"
    path.write_text(json.dumps([
        {"guid": project["column"], "MaxUtilisation": 0.82, "Status": "OK",
         "GoverningCheck": "Bending", "Deflection": 0.012, "DeflectionLimit": 0.02},
    ]), encoding="utf-8")
    r = call("import_results", str(path))
    assert r["ok"], r
    assert r["count"] == 1
    column = b._model.by_guid(project["column"])
    data = ifcopenshell.util.element.get_pset(column, "KIMBIM_StructuralResult")
    assert data["MaxUtilisation"] == pytest.approx(0.82)
    assert data["Status"] == "OK" and data["GoverningCheck"] == "Bending"
    listed = call("results")["results"]
    assert listed[0]["guid"] == project["column"] and listed[0]["MaxUtilisation"] == pytest.approx(0.82)
    assert call("undo")["ok"]
    assert not call("results")["results"]


def test_results_refuse_bad_input(project, tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{bad", encoding="utf-8")
    assert not call("import_results", str(bad))["ok"]
    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps([{"guid": "missing", "MaxUtilisation": 0.5}]), encoding="utf-8")
    assert not call("import_results", str(unknown))["ok"]
    nan = tmp_path / "nan.json"
    nan.write_text(json.dumps([{"guid": project["column"], "MaxUtilisation": "NaN"}]), encoding="utf-8")
    assert not call("import_results", str(nan))["ok"]
