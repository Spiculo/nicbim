# SPDX-License-Identifier: GPL-3.0-or-later
"""W16.1: a level stores its own work plane."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_level_stores_and_returns_its_work_plane():
    assert call("new_project", "View planes")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    assert call("level_work_plane", level)["plane"] == {}
    r = call("set_level_work_plane", level, "true", "2.5", "0.3", "15", "90")
    assert r["ok"], r
    plane = call("level_work_plane", level)["plane"]
    assert plane["enabled"] is True and plane["z"] == pytest.approx(2.5)
    assert plane["angle"] == pytest.approx(0.3) and plane["tilt"] == pytest.approx(15)
    assert plane["bearing"] == pytest.approx(90)
    assert call("undo")["ok"]
    assert call("level_work_plane", level)["plane"] == {}
    assert not call("level_work_plane", "missing")["ok"]
    assert not call("set_level_work_plane", level, "true", "bad")["ok"]
