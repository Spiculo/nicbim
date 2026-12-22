# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.1: a panel pattern sets a curtain wall's bays in one undo step."""
import json

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_panel_patterns_set_the_bays():
    assert call("new_project", "Panel patterns")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall = call("create_curtain_wall", level, 0, 0, 6, 0, 3.0, 1.5, 0.04)["guid"]
    checker = call("apply_panel_pattern", wall, "checker")
    assert checker["ok"], checker
    assert checker["kinds"] == ["solid", "glass", "solid", "glass"]
    assert [p["kind"] for p in call("curtain_wall_info", wall)["panels"]] == [
        "solid", "glass", "solid", "glass"]
    bands = call("apply_panel_pattern", wall, "bands", json.dumps({"every": 2, "kind": "open"}))
    assert bands["ok"] and bands["kinds"] == ["glass", "open", "glass", "open"]
    assert [p["kind"] for p in call("curtain_wall_info", wall)["panels"]] == [
        "glass", "open", "glass", "open"]
    assert call("undo")["ok"]
    assert [p["kind"] for p in call("curtain_wall_info", wall)["panels"]] == [
        "solid", "glass", "solid", "glass"]
    assert call("undo")["ok"]
    assert [p["kind"] for p in call("curtain_wall_info", wall)["panels"]] == ["glass"] * 4
    assert call("apply_panel_pattern", wall, "solid", json.dumps({"thickness": 0.12}))["ok"]
    assert all(p["kind"] == "solid" and p["thickness"] == 0.12
               for p in call("curtain_wall_info", wall)["panels"])
    assert not call("apply_panel_pattern", wall, "brick")["ok"]
    assert not call("apply_panel_pattern", wall, "bands", json.dumps({"every": 1}))["ok"]
    assert not call("apply_panel_pattern", "missing")["ok"]
