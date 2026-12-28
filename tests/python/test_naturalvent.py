# SPDX-License-Identifier: GPL-3.0-or-later
"""D397: the natural ventilation estimate."""
import json
import math

import pytest

from kimbim import app_bridge as b
from kimbim import engsettings as E
from kimbim import naturalvent as NV
from kimbim import settings as st


def call(fn, *args):
    return json.loads((getattr(b, fn) if isinstance(fn, str) else fn)(*args))


@pytest.fixture
def room():
    st.load(None)
    assert call("new_project", "Aire")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    walls = [call("create_wall", level, t, *a, *c, 3.0, "", "")["guid"]
             for a, c in (((0, 0), (6, 0)), ((6, 0), (6, 4)), ((6, 4), (0, 4)), ((0, 4), (0, 0)))]
    assert call("create_room", level, 3, 2, "Sala")["ok"]
    yield walls
    st.load(None)


def window(wall, along=2.0):
    t = call("opening_types", "window")["types"][0]["guid"]
    r = call("insert_opening", "window", wall, t, along, 1.2, 1.2, 0.9)
    assert r["ok"], r
    return 1.2 * 1.2


def test_no_window_one_facade_and_cross(room):
    def row():
        return call(NV.natural_ventilation)["rooms"][0]

    assert row()["status"] == "no opening window" and row()["flow"] == 0
    a = window(room[0])
    one = row()
    assert one["mode"] == "single" and one["openable"] == pytest.approx(a / 2, abs=0.01) and one["windows"] == 1
    assert one["flow"] >= 0.025 * a / 2 * 2.0 * 1000 - 0.1
    window(room[2])
    two = row()
    assert two["mode"] == "cross" and two["flow"] > 2 * one["flow"]
    expected = 0.61 * (a / 2) / math.sqrt(2) * 2.0 * math.sqrt(0.6) * 1000
    assert two["flow"] == pytest.approx(expected, rel=0.01)


def test_two_windows_in_one_wall_are_one_facade(room):
    window(room[0], 1.5)
    window(room[0], 4.0)
    assert call(NV.natural_ventilation)["rooms"][0]["mode"] == "single"


def test_a_window_between_two_rooms_does_not_ventilate(room):
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    for a, c in (((6, 0), (10, 0)), ((10, 0), (10, 4)), ((10, 4), (6, 4))):
        call("create_wall", level, t, *a, *c, 3.0, "", "")
    assert call("create_room", level, 8, 2, "Otra")["ok"]
    window(room[1])
    assert {r["windows"] for r in call(NV.natural_ventilation)["rooms"]} == {0}


def test_the_settings_count(room):
    window(room[0])
    before = call(NV.natural_ventilation)["rooms"][0]["flow"]
    assert call(E.set_engineering_settings, "hvac_settings", '{"natural_openable": 1.0}')["ok"]
    assert call(NV.natural_ventilation)["rooms"][0]["flow"] == pytest.approx(2 * before, rel=0.01)
    assert not call(E.set_engineering_settings, "hvac_settings", '{"natural_openable": 2.0}')["ok"]


def test_no_rooms():
    st.load(None)
    call("new_project", "Vacio")
    assert "rooms" in call(NV.natural_ventilation)["error"]


# ---------------------------------------------------------------- D406

def rows():
    r = call(NV.natural_ventilation)
    assert r["ok"], r
    return {x["name"].split()[-1]: x for x in r["rooms"]}


def second_room(door=True):
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    guids = [call("create_wall", level, t, *a, *c, 3.0, "", "")["guid"]
             for a, c in (((6, 0), (10, 0)), ((10, 0), (10, 4)), ((10, 4), (6, 4)))]
    assert call("create_room", level, 8, 2, "Otra")["ok"]
    return guids


def add_door(wall, sliding=False, along=2.0):
    types = call("opening_types", "door")["types"]
    t = next(x for x in types if x["name"].startswith("Sliding") == sliding)
    r = call("insert_opening", "door", wall, t["guid"], along, 1.8 if sliding else 0.9, 2.1, 0.0)
    assert r["ok"], r


def test_air_goes_through_the_inside_door(room):
    others = second_room()
    window(room[3])  # x = 0, the first room
    window(others[1])  # x = 10, the second
    apart = rows()
    assert {r["mode"] for r in apart.values()} == {"single"}
    add_door(room[1])
    joined = rows()
    assert {r["mode"] for r in joined.values()} == {"through rooms"}
    # window, door and window in a row: 1 / Aw2 = 1 / A2 + 1 / D2 + 1 / A2
    a, d = 1.44 / 2, 0.9 * 2.1 / 2
    expected = 0.61 / math.sqrt(2 / a ** 2 + 1 / d ** 2) * 2.0 * math.sqrt(0.6) * 1000
    assert joined["Sala"]["flow"] == pytest.approx(expected, rel=0.01) == pytest.approx(joined["Otra"]["flow"], rel=0.01)
    assert call(E.set_engineering_settings, "hvac_settings", '{"natural_inside_doors": 0.0}')["ok"]
    assert {r["mode"] for r in rows().values()} == {"single"}


def test_outside_doors(room):
    add_door(room[0], sliding=True)
    assert rows()["Sala"]["openable"] == pytest.approx(1.8 * 2.1 / 2, abs=0.01)
    add_door(room[2])
    assert rows()["Sala"]["mode"] == "single"  # an entrance door is shut
    assert call(E.set_engineering_settings, "hvac_settings", '{"natural_doors": 1.0}')["ok"]
    assert rows()["Sala"]["mode"] == "cross"


def test_a_wall_in_front_shelters(room):
    window(room[0])  # looks to -y
    window(room[2])
    free = rows()["Sala"]
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    call("create_wall", level, t, -10, -3, 16, -3, 9.0, "", "")
    call("create_wall", level, t, -10, 7, 16, 7, 9.0, "", "")
    near = rows()["Sala"]
    assert free["shelter"] == 1.0 and near["shelter"] < 0.5 and near["flow"] < 0.5 * free["flow"]
    far = NV.shelter((0, 0, 1), (0, -1, 0), [((-100.0, -60.0), (100.0, -60.0), 9.0)])
    assert far == 1.0


def test_the_bays_of_a_curtain_wall_that_open():
    st.load(None)
    assert call("new_project", "Vidrio")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    south = call("create_wall", level, t, 0, 0, 6, 0, 3.0, "", "")["guid"]
    for a, c in (((6, 0), (6, 4)), ((6, 4), (0, 4)), ((0, 4), (0, 0))):
        assert call("create_wall", level, t, *a, *c, 3.0, "", "")["ok"]
    assert call("create_room", level, 3, 2, "Sala")["ok"]
    assert call("delete_elements", json.dumps([south]))["ok"]
    glass = call("create_curtain_wall", level, 0, 0, 6, 0, 3.0, 1.5)
    assert glass["ok"], glass
    before = rows()
    assert before["Sala"]["windows"] == 0
    assert call("set_curtain_panel", glass["guid"], 1, '{"kind": "vent"}')["ok"]
    after = rows()["Sala"]
    assert after["windows"] == 1 and after["openable"] == pytest.approx(1.5 * 0.6, abs=0.01) and after["flow"] > 0
    st.load(None)
