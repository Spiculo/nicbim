# SPDX-License-Identifier: GPL-3.0-or-later
"""W12.4: view-only symbolic lines attached to an element."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "Symbolic")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    assert call("create_drawings")["ok"]
    return {"l1": l1, "wall": wall}


def test_a_symbolic_line_is_plan_only_and_follows_its_host(flat):
    r = call("create_symbolic_line", flat["wall"], json.dumps([[0, 0.1, 1.0], [4, 0.1, 1.0]]))
    assert r["ok"], r
    annotation = b._model.by_guid(r["guid"])
    data = ifcopenshell.util.element.get_pset(annotation, "KIMBIM_Symbolic")
    assert data["Host"] == flat["wall"]
    listed = call("symbolic_lines", flat["wall"])["lines"]
    assert len(listed) == 1 and listed[0]["points"][0][0] == pytest.approx(0, abs=1e-6)
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert r["guid"] in svg and 'data-kind="symbolic"' in svg
    three_d = call("create_3d", json.dumps([1, -1, 1]), json.dumps([0, 0, 1]), "Symbolic 3D")
    assert three_d["ok"], three_d
    assert r["guid"] not in call("generate_drawing", three_d["guid"], "")["svg"]
    # hiding the host hides its symbolic line
    assert call("set_drawing_hidden", plan["guid"], json.dumps([flat["wall"]]))["ok"]
    assert r["guid"] not in call("generate_drawing", plan["guid"], "")["svg"]
    assert call("clear_drawing_hidden", plan["guid"])["ok"]
    assert r["guid"] in call("generate_drawing", plan["guid"], "")["svg"]
    assert call("undo")["ok"]  # the clear
    assert call("undo")["ok"]  # the hide
    assert call("undo")["ok"]  # the 3D document
    assert call("undo")["ok"]  # the symbolic line
    assert call("symbolic_lines")["lines"] == []


def test_a_drawn_line_becomes_a_symbolic_line(flat):
    shape = call("add_drafting", flat["l1"], "line", json.dumps([[1, 0.2], [3, 0.2]]))["guid"]
    r = call("symbolic_line_from_shape", shape, flat["wall"])
    assert r["ok"], r
    assert b._model.by_guid(r["guid"]).is_a("IfcAnnotation")
    assert not any(a.GlobalId == shape for a in b._model.by_type("IfcAnnotation"))
    assert call("symbolic_lines", flat["wall"])["lines"][0]["guid"] == r["guid"]
    assert call("delete_symbolic_line", r["guid"])["ok"]
    assert call("symbolic_lines")["lines"] == []


def test_symbolic_lines_refuse_bad_input(flat):
    assert not call("create_symbolic_line", "missing", json.dumps([[0, 0], [1, 0]]))["ok"]
    assert not call("create_symbolic_line", flat["wall"], json.dumps([[0, 0]]))["ok"]
    assert not call("create_symbolic_line", flat["wall"], json.dumps([[0, 0], [0, 0]]))["ok"]
    assert not call("symbolic_line_from_shape", flat["wall"], flat["wall"])["ok"]
    assert not call("delete_symbolic_line", flat["wall"])["ok"]
