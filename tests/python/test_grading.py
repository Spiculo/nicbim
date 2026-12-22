# SPDX-License-Identifier: GPL-3.0-or-later
"""W7.3: grade a terrain to a point, sample spot elevations and slopes."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def terrain():
    assert call("new_project", "Grading")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    points = [[x, y, x / 10.0] for x in (0, 10) for y in (0, 10)]
    r = call("create_terrain", l1, json.dumps(points))
    assert r["ok"], r
    return {"l1": l1, "terrain": r["guid"]}


def test_grading_flattens_a_circle_and_spot_elevation_reads_it(terrain):
    before = call("terrain_spot_elevation", terrain["terrain"], 5, 5)
    assert before["ok"], before
    assert before["elevation"] == pytest.approx(0.5, abs=0.01)
    graded = call("grade_to_point", terrain["terrain"], 5, 5, 2.0, 2.0)
    assert graded["ok"], graded
    after = call("terrain_spot_elevation", terrain["terrain"], 5, 5)
    assert after["ok"], after
    assert after["elevation"] == pytest.approx(2.0, abs=0.01)
    assert call("undo")["ok"]  # the spot symbol added after grading
    assert call("undo")["ok"]  # the grading itself
    restored = call("terrain_slope_at", terrain["terrain"], 5, 5)
    assert restored["ok"], restored
    assert restored["elevation"] == pytest.approx(0.5, abs=0.01)


def test_slope_reports_percent_and_bearing(terrain):
    r = call("terrain_slope_at", terrain["terrain"], 5, 5)
    assert r["ok"], r
    assert r["slope"] == pytest.approx(10.0, abs=0.5)  # 1 m over 10 m
    assert r["bearing"] == pytest.approx(270.0, abs=1.0)  # downhill towards -X


def test_grading_refuses_bad_input(terrain):
    assert not call("grade_to_point", "missing", 5, 5, 1.0, 1.0)["ok"]
    assert not call("grade_to_point", terrain["terrain"], 5, 5, 1.0, 0.0)["ok"]
    assert not call("terrain_spot_elevation", terrain["terrain"], 99, 99)["ok"]
    assert not call("terrain_slope_at", terrain["terrain"], 99, 99)["ok"]


def test_grade_to_line_and_slope_arrow(terrain):
    arrow = call("slope_arrow", terrain["terrain"], terrain["l1"], 5, 5)
    assert arrow["ok"], arrow
    assert arrow["slope"] == pytest.approx(10.0, abs=0.5)
    assert arrow["bearing"] == pytest.approx(270.0, abs=1.0)
    shown = {a["guid"]: a for a in call("annotations", terrain["l1"])["annotations"]}
    assert shown[arrow["label"]]["text"] == "10.0%"
    graded = call("grade_to_line", terrain["terrain"], 0, 2, 10, 2, 1.5, 2.0)
    assert graded["ok"], graded
    sample = call("terrain_spot_elevation", terrain["terrain"], 5, 2)
    assert sample["ok"] and sample["elevation"] == pytest.approx(1.5, abs=0.01)
    assert not call("grade_to_line", terrain["terrain"], 0, 0, 0, 0, 1.0)["ok"]
    assert not call("grade_to_line", terrain["terrain"], 0, 0, 1, 0, 1.0, 0.0)["ok"]


def test_split_subregion_refines_the_mesh_and_applies_the_offset(terrain):
    region = call("create_subregion", terrain["terrain"],
                  json.dumps([[2, 2], [8, 2], [8, 8], [2, 8]]), "Plateau", "", 2.0)
    assert region["ok"], region
    listed = call("subregions", terrain["terrain"])["subregions"][0]
    assert listed["applied"] is False
    before = call("terrain_spot_elevation", terrain["terrain"], 5, 5)
    split = call("split_subregion", terrain["terrain"], region["id"])
    assert split["ok"], split
    after = call("terrain_spot_elevation", terrain["terrain"], 5, 5)
    assert after["elevation"] == pytest.approx(before["elevation"] + 2.0, abs=0.02)
    assert call("subregions", terrain["terrain"])["subregions"][0]["applied"] is True
    assert not call("split_subregion", terrain["terrain"], "missing")["ok"]
    flat = call("create_subregion", terrain["terrain"],
                json.dumps([[0, 0], [1, 0], [1, 1]]), "Flat", "", 0.0)
    assert not call("split_subregion", terrain["terrain"], flat["id"])["ok"]
