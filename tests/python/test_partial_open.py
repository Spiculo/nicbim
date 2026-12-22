# SPDX-License-Identifier: GPL-3.0-or-later
"""W14.2: open an IFC with only selected levels."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def model(tmp_path):
    assert call("new_project", "Partial")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    l2 = call("add_storey", "Level 2", 3.0)["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    first = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    second = call("create_wall", l2, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    path = tmp_path / "partial.ifc"
    assert call("export_ifc", str(path))["ok"]
    return {"path": str(path), "first": first, "second": second}


def test_partial_open_keeps_only_the_selected_level(model):
    opened = call("open_model_partial", model["path"], json.dumps(["Level 1"]))
    assert opened["ok"], opened
    assert opened["levels"] == ["Level 1"]
    walls = b._model.by_type("IfcWall")
    assert len(walls) == 1 and walls[0].GlobalId == model["first"]
    assert not any(storey.Name == "Level 2" for storey in b._model.by_type("IfcBuildingStorey"))
    assert call("open_model", model["path"])["ok"]
    assert len(b._model.by_type("IfcWall")) == 2


def test_partial_open_refuses_bad_input(model):
    assert not call("open_model_partial", model["path"], json.dumps(["Missing"]))["ok"]
    assert not call("open_model_partial", model["path"], json.dumps("Level 1"))["ok"]
    assert not call("open_model_partial", "missing.ifc", json.dumps(["Level 1"]))["ok"]
    assert call("open_model_partial", model["path"], json.dumps([]))["ok"]
    assert len(b._model.by_type("IfcWall")) == 2


def test_partial_open_by_zone_and_discipline(model):
    level = call("storeys")["storeys"][0]["guid"]
    column_type = call("column_types")["types"][0]["guid"]
    column = call("create_column", level, column_type, 2, 2, 3.0)["guid"]
    wall = model["first"]
    zone = call("create_zone", "Only the wall", json.dumps([]))["guid"]
    assert call("assign_zone_equipment", zone, json.dumps([wall]))["ok"]
    assert call("export_ifc", model["path"])["ok"]
    zoned = call("open_model_partial", model["path"], json.dumps([]), json.dumps([zone]))
    assert zoned["ok"], zoned
    assert [element.GlobalId for element in b._model.by_type("IfcWall")] == [wall]
    assert not b._model.by_type("IfcColumn")
    structured = call("open_model_partial", model["path"], json.dumps([]), json.dumps([]),
                      json.dumps(["structure"]))
    assert structured["ok"], structured
    assert not b._model.by_type("IfcWall")
    assert [element.GlobalId for element in b._model.by_type("IfcColumn")] == [column]
    architecture = call("open_model_partial", model["path"], json.dumps([]), json.dumps([]),
                        json.dumps(["architecture"]))
    assert architecture["ok"], architecture
    assert b._model.by_type("IfcWall")
    assert not b._model.by_type("IfcColumn")
    assert not call("open_model_partial", model["path"], json.dumps([]), json.dumps(["missing"]))["ok"]
    assert not call("open_model_partial", model["path"], json.dumps([]), json.dumps([]),
                    json.dumps(["nonsense"]))["ok"]
