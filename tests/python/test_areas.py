# SPDX-License-Identifier: GPL-3.0-or-later
"""W12.2: area boundaries, tags and scheme totals."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "Areas")["ok"]
    return {"l1": call("storeys")["storeys"][0]["guid"]}


def test_area_boundaries_feed_the_area_plan_and_tags_follow_them(flat):
    r = call("create_area_boundary", flat["l1"], json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]),
             "rentable", "Zone A")
    assert r["ok"], r
    assert r["area"] == pytest.approx(12.0)
    bounds = call("area_boundaries", flat["l1"])["boundaries"]
    assert bounds[0]["name"] == "Zone A" and bounds[0]["scheme"] == "rentable"
    tag = call("create_area_tag", flat["l1"], 2, 1.5)
    assert tag["ok"], tag
    shown = {a["guid"]: a for a in call("annotations", flat["l1"])["annotations"]}
    assert shown[tag["guid"]]["text"] == "Rentable 12.00 m²"
    plan = call("area_plan", flat["l1"])
    assert plan["schemes"]["rentable"] == pytest.approx(12.0)
    assert plan["boundaries"][0]["guid"] == r["guid"]
    assert call("delete_area_boundary", r["guid"])["ok"]
    assert not call("area_boundaries", flat["l1"])["boundaries"]


def test_marking_an_existing_closed_polyline(flat):
    shape = call("add_drafting", flat["l1"], "polyline",
                 json.dumps([[0, 0], [2, 0], [2, 2], [0, 2]]), json.dumps({"closed": True}))["guid"]
    r = call("mark_area_boundary", shape, "gross", "Gross zone")
    assert r["ok"], r
    assert r["area"] == pytest.approx(4.0)
    assert call("area_plan", flat["l1"])["schemes"]["gross"] == pytest.approx(4.0)
    assert not call("mark_area_boundary", shape, "other", "")["ok"]


def test_area_boundaries_refuse_bad_input(flat):
    assert not call("create_area_boundary", flat["l1"], json.dumps([[0, 0], [1, 1]]), "rentable")["ok"]
    assert not call("create_area_boundary", flat["l1"], json.dumps([[0, 0], [1, 0], [1, 1]]), "other")["ok"]
    assert not call("create_area_tag", flat["l1"], 9, 9)["ok"]
    assert not call("delete_area_boundary", flat["l1"])["ok"]


def test_area_colour_scheme_fills_the_plan_and_shows_a_legend(flat):
    wall_type = call("wall_types")["types"][0]["guid"]
    assert call("create_wall", flat["l1"], wall_type, 0, 0, 4, 0, 3.0)["ok"]
    assert call("create_area_boundary", flat["l1"], json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]),
                "rentable", "Zone A")["ok"]
    scheme = call("set_area_color_scheme", json.dumps({"by": "scheme",
        "entries": {"rentable": "#00ff00"}, "legend": True}))
    assert scheme["ok"], scheme
    shown = call("area_color_scheme")
    assert shown["by"] == "scheme" and shown["values"] == ["rentable"]
    assert shown["boundaries"][0]["colour"] == "#00ff00"
    assert call("create_drawings")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'fill="#00ff00"' in svg
    assert 'data-kimbim="area-legend"' in svg and ">Rentable</text>" in svg and ">Areas</text>" in svg
    assert call("set_area_color_scheme", json.dumps({"legend": False}))["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'data-kimbim="area-legend"' not in svg
    assert not call("set_area_color_scheme", json.dumps({"entries": {"rentable": "green"}}))["ok"]
    assert call("set_area_color_scheme", json.dumps({"entries": {}, "legend": False}))["ok"]
    assert 'fill="#00ff00"' not in call("generate_drawing", plan["guid"], "")["svg"]
