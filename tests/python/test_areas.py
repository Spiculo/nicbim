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
    assert shown[tag["guid"]]["text"] == "Zone A 12.00 m²"  # D392: its name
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


def _walls(level, *paths):
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    return [call("create_wall", level, t, *a, *b_, 3.0, "", "")["guid"] for a, b_ in paths]


def _box(level):
    return _walls(level, ((0, 0), (8, 0)), ((8, 0), (8, 4)), ((8, 4), (0, 4)), ((0, 4), (0, 0)))


def test_an_area_and_its_tag_are_one_step(flat):
    r = call("create_area", flat["l1"], json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]), "rentable", "Shop")
    assert r["ok"], r
    assert r["area"] == pytest.approx(12.0)
    shown = {a["guid"]: a for a in call("annotations", flat["l1"])["annotations"]}
    assert shown[r["tag"]]["text"] == "Shop 12.00 m²"
    b.undo()
    assert not call("annotations", flat["l1"])["annotations"]
    assert not call("create_area", flat["l1"], json.dumps([[0, 0], [4, 3], [4, 0], [0, 3]]))["ok"]  # crosses itself


def test_an_area_from_a_click_inside_walls(flat):
    _box(flat["l1"])
    r = call("create_area", flat["l1"], json.dumps([[4, 2]]), "gross")
    assert r["area"] == pytest.approx(7.7 * 3.7, abs=1e-3)
    assert not call("create_area", flat["l1"], json.dumps([[40, 2]]))["ok"]


def test_the_tag_of_an_edited_area_is_right_on_the_drawing_too(flat):
    r = call("create_area", flat["l1"], json.dumps([[0, 0], [4, 0], [4, 3], [0, 3]]), "rentable", "Shop")
    assert call("set_annotation_points", r["guid"], json.dumps([[0, 0], [5, 0], [5, 3], [0, 3]]))["ok"]
    from kimbim import drawgen as G

    storey = b._model.by_guid(flat["l1"])
    svg = "".join(G.plan_annotations(storey, lambda x, y, z: (x, y)))
    assert "Shop 15.00 m²" in svg


def test_a_room_separator_splits_a_room_and_undo_joins_it_again(flat):
    _box(flat["l1"])
    first = call("create_room", flat["l1"], 2, 2, "Kitchen")
    assert first["ok"], first

    def areas():
        return {r["name"]: r["area"] for r in call("rooms", flat["l1"])["rooms"]}

    whole = 7.7 * 3.7
    assert areas()["Kitchen"] == pytest.approx(whole, abs=1e-3)
    s = call("create_room_separator", flat["l1"], json.dumps([[4, 0.15], [4, 3.85]]))  # wall face to wall face
    assert s["ok"], s
    assert first["guid"] in s["geometry"]["changed"]  # the app redraws the re-fitted room
    assert areas()["Kitchen"] == pytest.approx(whole / 2, abs=1e-3)
    assert call("create_room", flat["l1"], 6, 2, "Living")["ok"]
    assert areas()["Living"] == pytest.approx(whole / 2, abs=1e-3)
    # moving it re-fits both rooms, in the same step
    assert call("set_annotation_points", s["guid"], json.dumps([[5, 0.15], [5, 3.85]]))["ok"]
    assert areas()["Kitchen"] == pytest.approx(4.85 * 3.7, abs=1e-3)
    assert areas()["Living"] == pytest.approx(2.85 * 3.7, abs=1e-3)
    b.undo()
    assert areas()["Kitchen"] == pytest.approx(whole / 2, abs=1e-3)


def test_a_room_separator_is_not_drawn_on_plans(flat):
    from kimbim import drafting as D

    storey = b._model.by_guid(flat["l1"])
    call("create_room_separator", flat["l1"], json.dumps([[0, 0], [4, 0]]))
    assert D.drawing_parts(storey, lambda x, y, z: (x, y)) == []
    call("add_drafting", flat["l1"], "line", json.dumps([[0, 1], [4, 1]]), "")
    assert len([p for p in D.drawing_parts(storey, lambda x, y, z: (x, y)) if p.startswith("<g")]) == 1
