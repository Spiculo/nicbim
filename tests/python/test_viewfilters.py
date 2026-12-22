# SPDX-License-Identifier: GPL-3.0-or-later
"""W5.9: a view filter hides matching elements in a drawing."""
import json
import re

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_view_filter_hides_matching_elements():
    assert call("new_project", "Filters")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    inside = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    outside = call("create_wall", l1, wall_type, 8, 0, 12, 0, 3.0)["guid"]
    assert call("set_property", json.dumps([inside]), "Pset_WallCommon", "IsExternal", json.dumps(True))["ok"]
    assert call("set_property", json.dumps([outside]), "Pset_WallCommon", "IsExternal", json.dumps(False))["ok"]
    rules = [{"name": "Internal", "when": {"property": "IsExternal", "op": "false"}, "then": {"hide": True}}]
    saved = call("save_view_filter", "internal", "Internal walls", json.dumps(rules))
    assert saved["ok"], saved
    assert call("create_drawings")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    assert call("assign_view_filter", plan["guid"], "internal", "true")["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert inside in svg
    assert outside not in svg
    assert call("assign_view_filter", plan["guid"], "internal", "false")["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert outside in svg


def test_view_filters_refuse_bad_input():
    assert call("new_project", "Filters")["ok"]
    assert not call("save_view_filter", "", "Name", "[]")["ok"]
    assert not call("save_view_filter", "x", "Name", "{}")["ok"]
    assert not call("save_view_filter", "x", "Name", json.dumps([{"when": {}}]))["ok"]
    assert not call("delete_view_filter", "missing")["ok"]
    assert not call("assign_view_filter", "missing", "")["ok"]


def test_view_filter_halftone_and_line_overrides():
    assert call("new_project", "Filters")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    inside = call("create_wall", l1, wall_type, 0, 0, 4, 0, 3.0)["guid"]
    outside = call("create_wall", l1, wall_type, 8, 0, 12, 0, 3.0)["guid"]
    assert call("set_property", json.dumps([inside]), "Pset_WallCommon", "IsExternal", json.dumps(False))["ok"]
    assert call("set_property", json.dumps([outside]), "Pset_WallCommon", "IsExternal", json.dumps(True))["ok"]
    assert call("create_drawings")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")

    def group(guid, svg):
        match = re.search(r'<g\b[^>]*ifc:guid="' + re.escape(guid) + r'"[^>]*>', svg)
        return match.group(0) if match else ""

    rules = [{"name": "Internal", "when": {"property": "IsExternal", "op": "false"},
              "then": {"halftone": True}}]
    assert call("save_view_filter", "internal", "Internal walls", json.dumps(rules))["ok"]
    assert call("assign_view_filter", plan["guid"], "internal", "true")["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'stroke="#9a9a9a"' in group(inside, svg)
    assert 'stroke="#9a9a9a"' not in group(outside, svg)

    rules = [{"name": "Internal", "when": {"property": "IsExternal", "op": "false"},
              "then": {"line_color": "#ff0000", "line_weight": 0.5}}]
    assert call("save_view_filter", "internal", "Internal walls", json.dumps(rules))["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'stroke="#ff0000"' in group(inside, svg)
    assert 'stroke="#ff0000"' not in group(outside, svg)
    assert not call("save_view_filter", "x", "X", json.dumps(
        [{"when": {}, "then": {"line_color": "red"}}]))["ok"]
    assert not call("save_view_filter", "x", "X", json.dumps(
        [{"when": {}, "then": {"line_weight": 99}}]))["ok"]
