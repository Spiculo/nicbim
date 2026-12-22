# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.1-W3.3: reinforcing bars, marks and a bar schedule."""
import json

import ifcopenshell.util.element
import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def wall():
    assert call("new_project", "Rebar")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    return call("create_wall", level, wall_type, 0, 0, 6, 0, 3.0)["guid"]


def test_straight_bars_and_a_bar_schedule(wall):
    first = call("create_rebar", wall, 0.2, 0.1, 0.3, 5.8, 0.1, 0.3, 0.016, 0.03, "straight", "B1")
    assert first["ok"], first
    assert first["length"] == pytest.approx(5.6)
    bar = b._model.by_guid(first["guid"])
    assert bar.is_a("IfcReinforcingBar") and bar.Representation is not None
    assert ifcopenshell.util.element.get_material(bar) is not None
    data = ifcopenshell.util.element.get_pset(bar, "KIMBIM_Rebar")
    assert data["Host"] == wall and data["Mark"] == "B1" and data["Diameter"] == pytest.approx(0.016)
    second = call("create_rebar", wall, 0.2, 0.2, 0.3, 5.8, 0.2, 0.3, 0.012)
    assert second["ok"], second
    bars = call("rebar", wall)["bars"]
    assert len(bars) == 2
    schedule = call("rebar_schedule", wall)
    assert schedule["ok"] and schedule["totals"]["count"] == 2
    assert schedule["totals"]["length"] == pytest.approx(11.2, abs=0.01)
    assert schedule["totals"]["weight"] > 0
    assert call("delete_rebar", first["guid"])["ok"]
    assert len(call("rebar", wall)["bars"]) == 1
    assert call("undo")["ok"]
    assert len(call("rebar", wall)["bars"]) == 2


def test_rebar_refuses_bad_input(wall):
    assert not call("create_rebar", "missing", 0, 0, 0, 1, 0, 0)["ok"]
    assert not call("create_rebar", wall, 0, 0, 0, 0.01, 0, 0)["ok"]
    assert not call("create_rebar", wall, 0, 0, 0, 1, 0, 0, 0.001)["ok"]
    assert not call("create_rebar", wall, 0, 0, 0, 1, 0, 0, 0.016, 0.03, "hook")["ok"]
    assert not call("delete_rebar", wall)["ok"]


def test_a_set_of_bars_is_one_undo_step(wall):
    r = call("create_rebar_set", wall, 0.2, 0.1, 0.3, 5.8, 0.1, 0.3,
             0.0, 0.2, 0.0, 5, 0.0, 0.016, 0.03, "straight", "S1")
    assert r["ok"], r
    assert r["count"] == 5
    bars = call("rebar", wall)["bars"]
    assert len(bars) == 5 and {bar["mark"] for bar in bars} == {"S1"}
    assert call("rebar_schedule", wall)["totals"]["count"] == 5
    assert call("undo")["ok"]
    assert not call("rebar", wall)["bars"]
    spaced = call("create_rebar_set", wall, 0.2, 0.1, 0.3, 5.8, 0.1, 0.3,
                  0.0, 0.5, 0.0, 0, 0.2)
    assert spaced["ok"], spaced
    assert spaced["count"] == 3


def test_area_and_path_reinforcement_are_one_undo_step():
    assert call("new_project", "Reinforcement")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level, slab_type,
                json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.2)["guid"]
    area = call("create_area_reinforcement", slab, 1, 1, 0.25, 4, 2, 0.5, 0.5, 0.012, 0.03, 0, "A1")
    assert area["ok"], area
    assert area["count"] == 14 and area["bars_x"] == 5 and area["bars_y"] == 9
    assert len(call("rebar", slab)["bars"]) == 14
    path = call("create_path_reinforcement", slab,
                json.dumps([[0.5, 0.5, 0.25], [3, 0.5, 0.25], [3, 3, 0.25]]), 0.016, 0.03, "P1")
    assert path["ok"], path
    assert path["count"] == 2 and path["length"] == pytest.approx(5.0)
    assert len(call("rebar", slab)["bars"]) == 16
    assert call("undo")["ok"]
    assert len(call("rebar", slab)["bars"]) == 14
    assert not call("create_rebar_set", slab, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0)["ok"]
    assert not call("create_rebar_set", slab, 0, 0, 0, 1, 0, 0, 0, 1, 0, 300)["ok"]
    assert not call("create_area_reinforcement", slab, 0, 0, 0, 4, 2, 0)["ok"]
    assert not call("create_path_reinforcement", slab, json.dumps([[0, 0, 0]]))["ok"]


def test_hooked_bars_and_stirrups_have_bends(wall):
    l_bar = call("create_rebar", wall, 0.5, 0.5, 0.5, 3.5, 0.5, 0.5,
                 0.016, 0.03, "L", "L1", "Steel", [0, 0, 1])
    assert l_bar["ok"], l_bar
    assert l_bar["bends"] == 1
    assert l_bar["length"] == pytest.approx(3.0 + 12 * 0.016)
    stirrup = call("create_stirrup", wall, 3, 0.5, 1.5, 0.5, 0.8, 0.012, 0.03, "ST1")
    assert stirrup["ok"], stirrup
    assert stirrup["length"] == pytest.approx(2.6)
    bars = {bar["mark"]: bar for bar in call("rebar", wall)["bars"]}
    assert bars["L1"]["bends"] == 1 and bars["ST1"]["bends"] == 4
    assert bars["ST1"]["segments"] == [0.5, 0.8, 0.5, 0.8]
    schedule = call("rebar_schedule", wall)
    assert schedule["ok"]
    assert {row["shape"] for row in schedule["bending"]} == {"L", "stirrup"}
    assert schedule["totals"]["bends"] == 5
    import ifcopenshell.geom

    shape = ifcopenshell.geom.create_shape(ifcopenshell.geom.settings(),
                                           b._model.by_guid(stirrup["guid"]))
    assert len(shape.geometry.verts) > 0
    assert not call("create_stirrup", wall, 1, 1, 1, 0.01, 0.5)["ok"]
    assert not call("create_rebar", wall, 0, 0, 0, 1, 0, 0, 0.016, 0.03, "U", "", "Steel",
                    [1, 0, 0])["ok"]  # a hook along the bar is refused
    assert call("undo")["ok"]
    assert call("undo")["ok"]
    assert not call("rebar", wall)["bars"]
