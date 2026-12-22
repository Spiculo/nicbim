# SPDX-License-Identifier: GPL-3.0-or-later
"""W7.1: property lines with bearings and area."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_a_parcel_has_area_perimeter_and_bearings():
    assert call("new_project", "Parcels")["ok"]
    points = [[0, 0, 0], [10, 0, 0], [10, 6, 0], [0, 6, 0]]
    r = call("create_parcel", json.dumps(points), "Lot 1")
    assert r["ok"], r
    assert r["area"] == pytest.approx(60.0)
    listed = call("parcels")["parcels"]
    assert listed[0]["name"] == "Lot 1" and listed[0]["area"] == pytest.approx(60.0)
    assert listed[0]["perimeter"] == pytest.approx(32.0)
    assert len(listed[0]["segments"]) == 4
    assert listed[0]["segments"][0]["bearing"] == pytest.approx(90.0)  # east
    assert listed[0]["segments"][0]["distance"] == pytest.approx(10.0)
    assert call("delete_parcel", r["guid"])["ok"]
    assert not call("parcels")["parcels"]
    assert call("undo")["ok"]
    assert call("parcels")["parcels"][0]["guid"] == r["guid"]


def test_parcels_refuse_bad_input():
    assert call("new_project", "Parcels")["ok"]
    assert not call("create_parcel", json.dumps([[0, 0, 0], [1, 1, 0]]), "Bad")["ok"]
    assert not call("create_parcel", json.dumps([[0, 0], [1, 1]]), "Bad")["ok"]
    assert not call("delete_parcel", "missing")["ok"]
    assert not call("create_parcel_tag", "missing", 0, 0)["ok"]
