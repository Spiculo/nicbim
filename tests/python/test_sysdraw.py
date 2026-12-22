# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.7: single-line, double-line, riser and schematic MEP drawings."""
import json

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_single_double_riser_and_schematic():
    assert call("new_project", "MEP drawings")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    assert call("create_mep_segment3d", level, "duct", 0, 0, 2.7, 5, 0, 2.7, 0.4, 0.25)["ok"]
    assert call("create_mep_segment3d", level, "pipe", 1, 2, 1, 4, 2, 1, 0.05, 0.05)["ok"]
    assert call("create_mep_segment3d", level, "pipe", 2, 3, 0, 2, 3, 3, 0.05, 0.05)["ok"]
    single = call("single_line_plan", level, "", 50)
    assert single["ok"], single
    assert single["segments"] == 3
    assert single["systems"] == {"supply_air": 1, "cold_water": 2}
    assert 'data-kind="duct"' in single["svg"] and 'data-kind="pipe"' in single["svg"]
    assert "Supply air" in single["svg"] and "Domestic cold water" in single["svg"]
    double = call("double_line_plan", level, "", 50)
    assert double["ok"] and double["segments"] == 3
    assert 'data-double="true"' in double["svg"]
    assert double["svg"].count("<line") > single["svg"].count("<line")
    riser = call("riser_diagram", level, "", 50)
    assert riser["ok"] and riser["segments"] == 3
    assert 'data-riser="true"' in riser["svg"]
    schematic = call("schematic", "", 50)
    assert schematic["ok"] and schematic["nodes"] == 5 and schematic["edges"] == 3
    assert 'data-node="true"' in schematic["svg"] and 'data-edge="true"' in schematic["svg"]
    assert not call("single_line_plan", "missing")["ok"]
    assert not call("single_line_plan", level, "unknown")["ok"]
    assert not call("single_line_plan", level, "", 1)["ok"]
