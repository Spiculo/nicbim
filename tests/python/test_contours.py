# SPDX-License-Identifier: GPL-3.0-or-later
"""W7.4: terrain contours and the site-plan worksheet."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def terrain():
    assert call("new_project", "Site")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    points = [[x, y, x / 10.0] for x in (0, 10) for y in (0, 10)]
    r = call("create_terrain", l1, json.dumps(points))
    assert r["ok"], r
    return {"l1": l1, "terrain": r["guid"]}


def test_terrain_contours_are_lines_at_the_interval(terrain):
    r = call("terrain_contours", terrain["terrain"], "1")
    assert r["ok"], r
    assert r["count"] > 0
    elevations = {c["elevation"] for c in r["contours"]}
    assert 1.0 in elevations  # the slope spans 0..1 m
    assert all(abs(e / 1.0 - round(e / 1.0)) < 1e-9 for e in elevations)  # interval multiples
    assert all(len(c["points"]) >= 2 for c in r["contours"])


def test_a_site_plan_worksheet_has_contours_and_a_north_arrow(terrain):
    r = call("create_site_plan", "Site Plan", terrain["terrain"], "1")
    assert r["ok"], r
    assert r["contours"] > 0
    worksheet = next(w for w in call("worksheets")["worksheets"] if w["guid"] == r["guid"])
    assert worksheet["name"] == "Site Plan"
    shown = call("annotations", r["guid"])["annotations"]
    assert len(shown) >= 2  # contour + north arrow


def test_a_site_plan_can_include_spot_levels(terrain):
    r = call("create_site_plan", "Levels", terrain["terrain"], "1", "4")
    assert r["ok"], r
    assert r["spots"] >= 4
    shown = call("annotations", r["guid"])["annotations"]
    labels = [a["text"] for a in shown if a["text"]]
    assert labels
    for label in labels:
        float(label)  # every site-plan label is an elevation
    assert call("undo")["ok"]  # contours, parcels, arrow and spots in one step
    assert call("worksheets")["worksheets"] == []


def test_contours_refuse_bad_input(terrain):
    assert not call("terrain_contours", "missing", "1")["ok"]
    assert not call("terrain_contours", terrain["terrain"], "0")["ok"]
    assert not call("create_site_plan", "Bad", "missing", "1")["ok"]


def test_site_plan_spot_levels(terrain):
    plan = call("create_site_plan", "Site Plan", terrain["terrain"], "1")
    assert plan["ok"], plan
    before = len(call("annotations", plan["guid"])["annotations"])
    spot = call("site_spot_level", plan["guid"], terrain["terrain"], 5, 5)
    assert spot["ok"], spot
    assert spot["elevation"] == pytest.approx(0.5, abs=0.02)
    shown = call("annotations", plan["guid"])["annotations"]
    assert any(a["text"] == "0.50" for a in shown)
    anchored = len(shown)
    assert anchored > before
    grid = call("site_spot_grid", plan["guid"], terrain["terrain"], 3.0)
    assert grid["ok"], grid
    assert grid["count"] >= 4
    assert len(call("annotations", plan["guid"])["annotations"]) > anchored
    assert call("undo")["ok"]  # the whole grid in one step
    assert len(call("annotations", plan["guid"])["annotations"]) == anchored
    assert not call("site_spot_grid", plan["guid"], terrain["terrain"], 0.1)["ok"]
    assert not call("site_spot_level", plan["guid"], terrain["terrain"], 99, 99)["ok"]
