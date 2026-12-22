# SPDX-License-Identifier: GPL-3.0-or-later
"""W11.5: the stable public Python API."""
import pytest

from kimbim import api


def test_the_public_api_creates_a_small_model():
    assert api.API_VERSION == "1.0"
    assert {"new_project", "create_wall", "create_room", "export_ifc"} <= set(api.__all__)
    assert api.new_project("API")["ok"]
    levels = api.levels()
    assert levels and levels[0]["guid"]
    wall_type = api.wall_types()[0]["guid"]
    walls, last = [], ""
    corners = [(0, 0), (6, 0), (6, 4), (0, 4)]
    for i in range(4):
        wall = api.create_wall(levels[0]["guid"], wall_type, corners[i], corners[(i + 1) % 4],
                               3.0, last, walls[0] if i == 3 else "")
        assert wall["ok"], wall
        walls.append(wall["guid"])
        last = walls[-1]
    room = api.create_room(levels[0]["guid"], (3, 2), "Office")
    assert room["ok"], room
    assert api.rooms(levels[0]["guid"])[0]["name"] == "Office"
    assert api.command("storeys")["storeys"]
    assert any(d["kind"] == "plan" for d in api.drawings())
    assert isinstance(api.schedule("rooms"), dict)


def test_deprecated_warns():
    with pytest.warns(DeprecationWarning):
        api.deprecated("old_function", "new_function")
