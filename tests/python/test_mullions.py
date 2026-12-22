# SPDX-License-Identifier: GPL-3.0-or-later
"""W8.2: a square corner post joins two curtain walls that share an end."""
import json

import ifcopenshell.util.element

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_corner_post_joins_two_curtain_walls():
    assert call("new_project", "Curtain corners")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    first = call("create_curtain_wall", level, 0, 0, 6, 0, 3.0)["guid"]
    second = call("create_curtain_wall", level, 6, 0, 6, 4, 3.0)["guid"]
    corner = call("create_corner", first, second, 0.1, "Steel")
    assert corner["ok"], corner
    assert corner["point"] == [6.0, 0.0]
    assert corner["size"] == 0.1 and corner["height"] == 3.0
    post = b._model.by_guid(corner["guid"])
    assert post.is_a("IfcMember") and post.Representation is not None
    data = ifcopenshell.util.element.get_pset(post, "KIMBIM_CurtainCorner")
    assert data["WallA"] == first and data["WallB"] == second
    listed = call("curtain_corners", first)["corners"]
    assert len(listed) == 1 and listed[0]["walls"] == [first, second]
    assert call("delete_corner", corner["guid"])["ok"]
    assert call("curtain_corners")["corners"] == []
    assert call("undo")["ok"]
    assert len(call("curtain_corners")["corners"]) == 1
    other = call("create_curtain_wall", level, 20, 20, 24, 20, 3.0)["guid"]
    assert not call("create_corner", first, other)["ok"]
    assert not call("create_corner", first, first)["ok"]
    assert not call("create_corner", first, second, 0.01)["ok"]
