# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.6: dependent cropped views follow their parent view."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import authoring as A
from kimbim import drawgen as G


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def plan():
    assert call("new_project", "Dependents")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    assert call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["ok"]
    assert call("create_wall", l1, wall_type, 20, 0, 24, 0, 3.0)["ok"]
    assert call("create_drawings")["ok"]
    parent = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    return {"parent": parent["guid"], "l1": l1}


def test_a_dependent_view_inherits_and_overrides(plan):
    child = call("create_dependent_view", plan["parent"], "Zone plan", json.dumps([0, 0, 50, 50]))
    assert child["ok"], child
    parent_drawing, child_drawing = A._by_guid(plan["parent"]), A._by_guid(child["guid"])
    parent_settings, child_settings = G.settings_of(parent_drawing), G.settings_of(child_drawing)
    assert child_settings["kind"] == "plan"
    assert child_settings["storey"] == parent_settings["storey"]
    assert child_settings["crop"] == [0.0, 0.0, 50.0, 50.0]
    assert child_settings["scale"] == parent_settings["scale"]
    # the parent's scale reaches the child
    assert call("set_drawing_scale", plan["parent"], 50)["ok"]
    assert G.settings_of(child_drawing)["scale"] == 50
    # the child's own scale stays local
    assert call("set_drawing_scale", child["guid"], 20)["ok"]
    assert G.settings_of(child_drawing)["scale"] == 20
    assert G.settings_of(parent_drawing)["scale"] == 50
    assert call("undo")["ok"]
    assert G.settings_of(child_drawing)["scale"] == 50
    listed = call("dependent_views", plan["parent"])["views"]
    assert listed[0]["guid"] == child["guid"] and listed[0]["name"] == "Zone plan"
    svg = call("generate_drawing", child["guid"], "")
    assert svg["ok"] and svg["svg"]
    assert call("delete_drawing", child["guid"])["ok"]
    assert call("dependent_views", plan["parent"])["views"] == []


def test_deleting_the_parent_removes_its_dependents(plan):
    child = call("create_dependent_view", plan["parent"], "Detail A")
    assert child["ok"], child
    assert call("delete_drawing", plan["parent"])["ok"]
    assert not any(d["guid"] == child["guid"] for d in call("drawings")["drawings"])
    assert call("dependent_views")["views"] == []


def test_dependent_views_refuse_bad_input(plan):
    assert not call("create_dependent_view", "missing")["ok"]
    assert not call("create_dependent_view", plan["parent"], "", json.dumps([0, 0, 0, 0]))["ok"]
    assert not call("create_dependent_view", plan["parent"], "", "", 0)["ok"]
    parent = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    assert not call("create_dependent_view", parent["guid"], "", "", "north")["ok"]
