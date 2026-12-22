# SPDX-License-Identifier: GPL-3.0-or-later
"""W6.4: MEP spaces separate from rooms, and zones."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "MEP spaces")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    walls, last = [], ""
    corners = [(0, 0), (6, 0), (6, 4), (0, 4)]
    for i in range(4):
        (x1, y1), (x2, y2) = corners[i], corners[(i + 1) % 4]
        walls.append(call("create_wall", l1, wall_type, x1, y1, x2, y2, 3.0, last,
                          walls[0] if i == 3 else "")["guid"])
        last = walls[-1]
    return {"l1": l1}


def test_an_mep_space_is_separate_from_rooms(flat):
    r = call("create_mep_space", flat["l1"], 3, 2, "HVAC zone space")
    assert r["ok"], r
    assert call("rooms", flat["l1"])["rooms"] == []  # not a room
    spaces = call("mep_spaces", flat["l1"])["spaces"]
    assert spaces[0]["guid"] == r["guid"] and spaces[0]["name"] == "HVAC zone space"
    assert spaces[0]["area"] > 20
    assert not call("create_mep_space", flat["l1"], 99, 99)["ok"]


def test_a_zone_groups_spaces_and_equipment(flat):
    space = call("create_mep_space", flat["l1"], 3, 2, "Zone space")["guid"]
    zone = call("create_zone", "Zone 1", json.dumps([space]))
    assert zone["ok"], zone
    listed = call("zones")["zones"]
    assert listed[0]["name"] == "Zone 1" and listed[0]["members"][0]["guid"] == space
    terminal = call("place_mep_terminal", "supply_diffuser", flat["l1"], 2, 2)["guid"]
    assert call("assign_zone_equipment", zone["guid"], json.dumps([terminal]))["ok"]
    members = call("zones")["zones"][0]["members"]
    assert any(m["guid"] == terminal for m in members)
    assert not call("create_zone", "", json.dumps([space]))["ok"]
