# SPDX-License-Identifier: GPL-3.0-or-later
"""D395: the bill of quantities on sheets."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import quantitysheets as Q
from kimbim import settings as st
from kimbim import sheets as S


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def house():
    st.load(None)
    assert call("new_project", "Cantidades")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    t = next(x for x in call("wall_types")["types"] if x["name"] == "Exterior 300")["guid"]
    for a, c in (((0, 0), (8, 0)), ((8, 0), (8, 6)), ((8, 6), (0, 6)), ((0, 6), (0, 0))):
        assert call("create_wall", level, t, *a, *c, 3.0, "", "")["ok"]
    yield {"level": level, "type": t}
    st.load(None)


def entries(number):
    return S._schedule_entries(S._sheet(number))


def test_the_sheet_has_surfaces_and_volumes_and_follows_the_model(house):
    r = call("create_quantity_sheets")
    assert r["ok"] and r["sheets"] == ["Q01"], r
    svg = call("sheet_svg", "Q01")["svg"]
    assert ">Walls<" in svg and ">Building materials<" in svg and "Net area (m²)" in svg and "Volume (m³)" in svg
    # 28 m of wall, 3 m high, 0.3 m thick
    walls = S._schedule_data(entries("Q01")[0])
    by = {c["key"]: v for c, v in zip(walls["columns"], walls["totals"])}
    assert by["quantity:net_side_area"] == pytest.approx(84.0) and by["quantity:volume"] == pytest.approx(25.2)
    assert by["quantity:count"] == 4
    call("create_wall", house["level"], house["type"], 0, 3, 8, 3, 3.0, "", "")
    assert S._schedule_data(entries("Q01")[0])["totals"][1] == 5


def test_running_it_again_reuses_the_sheets_in_one_step(house):
    call("create_quantity_sheets")
    assert call("place_table", "Q01", "Mine", '["A"]', '[["1"]]')["ok"]
    r = call("create_quantity_sheets", json.dumps({"paper": "A4", "sections": ["quantities-walls"]}))
    assert r["sheets"] == ["Q01"]
    assert [e["scheme"]["id"] for e in entries("Q01")] == ["quantities-walls"]
    assert len(S._list_entries(S._sheet("Q01"))) == 1  # what the user placed stays
    assert call("quantity_sections")["chosen"] == ["quantities-walls"]
    b.undo()
    assert len(entries("Q01")) > 1


def test_long_tables_continue_and_lose_no_row(house, monkeypatch):
    scheme = Q.SECTIONS[0]
    for paper in S.PAPERS:
        w, h = S.PAPERS[paper]
        for count in (1, 5, 28, 29, 30, 31, 32, 200):
            pages = Q._layout([(scheme, 4, True), (scheme, count, True)], paper)
            title = (w - S.MARGIN - S.TITLE_W, h - S.MARGIN - S.TITLE_H)
            boxes = [[] for _ in pages]
            expected = 0
            tables = [(i, e) for i, page in enumerate(pages) for e in page][1:]
            for i, e in tables:
                first, last = e.get("rows", [0, None])
                assert first == expected and (last is None or last > first)
                rows = (count if last is None else last) - first
                expected = first + rows
                bottom = e["y"] + S.TABLE_TITLE_H + S.TABLE_HEADER_H + (rows + (last is None)) * S.TABLE_ROW_H
                assert bottom <= h - S.MARGIN and e["x"] + e["width"] <= w - S.MARGIN
                assert bottom <= title[1] or e["x"] + e["width"] <= title[0], (paper, count, e)
                boxes[i].append(e)
            assert expected == count and tables[-1][1].get("rows", [0, None])[1] is None


def test_a_continued_table_shows_its_part_and_totals_at_the_end(house):
    for i in range(6):
        call("create_wall", house["level"], house["type"], i, 10, i, 12, 3.0, "", "")
    base = {"scheme": "walls", "merge": False}
    head, tail = S._schedule_data({**base, "rows": [0, 7]}), S._schedule_data({**base, "rows": [7, None]})
    assert (len(head["rows"]), len(tail["rows"])) == (7, 3)
    assert head["totals"] == [] and any(tail["totals"]) and tail["scheme"]["name"] == "Walls (continued)"


def test_a_roof_counts_its_sloping_area(house):
    r = call("create_roof", house["level"], json.dumps([[0, 0], [8, 0], [8, 6], [0, 6]]), "gable", 45, 0.2, 3.0)
    assert r["ok"], r
    from kimbim import schedules as Sch

    data = Sch.compute(next(s for s in Q.SECTIONS if s["id"] == "quantities-roofs"), True)
    by = {c["key"]: v for c, v in zip(data["columns"], data["rows"][0]["values"])}
    assert by["quantity:area"] == pytest.approx(48 * 2 ** 0.5, rel=0.15)


def test_refusals(house):
    assert "paper" in call("create_quantity_sheets", '{"paper": "B9"}')["error"]
    assert not call("create_quantity_sheets", '{"sections": ["nope"]}')["ok"]
    assert not call("create_quantity_sheets", '{"sections": []}')["ok"]
    assert not call("create_quantity_sheets", "[1]")["ok"]
    call("new_project", "Vacio")
    assert "nothing to count" in call("create_quantity_sheets")["error"]


def test_prices_go_to_the_rows_and_a_summary(house):
    door = call("opening_types", "door")["types"][0]
    wall = b._model.by_type("IfcWall")[0].GlobalId
    assert call("insert_opening", "door", wall, door["guid"], 2.0, 1.0, 2.0, 0.0)["ok"]
    assert call("set_cost_rates", json.dumps([{"type": "Exterior 300", "rate": 100, "unit": "m2"},
                                              {"type": door["name"], "rate": 250, "unit": "pcs"}]))["ok"]
    estimate = call("cost_estimate")
    assert estimate["total"] == pytest.approx(82 * 100 + 250)  # 28 x 3 m of wall less a 1 x 2 m door
    r = call("create_quantity_sheets", json.dumps({"prices": True, "currency": "€", "language": "es"}))
    assert r["ok"], r
    svg = call("sheet_svg", "Q01")["svg"]
    for text in (">Muros<", "Sup. neta (m²)", "Precio unitario (€)", "Importe (€)", ">Resumen de costes<", ">Puertas<", ">Lámina<"):
        assert text in svg, text
    walls = S._schedule_data(entries("Q01")[0])
    by = {c["key"]: v for c, v in zip(walls["columns"], walls["totals"])}
    assert by["quantity:cost"] == pytest.approx(8200)
    summary = next(e for e in entries("Q01") if e["scheme"]["id"] == "quantities-summary")
    assert S._schedule_data(summary)["totals"][1] == pytest.approx(estimate["total"])
    state = call("quantity_sections")
    assert state["prices"] and state["language"] == "es" and state["currency"] == "€"
    b.undo()  # the sheets and the settings together
    assert st.current()["document_language"] == "en" and call("sheets")["sheets"] == [] or "Q01" not in str(call("sheets"))


def test_a_rate_measures_in_its_own_unit(house):
    def quantity(unit):
        assert call("set_cost_rates", json.dumps([{"type": "Exterior 300", "unit": unit, "rate": 1}]))["ok"]
        rows = call("cost_estimate")["rows"]
        return next(r for r in rows if r["type"] == "Exterior 300")["quantity"]

    assert (quantity("m3"), quantity("m2"), quantity("m"), quantity("pcs")) == pytest.approx((25.2, 84, 28, 4))
