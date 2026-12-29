# SPDX-License-Identifier: GPL-3.0-or-later
"""D393: 2D drawing on sections and elevations (lines, fills, text, dimensions on the facade itself)."""
import json
import re

import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import ifcopenshell.validate
import numpy as np
import pytest

from kimbim import app_bridge as b
from kimbim import drawings as DR
from kimbim import settings as st
from kimbim import viewdraft as V


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def pts(*p):
    return json.dumps([list(x) for x in p])


@pytest.fixture
def house():
    st.load(None)
    assert call("new_project", "Fachada")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    for a, c in (((0, 0), (8, 0)), ((8, 0), (8, 6)), ((8, 6), (0, 6)), ((0, 6), (0, 0))):
        assert call("create_wall", level, t, *a, *c, 3.0, "", "")["ok"]
    if not call("drawings")["drawings"]:
        call("create_drawings")
    by_side = {d["side"]: d["guid"] for d in call("drawings")["drawings"] if d["kind"] == "elevation"}
    plan = next((d["guid"] for d in call("drawings")["drawings"] if d["kind"] == "plan"), "")
    yield {"level": level, **by_side, "plan": plan}
    st.load(None)


def drawn(guid):
    r = call("view_annotations", guid)
    assert r["ok"], r
    return {a["guid"]: a for a in r["annotations"]}


def world(guid):
    m = ifcopenshell.util.placement.get_local_placement(b._model.by_guid(guid).ObjectPlacement)
    return np.array(m[:3, 3], dtype=float) * ifcopenshell.util.unit.calculate_unit_scale(b._model)


def test_a_line_on_the_south_elevation_stands_on_the_facade_plane(house):
    r = call("add_view_annotation", house["south"], "line", pts((1, 2), (5, 2)))
    assert r["ok"], r
    assert drawn(house["south"])[r["guid"]]["points"] == [[1.0, 2.0], [5.0, 2.0]]
    x, _y, z = world(r["guid"])
    assert (x, z) == pytest.approx((1.0, 2.0))  # u runs with +X seen from the south, v is the elevation
    assert drawn(house["north"]) == {}  # only on its drawing
    assert call("annotations", house["level"])["annotations"] == []  # never on the plan


def test_world_points_are_projected(house):
    r = call("add_view_annotation", house["north"], "line", pts((1, 6, 2.5), (5, 6, 2.5)))
    line = drawn(house["north"])[r["guid"]]["points"]
    assert line == [[-1.0, 2.5], [-5.0, 2.5]]  # seen from the north, +X runs to the left
    assert world(r["guid"])[0] == pytest.approx(1.0)


def test_a_vertical_dimension_measures_the_height(house):
    r = call("add_view_annotation", house["south"], "dimension", pts((0, 0), (0, 3), (-1, 0)))
    assert drawn(house["south"])[r["guid"]]["text"] == "3.00"


def test_the_drawing_shows_fills_under_and_the_rest_over_the_lines(house):
    fill = call("add_view_annotation", house["south"], "fill", pts((0, 0), (8, 0), (8, 1), (0, 1)), "",
                json.dumps({"pattern": "Brick"}))
    text = call("add_view_annotation", house["south"], "text", pts((2, 2)), "Piedra & cal")
    assert fill["ok"] and text["ok"]
    r = call("generate_drawing", house["south"])
    assert r["ok"], r
    svg = r["svg"]
    lines = svg.index('class="section"')
    assert svg.index(fill["guid"]) < lines < svg.index(text["guid"])
    assert "Piedra &amp; cal" in svg
    assert fill["guid"] not in call("generate_drawing", house["north"])["svg"]
    # the fill's outline is where the wall is: 8 m wide at 1:100
    d = re.search(rf'data-drafting="fill" ifc:guid="{re.escape(fill["guid"])}"(.*?)</g>', svg, re.S).group(1)
    xs = [float(x) for x in re.findall(r"[ML]([-\d.]+),", re.findall(r'd="(M[^"]*Z)"', d)[-1])]
    assert max(xs) - min(xs) == pytest.approx(80.0, abs=0.01)


def test_editing_keeps_the_generated_linework(house, monkeypatch):
    assert call("generate_drawing", house["south"])["ok"]
    monkeypatch.setattr(DR, "_worker_generate", lambda *a: pytest.fail("the drawing was generated again"))
    monkeypatch.setattr(DR, "_generate_once", lambda *a: pytest.fail("the drawing was generated again"))

    def row():
        return next(d for d in call("drawings")["drawings"] if d["guid"] == house["south"])

    before = row()
    assert not before["stale"]
    r = call("add_view_annotation", house["south"], "text", pts((2, 2)), "Uno")
    after = row()
    assert not after["stale"] and after["drawn"] != before["drawn"]
    assert "Uno" in call("redraw_view_drawing", house["south"])["svg"]
    assert call("set_annotation_text", r["guid"], "Dos")["ok"]
    assert call("set_annotation_size", r["guid"], "5")["ok"]
    svg = call("redraw_view_drawing", house["south"])["svg"]
    assert "Dos" in svg and "Uno" not in svg and not row()["stale"]
    assert call("move_view_annotations", json.dumps([r["guid"]]), 1.0, -0.5)["ok"]
    assert drawn(house["south"])[r["guid"]]["points"] == [[3.0, 1.5]]
    assert call("delete_elements", json.dumps([r["guid"]]))["ok"]
    assert not row()["stale"] and "Dos" not in call("redraw_view_drawing", house["south"])["svg"]
    b.undo()
    assert "Dos" in call("redraw_view_drawing", house["south"])["svg"] and not row()["stale"]


def test_it_stays_in_place_when_the_template_elevation_follows_the_model(house):
    r = call("add_view_annotation", house["south"], "line", pts((1, 2), (5, 2)))

    def left():
        svg = call("generate_drawing", house["south"])["svg"]
        d = re.search(rf'data-drafting="line" ifc:guid="{re.escape(r["guid"])}".*?d="M([-\d.]+),', svg, re.S)
        wall = min(float(x) for x in re.findall(r"[ML]([-\d.]+),", svg[svg.index('class="section"'):].split("kimbim-")[0]))
        return float(d.group(1)) - wall

    assert left() == pytest.approx(10.0, abs=2.0)  # 1 m from the wall's axis at 1:100
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    call("create_wall", house["level"], t, -5, 0, 0, 0, 3.0, "", "")  # the elevation grows to the left
    assert left() == pytest.approx(60.0, abs=2.0)


def test_deleting_the_drawing_takes_what_was_drawn_on_it(house):
    r = call("add_view_annotation", house["south"], "line", pts((1, 2), (5, 2)))
    assert call("delete_drawing", house["south"])["ok"]
    with pytest.raises(RuntimeError):
        b._model.by_guid(r["guid"])
    b.undo()
    assert drawn(house["south"])


def test_refusals_and_a_valid_file(house):
    assert "plan view" in call("add_view_annotation", house["plan"], "line", pts((0, 0), (1, 0)))["error"]
    assert not call("add_view_annotation", house["south"], "text", pts((0, 0)), " ")["ok"]
    assert not call("add_view_annotation", house["south"], "line", pts((0, 0), (0, 0)))["ok"]
    assert not call("add_view_annotation", house["south"], "line", "[[0]]")["ok"]
    assert not call("redraw_view_drawing", house["south"])["ok"]  # nothing generated yet
    for kind, p, text in (("rectangle", ((0, 0), (1, 1)), ""), ("circle", ((0, 0), (1, 1)), ""),
                          ("leader", ((0, 0), (1, 1)), "Nota"), ("fill", ((0, 0), (1, 0), (1, 1)), "")):
        assert call("add_view_annotation", house["south"], kind, pts(*p), text)["ok"]
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    assert logger.statements == []


def test_dxf_export_has_the_elements(house, tmp_path):
    call("add_view_annotation", house["south"], "text", pts((2, 2)), "Revoque")
    out = tmp_path / "south.dxf"
    r = call("export_drawing_dxf", house["south"], str(out))
    assert r["ok"], r
    assert "Revoque" in out.read_text(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------- D401: editing, tags, enclosed areas, finishes

@pytest.fixture
def facade(house):
    """The south wall has a window; its elevation is generated."""
    walls = {w.id(): w for w in b._model.by_type("IfcWall")}
    south = min(walls.values(), key=lambda w: ifcopenshell.util.placement.get_local_placement(w.ObjectPlacement)[1][3])
    kind = call("opening_types", "window")["types"][0]["guid"]
    r = call("insert_opening", "window", south.GlobalId, kind, 4.0, 1.2, 1.0, 1.0)
    assert r["ok"], r
    assert call("generate_drawing", house["south"])["ok"]
    return {**house, "wall": south, "window": b._model.by_type("IfcWindow")[0]}


def test_a_point_moves_and_the_dimension_measures_again(house):
    line = call("add_view_annotation", house["south"], "polyline", pts((0, 0), (2, 0), (2, 2)))["guid"]
    assert call("set_view_points", line, pts((1, 1), (2, 0), (3, 2), (4, 4)))["ok"]
    assert drawn(house["south"])[line]["points"] == [[1, 1], [2, 0], [3, 2], [4, 4]]
    size = call("add_view_annotation", house["south"], "dimension", pts((0, 0), (0, 3), (-1, 0)))["guid"]
    assert call("set_view_points", size, pts((0, 0), (0, 2.5), (-1, 0)))["ok"]
    assert drawn(house["south"])[size]["text"] == "2.50"
    call("undo")
    assert drawn(house["south"])[size]["text"] == "3.00"
    assert not call("set_view_points", line, pts((1, 1)))["ok"]


def test_a_rectangle_stops_being_one_and_curves(house):
    r = call("add_view_annotation", house["south"], "rectangle", pts((0, 0), (2, 1)))["guid"]
    assert call("set_view_points", r, pts((0, 0), (2, 0), (3, 1), (0, 1)), json.dumps([0, 0.5, 0, 0]))["ok"]
    a = drawn(house["south"])[r]
    assert a["bulges"] == [0, 0.5, 0, 0] and len(a["curves"][0]) > 8
    assert call("set_view_points", r, pts((0, 0), (2, 0), (3, 1)))["ok"]  # one point less: its arcs go
    assert drawn(house["south"])[r]["bulges"] == []


def test_trim_keeps_the_side_clicked_and_extends_the_near_end(house):
    line = call("add_view_annotation", house["south"], "line", pts((0, 1), (6, 1)))["guid"]
    assert call("trim_view_annotation", line, 1, 1, 4, 0, 4, 3)["ok"]
    assert drawn(house["south"])[line]["points"] == [[0, 1], [4, 1]]
    assert call("trim_view_annotation", line, 3.5, 1, 7, 0, 7, 3)["ok"]
    assert drawn(house["south"])[line]["points"] == [[0, 1], [7, 1]]
    assert not call("trim_view_annotation", line, 1, 1, 0, 2, 5, 2)["ok"]  # parallel
    path = call("add_view_annotation", house["south"], "polyline", pts((0, 0), (3, 0), (3, 3), (6, 3)))["guid"]
    assert call("trim_view_annotation", path, 3, 1.5, 0, 2, 9, 2)["ok"]
    assert drawn(house["south"])[path]["points"] == [[0, 0], [3, 0], [3, 2]]


def test_offset_goes_through_the_point(house):
    south = house["south"]

    def offset(guid, u, v):
        made = call("offset_view_annotation", guid, u, v)
        return drawn(south)[made["guid"]]

    line = call("add_view_annotation", south, "line", pts((0, 1), (6, 1)))["guid"]
    copy = call("offset_view_annotation", line, 2, 1.4)["guid"]
    assert drawn(south)[copy]["points"] == [[0, 1.4], [6, 1.4]]
    box = call("add_view_annotation", south, "rectangle", pts((0, 0), (4, 2)))["guid"]
    inner = offset(box, 0.25, 1)
    assert sorted(inner["points"]) == [[0.25, 0.25], [0.25, 1.75], [3.75, 0.25], [3.75, 1.75]] and inner["closed"]
    outer = offset(box, 4.5, 1)
    assert [-0.5, -0.5] in outer["points"]
    corner = call("add_view_annotation", south, "polyline", pts((0, 0), (3, 0), (3, 3)))["guid"]
    assert offset(corner, 1, 0.5)["points"] == [[0, 0.5], [2.5, 0.5], [2.5, 3]]
    circle = call("add_view_annotation", south, "circle", pts((0, 0), (1, 0)))["guid"]
    assert offset(circle, 0, 2)["points"] == [[0, 0], [2, 0]]


def test_a_fill_of_the_wall_leaves_the_window_open(facade):
    r = call("fill_view_at", facade["south"], 1.0, 1.5, json.dumps({"pattern": "Brick", "show_area": True}))
    assert r["ok"], r
    fill = drawn(facade["south"])[r["guid"]]
    w, h = (float(v) * ifcopenshell.util.unit.calculate_unit_scale(b._model)
            for v in (facade["window"].OverallWidth, facade["window"].OverallHeight))
    assert len(fill["curves"]) == 2  # the face and the window's hole
    svg = call("redraw_view_drawing", facade["south"])["svg"]
    area = float(re.search(r">([\d.]+) m²<", svg).group(1))
    u = [p[0] for p in fill["points"]]
    v = [p[1] for p in fill["points"]]
    assert area == pytest.approx((max(u) - min(u)) * (max(v) - min(v)) - w * h, abs=0.06)
    assert call("move_view_annotations", json.dumps([r["guid"]]), 0.0, 1.0)["ok"]
    before = drawn(facade["south"])[r["guid"]]["curves"][1][0]
    points = drawn(facade["south"])[r["guid"]]["points"]
    points[0] = [points[0][0] - 0.5, points[0][1]]
    assert call("set_view_points", r["guid"], json.dumps(points))["ok"]
    assert drawn(facade["south"])[r["guid"]]["curves"][1][0] == pytest.approx(before)  # the hole did not move
    assert not call("fill_view_at", facade["south"], 30, 30)["ok"]


def test_the_element_at_a_point_and_its_tag(facade):
    window = facade["window"]
    m = ifcopenshell.util.placement.get_local_placement(window.ObjectPlacement)
    s = ifcopenshell.util.unit.calculate_unit_scale(b._model)
    u, v = m[0][3] * s + window.OverallWidth * s / 2, m[2][3] * s + window.OverallHeight * s / 2
    assert call("element_at", facade["south"], u, v)["guid"] == window.GlobalId
    hit = call("element_at", facade["south"], 0.5, 0.5)
    assert hit["guid"] == facade["wall"].GlobalId and hit["normal"] == pytest.approx([0, -1, 0])
    r = call("tag_on_view", facade["south"], u, v, json.dumps({"at": [u + 1, v + 2], "template": "$mark|name$"}))
    assert r["ok"], r
    assert drawn(facade["south"])[r["guid"]]["kind"] == "leader"
    before = drawn(facade["south"])[r["guid"]]["points"]
    assert call("slide_openings", json.dumps([window.GlobalId]), 0.5, 0.0)["ok"]
    after = drawn(facade["south"])[r["guid"]]["points"]
    assert after[0][0] - before[0][0] == pytest.approx(0.5, abs=1e-6)
    assert call("delete_elements", json.dumps([window.GlobalId]))["ok"]
    assert r["guid"] not in drawn(facade["south"])


def test_a_fill_becomes_a_finish_of_the_wall(facade):
    fill = call("fill_view_at", facade["south"], 1.0, 1.5)["guid"]
    name = b._model.by_type("IfcMaterial")[0].Name
    r = call("apply_fill", fill, name)
    assert r["ok"], r
    finish = b._model.by_guid(r["guids"][0])
    assert len(r["guids"]) == 1 and finish.is_a("IfcCovering")
    face = V._mesh(facade["wall"])[:, :, 1].min()
    assert V._mesh(finish)[:, :, 1].min() == pytest.approx(face - 0.005, abs=1e-6)  # on the wall's outer face
    drawn_area = r["area"]
    assert 15 < drawn_area < 25
    again = call("apply_fill", fill, name)
    assert again["area"] == pytest.approx(drawn_area) and len(b._model.by_type("IfcCovering")) == 1
    assert [p["material"] for p in call("painted_faces")["painted"]] == [name]
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    assert [e for e in logger.statements if "Covering" in str(e.get("instance")) or "Annotation" in str(e.get("instance"))] == []
    call("undo")
    call("undo")
    assert not b._model.by_type("IfcCovering")


def test_a_text_on_an_elevation_has_its_font(house):
    """D393, D419: the font role of a text goes to the drawing, also when it is drawn on an elevation."""
    text = call("add_view_annotation", house["south"], "text", pts((2, 2)), "Norte")
    assert call("set_annotation_font", text["guid"], "heading")["ok"]
    svg = call("generate_drawing", house["south"])["svg"]
    assert re.search(rf'ifc:guid="{re.escape(text["guid"])}"[^>]*data-font="heading"', svg)
