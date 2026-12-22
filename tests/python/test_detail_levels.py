# SPDX-License-Identifier: GPL-3.0-or-later
"""W1.8: coarse/medium/fine detail levels on a drawing."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_detail_levels_filter_furniture():
    assert call("new_project", "Detail")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    chair = call("place_object", level, "chair", "", 2, 2)["guid"]
    assert call("create_drawings")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")["guid"]
    svg = call("generate_drawing", plan, "")["svg"]
    assert wall in svg and chair in svg
    assert call("set_drawing_detail", plan, "coarse")["ok"]
    assert call("drawing_detail", plan)["detail"] == "coarse"
    svg = call("generate_drawing", plan, "")["svg"]
    assert wall in svg and chair not in svg
    assert call("set_drawing_detail", plan, "fine")["ok"]
    svg = call("generate_drawing", plan, "")["svg"]
    assert chair in svg
    assert call("set_drawing_detail", plan, "medium")["ok"]
    assert chair not in call("generate_drawing", plan, "")["svg"]
    assert call("set_drawing_detail", plan, "")["ok"]
    assert chair in call("generate_drawing", plan, "")["svg"]
    assert not call("set_drawing_detail", "missing", "coarse")["ok"]
    assert not call("set_drawing_detail", plan, "tiny")["ok"]
