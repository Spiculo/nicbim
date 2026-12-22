# SPDX-License-Identifier: GPL-3.0-or-later
"""W16.1: hide elements in one drawing without touching the others."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def views():
    assert call("new_project", "Hide")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    assert call("create_drawings")["ok"]
    drawings = call("drawings")["drawings"]
    plan = next(d for d in drawings if d["kind"] == "plan")
    elevation = next(d for d in drawings if d["kind"] == "elevation")
    return {"wall": wall, "plan": plan["guid"], "elevation": elevation["guid"]}


def test_hide_and_show_in_one_view(views):
    assert views["wall"] in call("generate_drawing", views["plan"], "")["svg"]
    assert call("set_drawing_hidden", views["plan"], json.dumps([views["wall"]]))["ok"]
    assert call("drawing_hidden", views["plan"])["hidden"] == [views["wall"]]
    assert views["wall"] not in call("generate_drawing", views["plan"], "")["svg"]
    assert views["wall"] in call("generate_drawing", views["elevation"], "")["svg"]
    assert call("undo")["ok"]  # the hide is one step
    assert views["wall"] in call("generate_drawing", views["plan"], "")["svg"]
    assert call("set_drawing_hidden", views["plan"], json.dumps([views["wall"]]))["ok"]
    assert call("clear_drawing_hidden", views["plan"])["ok"]
    assert views["wall"] in call("generate_drawing", views["plan"], "")["svg"]
    assert call("drawing_hidden", views["plan"])["hidden"] == []
    assert not call("set_drawing_hidden", "missing", json.dumps([views["wall"]]))["ok"]
