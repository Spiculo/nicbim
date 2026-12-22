# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.5: a scope box keeps only the elements inside it in a drawing."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_scope_box_filters_a_plan_drawing():
    assert call("new_project", "Scopes")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    inside = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    outside = call("create_wall", l1, wall_type, 50, 0, 54, 0, 3.0)["guid"]
    bounds = call("selection_bounds", json.dumps([inside]))
    assert bounds["ok"], bounds
    box = call("create_scope_box", "Zone A", json.dumps(bounds["min"]), json.dumps(bounds["max"]))
    assert box["ok"], box
    assert call("create_drawings")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    assert call("assign_scope_box", plan["guid"], box["id"])["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert inside in svg
    assert outside not in svg
    assert call("assign_scope_box", plan["guid"], "")["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert outside in svg


def test_scope_boxes_refuse_bad_input():
    assert call("new_project", "Scopes")["ok"]
    assert not call("create_scope_box", "", json.dumps([0, 0, 0]), json.dumps([1, 1, 1]))["ok"]
    assert not call("create_scope_box", "Bad", json.dumps([1, 1, 1]), json.dumps([0, 0, 0]))["ok"]
    assert not call("delete_scope_box", "missing")["ok"]
    assert not call("assign_scope_box", "missing", "")["ok"]
    assert not call("selection_bounds", "[]")["ok"]
