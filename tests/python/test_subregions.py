# SPDX-License-Identifier: GPL-3.0-or-later
"""W7.2: terrain subregions with material, offset and cut/fill."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def terrain():
    assert call("new_project", "Subregions")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    points = [[x, y, x / 10.0] for x in (0, 10) for y in (0, 10)]
    r = call("create_terrain", l1, json.dumps(points))
    assert r["ok"], r
    return {"l1": l1, "terrain": r["guid"]}


def test_a_subregion_reports_area_and_cut_fill(terrain):
    r = call("create_subregion", terrain["terrain"], json.dumps([[2, 2], [8, 2], [8, 8], [2, 8]]),
             "Pad", "Concrete", 1.0)
    assert r["ok"], r
    assert r["area"] == pytest.approx(36.0)
    listed = call("subregions", terrain["terrain"])["subregions"]
    assert listed[0]["name"] == "Pad" and listed[0]["material"] == "Concrete"
    assert listed[0]["area"] == pytest.approx(36.0)
    assert listed[0]["fill"] > 0 and listed[0]["cut"] == 0
    assert listed[0]["min_z"] >= 0.0 and listed[0]["max_z"] <= 1.0
    assert call("delete_subregion", terrain["terrain"], r["id"])["ok"]
    assert not call("subregions", terrain["terrain"])["subregions"]
    assert call("undo")["ok"]
    assert call("subregions", terrain["terrain"])["subregions"][0]["id"] == r["id"]


def test_subregions_refuse_bad_input(terrain):
    assert not call("create_subregion", "missing", json.dumps([[0, 0], [1, 1]]), "Bad")["ok"]
    assert not call("create_subregion", terrain["terrain"], json.dumps([[0, 0], [1, 1]]), "Bad")["ok"]
    assert not call("create_subregion", terrain["terrain"],
                    json.dumps([[0, 0], [1, 0], [1, 1]]), "Bad", "", 1000)["ok"]
    assert not call("delete_subregion", terrain["terrain"], "missing")["ok"]
