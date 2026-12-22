# SPDX-License-Identifier: GPL-3.0-or-later
"""Schedules and quantities (doc 14 §15, D77): built-in and custom schemes in the project settings,
quantities checked on the sample house's known geometry, merging identical items, editing cells, export."""
import csv
import json
import sys
from pathlib import Path

import ifcopenshell.api.pset
import pytest

from kimbim import app_bridge as b
from kimbim import schedules as S
from kimbim import settings

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_house  # noqa: E402


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture(scope="module")
def house_file(tmp_path_factory):
    path = tmp_path_factory.mktemp("house") / "house.ifc"
    make_house.build(str(path))
    return str(path)


@pytest.fixture
def house(house_file):
    assert call("open_model", house_file)["ok"]


def table(sid, merge=False):
    d = call("schedule", sid, "true" if merge else "false")
    assert d["ok"], d
    keys = [c["key"] for c in d["columns"]]
    rows = [dict(zip(keys, r["values"]), _guids=r["guids"], _count=r["count"], _varies=dict(zip(keys, r["varies"])))
            for r in d["rows"]]
    return d, rows, dict(zip(keys, d["totals"]))


def test_builtin_schemes(house):
    ids = [s["id"] for s in call("schedule_schemes")["schemes"]]
    assert ids == ["doors", "windows", "walls", "slabs", "columns", "beams", "materials", "rooms", "parts",
                   "ducts", "pipes", "fixtures", "electrical", "structure"]


def test_wall_face_lengths(house):
    # D92: the walls schedule shows the inside and outside face lengths (the axis length for straight walls).
    _, walls, _ = table("walls")
    for w in walls:
        assert w["quantity:inside_face_length"] == pytest.approx(w["quantity:length"])
        assert w["quantity:outside_face_length"] == pytest.approx(w["quantity:length"])


def test_minimum_opening_area_to_deduct(house):
    # D92: by default (0) every opening is deducted; above a threshold, none is.
    _, walls, _ = table("walls")
    l1 = [w for w in walls if w["info:level"] == "Level 1"]
    assert sum(w["quantity:opening_area"] for w in l1) == pytest.approx(0.9 * 2.1 + 4 * 1.44)
    scheme = {"name": "No small openings", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "opening_area"}], "min_opening_area": 10.0}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["ok"] and all(r["values"][0] == 0.0 for r in d["rows"])


def test_minimum_opening_area_is_part_of_the_record_cache(house):
    """The records cache used to ignore min_opening_area: the second scheme reused the first's rows."""
    scheme = {"name": "Opening area cache", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "opening_area"}], "min_opening_area": 0}
    first = json.loads(b.schedule(json.dumps(scheme)))
    second = json.loads(b.schedule(json.dumps({**scheme, "min_opening_area": 10})))
    assert first["ok"] and second["ok"]
    assert sum(r["values"][0] for r in first["rows"]) == pytest.approx(15.3)
    assert sum(r["values"][0] for r in second["rows"]) == 0


def _wall_filter(rules, op="and", fields=None, unit=None):
    scheme = {"name": "Filtered walls", "classes": ["IfcWall"],
              "fields": fields or [{"source": "attribute", "name": "Name"},
                                   {"source": "info", "name": "level"},
                                   {"source": "quantity", "name": "length"}],
              "filters": {"op": op, "rules": rules}}
    if unit:
        scheme["unit"] = unit
    data = json.loads(b.schedule(json.dumps(scheme)))
    assert data["ok"], data
    return data


def test_schedule_filters_text_number_and_or(house):
    level = {"source": "info", "name": "level"}
    length = {"source": "quantity", "name": "length"}
    d = _wall_filter([{"field": level, "op": "eq", "value": "Level 1"}])
    assert d["count"] == 4 and len(d["rows"]) == 4
    d = _wall_filter([{"field": length, "op": "gt", "value": 9}])
    assert d["count"] == 4 and all(r["values"][2] == 10.0 for r in d["rows"])
    d = _wall_filter([{"field": level, "op": "eq", "value": "Level 1"},
                      {"field": length, "op": "gt", "value": 9}], op="and")
    assert d["count"] == 2
    d = _wall_filter([{"field": level, "op": "eq", "value": "Level 1"},
                      {"field": level, "op": "eq", "value": "Level 2"}], op="or")
    assert d["count"] == 8


def test_a_filter_may_use_a_field_that_is_not_a_column(house):
    d = _wall_filter([{"field": {"source": "info", "name": "level"}, "op": "eq", "value": "Level 1"}],
                     fields=[{"source": "attribute", "name": "Name"}])
    assert d["count"] == 4 and all(len(r["values"]) == 1 for r in d["rows"])
    d = _wall_filter([{"field": {"source": "quantity", "name": "volume"}, "op": "gt", "value": 8}],
                     fields=[{"source": "attribute", "name": "Name"}])
    assert d["count"] == 6  # three Level 1 walls and three Level 2 walls have more than 8 m³


def test_a_filter_can_use_a_formula_and_its_dependencies(house):
    scheme = {"name": "Formula filter", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "volume"}],
              "filters": {"op": "and", "rules": [
                  {"field": {"source": "formula", "name": "{quantity:volume} * 2"}, "op": "gt", "value": 15}]}}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["ok"], d
    assert d["count"] == 6 and all(r["values"][0] > 7.5 for r in d["rows"])


def test_filters_use_the_schedule_unit(house):
    # Four walls are 10 m (1000 cm) and four are 8 m (800 cm); a 900 threshold passes only the 10 m ones.
    d = _wall_filter([{"field": {"source": "quantity", "name": "length"}, "op": "gt", "value": 900}],
                     unit="cm")
    assert d["unit"] == "cm" and d["count"] == 4
    assert all(r["values"][2] == 1000.0 for r in d["rows"])


def test_a_filter_with_no_matches_returns_empty_rows(house):
    d = _wall_filter([{"field": {"source": "attribute", "name": "Name"}, "op": "eq", "value": "nothing"}])
    assert d["count"] == 0 and d["rows"] == [] and all(v is None for v in d["totals"])


def test_a_property_filter_reads_the_element_and_type(house):
    import ifcopenshell.api.pset

    walls = b._model.by_type("IfcWall")[:2]
    pset = ifcopenshell.api.pset.add_pset(b._model, product=walls[0], name="Pset_WallCommon")
    ifcopenshell.api.pset.edit_pset(b._model, pset=pset, properties={"IsExternal": True})
    d = _wall_filter([{"field": {"source": "property", "pset": "Pset_WallCommon", "name": "IsExternal"},
                       "op": "is_true"}])
    assert d["count"] == 1
    d = _wall_filter([{"field": {"source": "property", "pset": "Pset_WallCommon", "name": "IsExternal"},
                       "op": "is_empty"}])
    assert d["count"] == 7


def test_changing_only_the_filter_reuses_the_cached_records(house):
    before = len([1 for v in S._records_cache.values() if v[0] is b._model])
    _wall_filter([{"field": {"source": "info", "name": "level"}, "op": "eq", "value": "Level 1"}])
    _wall_filter([{"field": {"source": "info", "name": "level"}, "op": "eq", "value": "Level 2"}])
    after = len([1 for v in S._records_cache.values() if v[0] is b._model])
    assert after == before + 1  # one field set, two filters


def test_schedule_sort_keys(house):
    scheme = {"name": "Sorted walls", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}, {"source": "info", "name": "level"}],
              "sort": [{"field": {"source": "quantity", "name": "length"}, "descending": True}]}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["ok"] and [r["values"][0] for r in d["rows"]] == [10.0] * 4 + [8.0] * 4
    scheme["sort"][0]["descending"] = False
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert [r["values"][0] for r in d["rows"]] == [8.0] * 4 + [10.0] * 4


def test_schedule_group_headers_footers_and_subtotals(house):
    scheme = {"name": "Doors by level", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"],
              "grouping": {"headers": True, "footers": True, "totals": True}}
    d = json.loads(b.schedule(json.dumps(scheme), "true"))
    assert d["ok"], d
    assert [r.get("kind", "data") for r in d["rows"]] == \
        ["group_header", "data", "group_footer", "group_header", "data", "group_footer"]
    assert [r["values"][0] for r in d["rows"] if r.get("kind") == "group_header"] == ["Level 1", "Level 2"]
    footers = [r for r in d["rows"] if r.get("kind") == "group_footer"]
    assert [r["values"][1] for r in footers] == pytest.approx([1.89, 1.89])
    assert [r["count"] for r in footers] == [1, 1]
    assert d["totals"][1] == pytest.approx(3.78)


def test_group_footers_without_totals_keep_the_count(house):
    scheme = {"name": "Doors by level", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"],
              "grouping": {"headers": False, "footers": True, "totals": False}}
    d = json.loads(b.schedule(json.dumps(scheme), "true"))
    assert [r.get("kind", "data") for r in d["rows"]] == ["data", "group_footer", "data", "group_footer"]
    footers = [r for r in d["rows"] if r.get("kind") == "group_footer"]
    assert [r["values"][1] for r in footers] == [None, None] and [r["count"] for r in footers] == [1, 1]


def test_an_old_scheme_keeps_its_row_shape(house):
    d = json.loads(b.schedule("doors"))
    assert d["rows"] and all(set(row) == {"guids", "values", "count", "varies"} for row in d["rows"])


def test_conditional_formatting_styles_rows(house):
    scheme = {"name": "Styled walls", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}, {"source": "info", "name": "level"}],
              "formatting": [{"field": {"source": "quantity", "name": "length"}, "rules": [
                  {"op": "gte", "value": 10, "style": {"fill": "#ffe5e5", "text": "#990000", "bold": True}},
                  {"op": "gt", "value": 8, "style": {"fill": "#fff5cc", "text": "", "bold": False}}]}]}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["ok"], d
    for row in d["rows"]:
        style = row["styles"][0]
        if row["values"][0] >= 10:
            assert style == {"fill": "#ffe5e5", "text": "#990000", "bold": True}
        else:  # 8 m walls: the second rule needs > 8
            assert style is None
        assert row["styles"][1] is None


def test_formatting_applies_to_merged_rows(house):
    scheme = {"name": "Merged doors", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"],
              "formatting": [{"field": {"source": "quantity", "name": "area"}, "rules": [
                  {"op": "gt", "value": 1.5, "style": {"fill": "#e5ffe5"}}]}]}
    d = json.loads(b.schedule(json.dumps(scheme), "true"))
    assert d["ok"] and len(d["rows"]) == 2
    assert all(row["styles"][1] == {"fill": "#e5ffe5", "text": "", "bold": False} for row in d["rows"])


def test_group_rows_are_bold_when_grouped(house):
    scheme = {"name": "Doors by level", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"], "grouping": {"headers": True, "footers": True, "totals": True}}
    d = json.loads(b.schedule(json.dumps(scheme), "true"))
    for row in d["rows"]:
        if row.get("kind") in ("group_header", "group_footer"):
            assert row["styles"] == [{"bold": True}, {"bold": True}]
        else:
            assert "styles" not in row


def test_export_xlsx_carries_formatting(house, tmp_path):
    scheme = {"name": "Styled walls", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}],
              "formatting": [{"field": {"source": "quantity", "name": "length"}, "rules": [
                  {"op": "gte", "value": 10, "style": {"fill": "#ffe5e5", "text": "#990000", "bold": True}}]}]}
    out = tmp_path / "styled.xlsx"
    r = call("export_schedule", json.dumps(scheme), "false", str(out))
    assert r["ok"] and r["rows"] == 8
    import openpyxl

    ws = openpyxl.load_workbook(out).active
    styled = next(ws.cell(r, 1) for r in range(2, ws.max_row + 1) if ws.cell(r, 1).value == 10.0)
    assert styled.fill.fill_type == "solid" and styled.fill.start_color.rgb.lower().endswith("ffe5e5")
    assert styled.font.bold is True and styled.font.color.rgb.lower().endswith("990000")
    plain = ws.cell(2, 1)
    assert plain.value == 8.0 and plain.fill.fill_type is None and not plain.font.bold


def test_export_rows_count_only_data_rows(house, tmp_path):
    scheme = {"name": "Grouped doors", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"], "grouping": {"headers": True, "footers": True, "totals": True}}
    out = tmp_path / "grouped.csv"
    r = call("export_schedule", json.dumps(scheme), "true", str(out))
    assert r["ok"] and r["rows"] == 2  # two groups, not the header and footer rows
    lines = out.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 8  # header + 2 headers + 2 data + 2 footers + total


def test_export_xlsx_sanitizes_the_sheet_title(house, tmp_path):
    scheme = {"name": "Walls: face areas", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}]}
    out = tmp_path / "title.xlsx"
    assert call("export_schedule", json.dumps(scheme), "false", str(out))["ok"]
    import openpyxl

    assert openpyxl.load_workbook(out).active.title == "Walls  face areas"


def test_schedule_v2_keys_are_validated_and_saved(house):
    base = {"name": "V2 keys", "classes": ["IfcWall"],
            "fields": [{"source": "quantity", "name": "length"}]}
    good = {
        **base,
        "filters": {"op": "and", "rules": [
            {"field": {"source": "info", "name": "level"}, "op": "eq", "value": "Level 1"}]},
        "sort": [{"field": {"source": "quantity", "name": "length"}, "descending": True}],
        "grouping": {"headers": True, "footers": True, "totals": True},
        "formatting": [{"field": {"source": "quantity", "name": "length"}, "rules": [
            {"op": "gt", "value": 9, "style": {"fill": "#ffe5e5", "text": "#990000", "bold": True}}]}],
    }
    r = call("save_schedule_scheme", json.dumps(good))
    assert r["ok"], r
    saved = next(s for s in call("schedule_schemes")["schemes"] if s["id"] == r["id"])
    for key in ("filters", "sort", "grouping", "formatting"):
        assert saved[key] == good[key]
    length = {"source": "quantity", "name": "length"}
    bad = [
        {**base, "filters": {"op": "xor", "rules": []}},
        {**base, "filters": {"op": "and", "rules": [{"field": length, "op": "gt", "value": "long"}]}},
        {**base, "filters": {"op": "and", "rules": [{"field": length, "op": "is_true", "value": True}]}},
        {**base, "sort": [{"field": length}, {"field": length}]},
        {**base, "sort": [{"field": length, "descending": "yes"}]},
        {**base, "grouping": {"headers": "yes"}},
        {**base, "formatting": [{"field": {"source": "info", "name": "level"},
                                 "rules": [{"op": "eq", "value": "Level 1", "style": {}}]}]},
        {**base, "formatting": [{"field": length, "rules": [
            {"op": "gt", "value": 1, "style": {"fill": "red"}}]}]},
        {**base, "formatting": [{"field": length, "rules": []}]},
    ]
    for scheme in bad:
        assert not call("save_schedule_scheme", json.dumps(scheme))["ok"], scheme
    assert call("delete_schedule_scheme", r["id"])["ok"]


def test_schedule_units(house, tmp_path):
    # D92: a schedule can show its quantities in its own unit (metres by default).
    scheme = {"name": "Walls in cm", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}], "unit": "cm"}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["unit"] == "cm" and max(r["values"][0] for r in d["rows"]) == pytest.approx(1000.0)
    out = tmp_path / "walls.csv"
    assert S.export(scheme, False, str(out))["ok"]
    assert out.read_text(encoding="utf-8").splitlines()[0].startswith("Length (cm)")


def test_door_and_window_sizes(house):
    _, doors, totals = table("doors")
    assert len(doors) == 2 and [d["info:level"] for d in doors] == ["Level 1", "Level 2"]  # sorted by level
    assert all((d["quantity:width"], d["quantity:height"]) == (0.9, 2.1) for d in doors)
    assert totals["quantity:area"] == pytest.approx(2 * 0.9 * 2.1)
    _, windows, totals = table("windows")
    assert len(windows) == 8 and totals["quantity:area"] == pytest.approx(8 * 1.44)


def test_wall_quantities_on_level_1(house):
    _, walls, _ = table("walls")
    l1 = [w for w in walls if w["info:level"] == "Level 1"]
    # A 10 x 8 m loop (axes) of 300 mm walls, 3 m high; the front wall has the door and a window.
    assert sorted(w["quantity:length"] for w in l1) == pytest.approx([8, 8, 10, 10])
    assert all(w["quantity:height"] == pytest.approx(3.0) and w["quantity:thickness"] == pytest.approx(0.3) for w in l1)
    assert sum(w["quantity:gross_side_area"] for w in l1) == pytest.approx(36 * 3)
    openings = 0.9 * 2.1 + 4 * 1.44
    assert sum(w["quantity:opening_area"] for w in l1) == pytest.approx(openings)
    assert sum(w["quantity:net_side_area"] for w in l1) == pytest.approx(108 - openings)
    assert sum(w["quantity:volume"] for w in l1) == pytest.approx((108 - openings) * 0.3)


def test_walls_cut_by_the_roof_are_measured_from_their_shape(house):
    _, walls, _ = table("walls")
    l2 = [w for w in walls if w["info:level"] == "Level 2"]
    assert len(l2) == 4
    for w in l2:  # attached to the gable roof: taller than 3 m on average, consistent areas
        assert w["quantity:height"] > 3.0
        assert w["quantity:net_side_area"] == pytest.approx(w["quantity:gross_side_area"] - w["quantity:opening_area"])
        assert w["quantity:volume"] == pytest.approx(w["quantity:net_side_area"] * 0.3)


def test_slab_column_beam_and_room_quantities(house):
    _, slabs, totals = table("slabs")
    assert len(slabs) == 3 and all(s["quantity:thickness"] == pytest.approx(0.2) for s in slabs)
    assert all(s["quantity:gross_area"] == pytest.approx(10.3 * 8.3) for s in slabs)  # to the outer faces
    l2 = next(s for s in slabs if s["info:level"] == "Level 2")
    hole = (8 * 0.28 + 1.0) * (2 * 1.0 + 0.1)  # the U stair's automatic hole (D88)
    assert l2["quantity:opening_area"] == pytest.approx(hole, abs=1e-3)
    assert l2["quantity:area"] == pytest.approx(10.3 * 8.3 - hole, abs=1e-3)
    assert totals["quantity:volume"] == pytest.approx((3 * 10.3 * 8.3 - hole) * 0.2, abs=1e-3)
    _, (column,), _ = table("columns")
    assert (column["quantity:height"], column["quantity:area"], column["quantity:volume"]) == pytest.approx((3.0, 0.09, 0.27))
    _, (beam,), _ = table("beams")
    assert (beam["quantity:length"], beam["quantity:area"], beam["quantity:volume"]) == pytest.approx((9.7, 0.08, 0.776))
    _, rooms, _ = table("rooms")
    assert [r["attribute:Name"] for r in rooms] == ["101", "201"]
    living = rooms[0]  # inside the wall faces: 9.7 x 7.7 m, 3 m high
    assert living["attribute:LongName"] == "Living room"
    assert living["quantity:area"] == pytest.approx(9.7 * 7.7) and living["quantity:perimeter"] == pytest.approx(34.8)
    assert living["quantity:height"] == pytest.approx(3.0) and living["quantity:volume"] == pytest.approx(9.7 * 7.7 * 3)


def test_merge_identical_items(house):
    d, rows, totals = table("windows", merge=True)
    assert len(rows) == 1 and rows[0]["_count"] == 8 and len(rows[0]["_guids"]) == 8
    assert rows[0]["quantity:area"] == pytest.approx(8 * 1.44) and rows[0]["quantity:width"] == 1.2
    assert rows[0]["info:level"] is None and rows[0]["_varies"]["info:level"]  # two levels merged
    assert d["count"] == 8
    _, walls, totals = table("walls", merge=True)
    assert len(walls) == 1 and walls[0]["quantity:length"] == pytest.approx(72)  # 2 x (10 + 8 + 10 + 8)


def test_quantity_sets_win_over_computed_values(house):
    wall = b._model.by_type("IfcWall")[0]

    def action():
        qto = ifcopenshell.api.pset.add_qto(b._model, product=wall, name="Qto_WallBaseQuantities")
        ifcopenshell.api.pset.edit_qto(b._model, qto=qto, properties={"NetSideArea": 12.5, "Length": 4000.0})  # m², mm
        return 1

    b._run(action)
    _, walls, _ = table("walls")
    row = next(w for w in walls if w["_guids"] == [wall.GlobalId])
    assert row["quantity:net_side_area"] == 12.5 and row["quantity:length"] == pytest.approx(4.0)


def test_calculated_fields_in_a_schedule(house):
    """D181: a formula field computes from the fields before it, in a sandbox."""
    scheme = {"name": "Volumes doubled", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "volume"},
                         {"source": "formula", "name": "{quantity:volume} * 2", "label": "Double volume"}]}
    d = json.loads(b.schedule(json.dumps(scheme)))
    assert d["ok"], d
    keys = [c["key"] for c in d["columns"]]
    volume, doubled = keys.index("quantity:volume"), keys.index("formula:{quantity:volume} * 2")
    assert d["rows"] and all(row["values"][doubled] == pytest.approx(row["values"][volume] * 2) for row in d["rows"])
    # A missing field leaves the cell empty; an unsafe expression is refused.
    missing = {**scheme, "fields": [{"source": "formula", "name": "{quantity:mass} * 2"}]}
    empty = json.loads(b.schedule(json.dumps(missing)))
    assert empty["ok"] and empty["rows"][0]["values"][0] is None
    for bad in ("__import__('os')", "open('x')", "x + 1"):
        assert not json.loads(b.schedule(json.dumps({**scheme, "fields": [{"source": "formula", "name": bad}]})))["ok"]


def test_custom_scheme_in_the_project_settings(house):
    scheme = {"name": "Openings by type", "classes": ["IfcDoor", "IfcWindow"],
              "fields": [{"source": "info", "name": "class"}, {"source": "info", "name": "type"},
                         {"source": "quantity", "name": "area"}, {"source": "quantity", "name": "count"}],
              "group_by": ["info:class", "info:type"]}
    r = call("save_schedule_scheme", json.dumps(scheme))
    assert r["ok"] and r["id"] == "openings-by-type" and r["dirty"]
    assert settings.current()["schedules"]["openings-by-type"]["classes"] == ["IfcDoor", "IfcWindow"]
    listed = next(s for s in call("schedule_schemes")["schemes"] if s["id"] == "openings-by-type")
    assert not listed["builtin"]
    _, rows, totals = table("openings-by-type", merge=True)
    assert [(r["info:class"], r["quantity:count"]) for r in rows] == [("IfcDoor", 2), ("IfcWindow", 8)]
    assert totals["quantity:count"] == 10
    assert not call("save_schedule_scheme", json.dumps({**scheme, "classes": []}))["ok"]
    assert not call("save_schedule_scheme", json.dumps({**scheme, "fields": [{"source": "quantity", "name": "mass"}]}))["ok"]
    # Editing a built-in stores a copy; deleting it brings the default back.
    walls = next(s for s in call("schedule_schemes")["schemes"] if s["id"] == "walls")
    assert call("save_schedule_scheme", json.dumps({**walls, "fields": walls["fields"][:3]}))["ok"]
    assert next(s for s in call("schedule_schemes")["schemes"] if s["id"] == "walls")["modified"]
    assert call("delete_schedule_scheme", "walls")["ok"] and call("delete_schedule_scheme", "openings-by-type")["ok"]
    assert len(next(s for s in call("schedule_schemes")["schemes"] if s["id"] == "walls")["fields"]) == 15
    assert "openings-by-type" not in settings.current()["schedules"]


def test_schedules_merge_as_a_settings_table():
    base = {"plan_cut_height": 1.2, "schedules": {}}
    ours = {**base, "schedules": {"a": {"name": "A"}}}  # this option added a schedule
    theirs = {**base, "plan_cut_height": 1.5}            # the other changed the cut height
    merged, conflicts = settings.merge(base, ours, theirs)
    assert merged == {"plan_cut_height": 1.5, "schedules": {"a": {"name": "A"}}} and conflicts == []


def test_editing_cells_is_one_undo_step(house):
    _, doors, _ = table("doors")
    guids = [g for d in doors for g in d["_guids"]]
    field = {"source": "attribute", "name": "Tag"}
    r = call("set_schedule_value", json.dumps(guids), json.dumps(field), json.dumps("D1"))
    assert r["ok"] and r["changed"] == 2
    assert [d["attribute:Tag"] for d in table("doors")[1]] == ["D1", "D1"]
    r = call("set_schedule_value", json.dumps(guids[:1]), json.dumps({"source": "property", "pset": "Pset_DoorCommon",
                                                                        "name": "FireRating"}), json.dumps("EI30"))
    assert r["ok"]
    assert table("doors")[1][0]["property:Pset_DoorCommon:FireRating"] == "EI30"
    assert call("undo")["ok"]
    assert table("doors")[1][0]["property:Pset_DoorCommon:FireRating"] is None
    assert call("undo")["ok"]
    assert [d["attribute:Tag"] for d in table("doors")[1]] == [None, None]
    assert not call("set_schedule_value", json.dumps(guids), json.dumps({"source": "quantity", "name": "area"}), "1")["ok"]


def test_export_csv_and_xlsx(house, tmp_path):
    out = tmp_path / "walls.csv"
    r = call("export_schedule", "walls", "true", str(out))
    assert r["ok"] and r["rows"] == 1
    with open(out, newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0][:5] == ["Mark", "Name", "Type", "Level", "Length (m)"] and rows[0][-1] == "Count"
    assert rows[1][4] == "72.00" and rows[1][-1] == "8" and rows[-1][0] == "Total"
    import openpyxl

    out = tmp_path / "doors.xlsx"
    assert call("export_schedule", "doors", "false", str(out))["ok"]
    ws = openpyxl.load_workbook(out).active
    assert ws.title == "Doors" and ws.cell(1, 5).value == "Width (m)"
    assert ws.cell(2, 5).value == pytest.approx(0.9) and ws.cell(4, 1).value == "Total"
    assert ws.cell(4, 7).value == pytest.approx(3.78)


def test_fields_and_classes(house):
    fields = {f["key"] for f in call("schedule_fields", json.dumps(["IfcWall"]))["fields"]}
    assert {"attribute:Name", "info:type", "quantity:net_side_area"} <= fields
    assert any(k.startswith("property:") for k in fields)
    classes = {c["name"]: c["count"] for c in call("schedule_classes")["classes"]}
    assert classes["IfcWall"] == 8 and classes["IfcDoor"] == 2 and "IfcOpeningElement" not in classes


def test_no_model():
    b._model = None
    d = call("schedule", "doors", "false")
    assert d["ok"] and d["rows"] == [] and S.compute("nope")["ok"] is False


def test_schedule_preview_returns_columns_and_rows(house):
    scheme = {"name": "Preview", "classes": ["IfcWall"],
              "fields": [{"source": "attribute", "name": "Name"},
                         {"source": "quantity", "name": "length"}]}
    r = call("preview_schedule", json.dumps(scheme))
    assert r["ok"], r
    assert [c["label"] for c in r["columns"]] == ["Name", "Length"]
    assert r["count"] == len(r["rows"]) > 0
    assert not call("preview_schedule", "{bad")["ok"]
