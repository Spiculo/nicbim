# SPDX-License-Identifier: GPL-3.0-or-later
"""D213: cost estimating (5D) from rates by type and a bill of quantities."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_cost_estimate_from_rates():
    assert call("new_project", "Costs")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")
    wall = call("create_wall", level, wall_type["guid"], 0, 0, 10, 0, 3.0, "", "")["guid"]
    estimate = call("cost_estimate")
    row = next(r for r in estimate["rows"] if r["type"] == "Exterior 300")
    assert row["unit"] == "m3" and row["quantity"] == pytest.approx(9.0, rel=0.02)
    assert row["cost"] == 0 and estimate["total"] == 0

    assert call("set_cost_rates", json.dumps([{"type": "Exterior 300", "rate": 100, "unit": "m3"}]))["ok"]
    estimate = call("cost_estimate")
    row = next(r for r in estimate["rows"] if r["type"] == "Exterior 300")
    assert row["rate"] == 100 and row["cost"] == pytest.approx(900, rel=0.02)
    assert estimate["total"] == row["cost"]

    door = call("opening_types", "door")["types"][0]
    assert call("insert_opening", "door", wall, door["guid"], 2.0, door["width"], door["height"], door["sill"])["ok"]
    assert call("set_cost_rates", json.dumps([{"type": door["name"], "rate": 50, "unit": "pcs"}]))["ok"]
    estimate = call("cost_estimate")
    door_row = next(r for r in estimate["rows"] if r["type"] == door["name"])
    assert door_row["unit"] == "pcs" and door_row["quantity"] == 1 and door_row["cost"] == 50

    assert not call("set_cost_rates", json.dumps([{"type": "X", "rate": -1, "unit": "m3"}]))["ok"]
    assert not call("set_cost_rates", json.dumps([{"type": "X", "rate": 1, "unit": "kg"}]))["ok"]
    assert call("set_cost_rates", json.dumps([{"type": "Exterior 300", "rate": 0, "unit": "m3"}]))["ok"]
    assert all(r["cost"] == 0 for r in call("cost_estimate")["rows"] if r["type"] == "Exterior 300")


# ---------------------------------------------------------------- D412

def ok(fn, *args):
    r = call(fn, *args)
    assert r["ok"], r
    return r


def rates(*rows):
    return ok("set_cost_rates", json.dumps(list(rows)))


def row(name):
    return next(r for r in ok("cost_estimate")["rows"] if r["type"] == name)


@pytest.fixture
def walls():
    """Two walls of 10 m x 3 m x 0.3 m."""
    ok("new_project", "Costs")
    level = call("storeys")["storeys"][0]["guid"]
    kind = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    return [ok("create_wall", level, kind, 0, y, 10, y, 3.0, "", "")["guid"] for y in (0, 20)]


def test_a_price_has_parts(walls):
    rates({"type": "Exterior 300", "unit": "m2", "labour": 20, "material": 30.5, "equipment": 4})
    r = row("Exterior 300")
    assert (r["unit"], r["quantity"], r["rate"], r["cost"]) == ("m2", 60, 54.5, 3270)
    assert r["costs"] == {"labour": 1200, "material": 1830, "equipment": 240, "other": 0}
    rates({"type": "Exterior 300", "material": 10})  # the others stay
    assert (row("Exterior 300")["rate"], row("Exterior 300")["unit"]) == (34, "m2")
    rates({"type": "Exterior 300", "unit": "m3", "rate": 100})  # one price takes the place of the parts
    r = row("Exterior 300")
    assert (r["labour"], r["other"], r["cost"]) == (0, 100, 1800)
    e = ok("cost_estimate")
    assert e["totals"] == {"labour": 0, "material": 0, "equipment": 0, "other": 1800} and e["total"] == 1800


def test_bad_prices_change_nothing(walls):
    rates({"type": "Exterior 300", "unit": "m2", "labour": 5})
    for bad in ({"labour": -1}, {"material": "x"}, {"labour": float("nan")}, {"rate": 5, "labour": 6}, {"unit": "kg"}):
        assert not call("set_cost_rates", json.dumps([{"type": "Other", "rate": 1, "unit": "m"},
                                                      {"type": "Exterior 300", **bad}]))["ok"], bad
    assert row("Exterior 300")["cost"] == 300
    for bad in ("nine chars", 5):
        assert not call("set_project_settings", json.dumps({"currency": bad}))["ok"], bad
    ok("set_project_settings", json.dumps({"currency": "UYU"}))
    assert ok("cost_estimate")["currency"] == "UYU"


def test_undo_brings_the_old_price_back(walls):
    rates({"type": "Exterior 300", "unit": "m2", "labour": 5})
    rates({"type": "Exterior 300", "labour": 7})
    ok("set_cost_currency", "uyu")
    assert (row("Exterior 300")["labour"], ok("cost_estimate")["currency"]) == (7, "UYU")
    ok("undo")
    assert ok("cost_estimate")["currency"] == ""
    ok("undo")
    assert row("Exterior 300")["labour"] == 5
    ok("redo")
    assert row("Exterior 300")["labour"] == 7


def test_what_has_no_price_or_measure_is_reported(walls):
    door = call("opening_types", "door")["types"][0]
    ok("insert_opening", "door", walls[0], door["guid"], 2.0, door["width"], door["height"], door["sill"])
    rates({"type": "Exterior 300", "unit": "m2", "labour": 1}, {"type": door["name"], "unit": "m", "labour": 9})
    e = ok("cost_estimate")
    r = row(door["name"])
    assert (r["quantity"], r["cost"], len(r["unmeasured"]), e["unmeasured"]) == (0, 0, 1, 1)
    assert e["unpriced"] == []
    rates({"type": door["name"], "unit": "pcs", "labour": 0})
    assert ok("cost_estimate")["unpriced"] == [door["name"]] and row(door["name"])["quantity"] == 1


def test_the_area_of_a_column_is_its_faces(walls):
    """A schedule's area of a column is its cross-section: a price for m2 is for its surface (paint, formwork)."""
    level = call("storeys")["storeys"][0]["guid"]
    kind = call("column_types")["types"][0]
    ok("create_column", level, kind["guid"], 5, 5, 3.0)
    rates({"type": kind["name"], "unit": "m2", "labour": 1})
    r = row(kind["name"])
    assert r["unmeasured"] == [] and r["quantity"] > 3
    rates({"type": kind["name"], "unit": "m", "labour": 1})
    assert row(kind["name"])["quantity"] == pytest.approx(3)


def test_roofs_railings_and_curtain_walls_are_measured(walls):
    level = call("storeys")["storeys"][0]["guid"]
    roof = ok("create_roof", level, json.dumps([[0, 0], [10, 0], [10, 8], [0, 8]]), "gable", 45, 0.2, 0)["guid"]
    ok("create_railing", level, json.dumps([[0, 0], [3, 0], [3, 4]]))
    wall = ok("create_curtain_wall", level, 0, 30, 6, 36, 3.0)["guid"]
    rows = {r["elements"][0]: r["type"] for r in ok("cost_estimate")["rows"]}
    rates({"type": rows[roof], "unit": "m2"}, {"type": rows[wall], "unit": "m2"})
    assert row(rows[roof])["quantity"] == pytest.approx(80 * 2 ** 0.5, rel=0.02)  # the slopes, not the plan
    assert next(r for r in ok("cost_estimate")["rows"] if r["class"] == "IfcRailing")["quantity"] == pytest.approx(7)
    assert 0.8 * 6 * 2 ** 0.5 * 3 < row(rows[wall])["quantity"] <= 6 * 2 ** 0.5 * 3 + 0.001  # on a diagonal, less frames


def test_a_vertical_covering_has_the_area_of_its_face(walls):
    """Wall tiles of 4 x 2.5 m: their footprint is only 0.04 m2."""
    import ifcopenshell.api.geometry
    import ifcopenshell.api.root
    import ifcopenshell.api.spatial
    import numpy as np

    f = b._model
    body = next(c for c in f.by_type("IfcGeometricRepresentationSubContext") if c.ContextIdentifier == "Body")
    tiles = ifcopenshell.api.root.create_entity(f, ifc_class="IfcCovering", name="Tiles")
    tiles.ObjectType = "Tiles"
    shape = ifcopenshell.api.geometry.add_wall_representation(f, context=body, length=4, height=2.5, thickness=0.01)
    ifcopenshell.api.geometry.assign_representation(f, product=tiles, representation=shape)
    ifcopenshell.api.geometry.edit_object_placement(f, product=tiles, matrix=np.eye(4), is_si=True)
    ifcopenshell.api.spatial.assign_container(f, products=[tiles], relating_structure=f.by_type("IfcBuildingStorey")[0])
    assert row("Tiles")["unit"] == "m2"
    assert row("Tiles")["quantity"] == pytest.approx(10, rel=0.001)


def test_existing_and_demolished_elements_are_not_billed(walls):
    ok("set_status", json.dumps([walls[0]]), "existing")
    assert row("Exterior 300")["elements"] == [walls[1]]


def task(**fields):
    return ok("save_construction_task", json.dumps(fields))["id"]


def test_cost_over_time(walls):
    rates({"type": "Exterior 300", "unit": "m2", "labour": 10, "material": 20})  # 900 a wall
    e = ok("cost_over_time")
    assert (e["periods"], e["unscheduled"], e["total"]) == ([], 1800, 1800)
    first = task(name="A", start="2026-01-29", days=4)  # Thursday, Friday | Monday, Tuesday
    ok("assign_construction_task", json.dumps([walls[0]]), first)
    e = ok("cost_over_time", "month")
    assert [(p["start"], p["finish"], p["cost"], p["cumulative"]) for p in e["periods"]] == [
        ("2026-01-29", "2026-01-31", 450, 450), ("2026-02-01", "2026-02-03", 450, 900)]
    assert e["periods"][0]["costs"] == {"labour": 150, "material": 300, "equipment": 0, "other": 0}
    assert e["unscheduled"] == 900
    days = ok("cost_over_time", "day")["periods"]
    assert [p["cost"] for p in days] == [225, 225, 0, 0, 225, 225]  # nothing on a weekend
    second = task(name="B", days=0, predecessors="1")  # a milestone pays at once
    ok("assign_construction_task", json.dumps([walls[1]]), second)
    weeks = ok("cost_over_time", "week")
    assert weeks["unscheduled"] == 0 and weeks["periods"][-1]["cumulative"] == 1800
    assert not call("cost_over_time", "year")["ok"]


def test_the_ifc_copy_has_the_bill(walls, tmp_path):
    import ifcopenshell
    import ifcopenshell.util.cost
    import ifcopenshell.validate

    rates({"type": "Exterior 300", "unit": "m2", "labour": 10, "material": 20})
    ok("set_project_settings", json.dumps({"currency": "UYU"}))
    door = call("opening_types", "door")["types"][0]
    ok("insert_opening", "door", walls[0], door["guid"], 2.0, door["width"], door["height"], door["sill"])
    rates({"type": door["name"], "unit": "pcs", "rate": 50})
    before = b._model.to_string()
    path = tmp_path / "cost.ifc"
    r = ok("export_cost_ifc", str(path))
    assert b._model.to_string() == before
    f = ifcopenshell.open(str(path))
    schedule, = f.by_type("IfcCostSchedule")
    items = {i.Name: i for rel in schedule.Controls for i in rel.RelatedObjects}
    assert set(items) == {"Exterior 300", door["name"]}
    item = items["Exterior 300"]
    assert {e.GlobalId for rel in item.Controls for e in rel.RelatedObjects} == set(walls)
    value, = item.CostValues
    assert {v.Category: v.AppliedValue.wrappedValue for v in value.Components} == {"Labor": 10, "Material": 20}
    total = sum(ifcopenshell.util.cost.calculate_applied_value(i, i.CostValues[0]) * i.CostQuantities[0][3]
                for i in items.values())
    assert total == pytest.approx(r["total"]) == pytest.approx(ok("cost_estimate")["total"])
    assert [u.Currency for u in f.by_type("IfcMonetaryUnit")] == ["UYU"]
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, log)
    assert [x for x in log.statements if "Cost" in str(x) or "Monetary" in str(x)] == []


def test_the_export_refuses_ifc2x3(tmp_path):
    import ifcopenshell

    ok("new_project", "Costs")
    b._model = ifcopenshell.file(schema="IFC2X3")
    r = call("export_cost_ifc", str(tmp_path / "x.ifc"))
    assert not r["ok"] and "IFC4" in r["error"] and not (tmp_path / "x.ifc").exists()
    ok("new_project", "Costs")


def test_the_agent_tools(tmp_path):
    from kimbim.agent.catalogue import TOOLS
    from kimbim.agent import tools  # noqa: F401

    assert {n: TOOLS[n].writes for n in TOOLS if n.startswith("cost.")} == {
        "cost.estimate": False, "cost.set_prices": True, "cost.over_time": False, "cost.export": False}


def test_the_agent_tools_price_and_export(tmp_path, monkeypatch):
    from test_agent_snapshot import run
    from kimbim import documents
    from kimbim.agent.session import Session

    monkeypatch.setattr(documents, "_data_dir", tmp_path / "data")

    project = tmp_path / "p.nic"
    ok("new_project", "Costs")
    level = call("storeys")["storeys"][0]["guid"]
    kind = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    ok("create_wall", level, kind, 0, 0, 10, 0, 3.0, "", "")
    ok("save_as_nic", str(project))
    documents.close_document()
    s = Session.open(str(project))
    try:
        r = run(s, "cost.set_prices", prices=[{"type": "Exterior 300", "unit": "m2", "labour": 10}], currency="UYU")
        assert r["ok"] and (r["result"]["total"], r["result"]["currency"]) == (300, "UYU"), r
        assert not run(s, "cost.set_prices", prices=[{"type": "Exterior 300", "labour": -1}])["ok"]
        line, = run(s, "cost.estimate")["result"]["rows"]
        assert (line["quantity"], line["elements"], line["unmeasured"]) == (30, 1, 0)
        assert run(s, "cost.over_time")["result"]["unscheduled"] == 300
        out = tmp_path / "c.ifc"
        assert run(s, "cost.export", path=str(out))["result"]["items"] == 1 and out.exists()
    finally:
        s.close()


def test_the_cost_of_a_schedule_is_the_estimate(walls):
    """D400, D412: the price columns of a schedule and the bill are one calculation; what stays is not billed in either."""
    from kimbim import schedules as S

    rates({"type": "Exterior 300", "unit": "m2", "labour": 60, "material": 40})
    ok("set_status", json.dumps([walls[0]]), "existing")
    fields = [S._field("quantity", "price"), S._field("quantity", "cost"), S._field("info", "price_unit")]
    rows = {r["guid"] if "guid" in r else e.GlobalId: r["values"] for e in b._model.by_type("IfcWall")
            for r in S.collect_elements([e], fields)}
    assert rows[walls[0]]["quantity:cost"] is None
    assert rows[walls[1]]["quantity:price"] == 100 and rows[walls[1]]["info:price_unit"] == "m²"
    assert rows[walls[1]]["quantity:cost"] == pytest.approx(ok("cost_estimate")["total"])
