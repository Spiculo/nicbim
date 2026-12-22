# SPDX-License-Identifier: GPL-3.0-or-later
"""W12.4: 3D model lines stored as IfcAnnotation with a Curve3D body."""
import json

import ifcopenshell.util.representation
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def project():
    assert call("new_project", "Model lines")["ok"]
    return {"l1": call("storeys")["storeys"][0]["guid"]}


def test_a_model_line_has_3d_points_and_lists(project):
    r = call("create_model_line", project["l1"], json.dumps([[0, 0, 1], [4, 0, 1], [4, 0, 3]]))
    assert r["ok"], r
    line = b._model.by_guid(r["guid"])
    assert line.is_a("IfcAnnotation") and line.ObjectType == "MODELLINE"
    rep = ifcopenshell.util.representation.get_representation(line, "Model", "Body", "MODEL_VIEW")
    assert rep is not None and rep.RepresentationType == "Curve3D"
    listed = call("model_lines", project["l1"])["lines"]
    assert listed[0]["guid"] == r["guid"]
    assert listed[0]["points"] == [[0, 0, 1], [4, 0, 1], [4, 0, 3]]
    assert call("delete_model_line", r["guid"])["ok"]
    assert not call("model_lines", project["l1"])["lines"]
    assert call("undo")["ok"]
    assert call("model_lines", project["l1"])["lines"][0]["guid"] == r["guid"]


def test_model_lines_refuse_bad_input(project):
    assert not call("create_model_line", project["l1"], json.dumps([[0, 0, 1]]))["ok"]
    assert not call("create_model_line", project["l1"], json.dumps([[0, 0], [1, 1]]))["ok"]
    assert not call("create_model_line", "nope", json.dumps([[0, 0, 1], [1, 1, 1]]))["ok"]
    assert not call("delete_model_line", project["l1"])["ok"]


def test_a_2d_shape_converts_to_a_model_line(project):
    shape = call("add_drafting", project["l1"], "polyline",
                 json.dumps([[0, 0], [3, 0], [3, 2]]))["guid"]
    r = call("model_line_from_shape", shape)
    assert r["ok"], r
    assert r["points"] == 3
    assert not any(a.GlobalId == shape for a in b._model.by_type("IfcAnnotation"))  # the drafting shape is gone
    line = b._model.by_guid(r["guid"])
    assert line.is_a("IfcAnnotation") and line.ObjectType == "MODELLINE"
    assert call("model_lines", project["l1"])["lines"][0]["points"][0] == [0, 0, 0]
    assert not call("model_line_from_shape", project["l1"])["ok"]
