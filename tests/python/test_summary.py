# SPDX-License-Identifier: GPL-3.0-or-later
"""D391: the Properties panel's summary: type, level and measured quantities of the selection."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def props(*guids):
    return call("properties_multi", json.dumps(list(guids)))


def values(*guids):
    return {q["key"]: q for q in props(*guids)["quantities"]}


@pytest.fixture
def model():
    assert call("new_project", "Resumen")["ok"]
    level = call("storeys")["storeys"][0]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    wall = call("create_wall", level["guid"], t, 0, 0, 5, 0, 3.0, "", "")["guid"]
    plain = call("create_wall", level["guid"], t, 0, 9, 4, 9, 3.0, "", "")["guid"]
    d = call("opening_types", "door")["types"][0]
    door = call("insert_opening", "door", wall, d["guid"], 2.5, 0.9, 2.1, 0.0)["guid"]
    slab_type = call("slab_types")["types"][0]["guid"]
    slab = call("create_slab", level["guid"], slab_type, json.dumps([[0, 0], [6, 0], [6, 4], [0, 4]]), 0.0)
    assert slab["ok"], slab
    column = call("create_column", level["guid"], call("column_types")["types"][0]["guid"], 8, 0, 3.0, 0.0)["guid"]
    return {"level": level, "wall": wall, "plain": plain, "door": door, "slab": slab["guid"], "column": column}


def test_a_wall_shows_its_areas_and_volume(model):
    q = values(model["wall"])
    assert q["gross_side_area"]["value"] == pytest.approx(15.0)
    assert q["opening_area"]["value"] == pytest.approx(0.9 * 2.1)
    assert q["net_side_area"]["value"] == pytest.approx(15.0 - 1.89)
    assert q["volume"]["value"] == pytest.approx((15.0 - 1.89) * 0.3)
    assert q["net_side_area"]["kind"] == "area" and not q["net_side_area"]["total"]


def test_a_wall_without_openings_has_one_area(model):
    q = values(model["plain"])
    assert q["net_side_area"]["value"] == pytest.approx(12.0)
    assert "gross_side_area" not in q and "opening_area" not in q


def test_a_slab_shows_area_and_perimeter(model):
    q = values(model["slab"])
    assert q["area"]["value"] == pytest.approx(24.0) and q["perimeter"]["value"] == pytest.approx(20.0)


def test_a_column_shows_section_surface_and_volume(model):
    q = values(model["column"])
    assert q["volume"]["value"] == pytest.approx(q["section_area"]["value"] * 3.0, rel=1e-3)
    assert q["surface_area"]["value"] > 2 * q["section_area"]["value"]


def test_several_elements_add_up(model):
    q = values(model["wall"], model["plain"])
    assert q["net_side_area"]["value"] == pytest.approx(15.0 - 1.89 + 12.0)
    assert q["net_side_area"]["total"] and not q["net_side_area"]["varies"]


def test_a_quantity_some_elements_lack_is_left_out(model):
    q = values(model["wall"], model["slab"])
    assert "perimeter" not in q and "net_side_area" not in q
    assert q["volume"]["total"]


def test_type_and_level(model):
    p = props(model["wall"])
    assert p["type_name"] == {"value": "Exterior 300", "varies": False}
    assert p["level"] == {"value": model["level"]["name"], "varies": False}
    assert props(model["door"])["level"]["value"] == model["level"]["name"]  # its wall's level
    assert props(model["wall"], model["slab"])["type_name"]["varies"]


def test_a_closed_shape_shows_area_and_perimeter_and_a_line_its_length(model):
    level = model["level"]["guid"]
    ring = call("add_drafting", level, "polyline", json.dumps([[0, 0], [3, 0], [3, 2], [0, 2]]),
                json.dumps({"closed": True}))["guid"]
    q = values(ring)
    assert q["area"]["value"] == pytest.approx(6.0) and q["perimeter"]["value"] == pytest.approx(10.0)
    line = call("add_drafting", level, "line", json.dumps([[0, 0], [3, 4]]), "")["guid"]
    assert values(line)["length"]["value"] == pytest.approx(5.0)
    text = call("add_annotation", level, "text", json.dumps([[0, 0]]), "Hola")["guid"]
    assert props(text)["quantities"] == []


def test_the_summary_agrees_with_the_schedule(model):
    from kimbim import schedules

    row = schedules.collect_elements([b._model.by_guid(model["wall"])], [schedules._field("quantity", "volume")])[0]
    assert values(model["wall"])["volume"]["value"] == pytest.approx(row["values"]["quantity:volume"])
