# SPDX-License-Identifier: GPL-3.0-or-later
"""The protected areas' comparison (D399, docs/33 section 3): daily work is not reported, real changes are."""
import json

import ifcopenshell.api.geometry
import ifcopenshell.api.pset
import ifcopenshell.util.placement
import numpy as np
import pytest

from kimbim import app_bridge as b
from kimbim import policyareas as P
from kimbim import records
from kimbim import settings as S
from kimbim import versioning as V


def call(fn, *args):
    r = json.loads(getattr(b, fn)(*args))
    assert r.get("ok", True), r
    return r


def snap():
    out = records.decompose(b._model)
    return (out[0] if isinstance(out, tuple) else out), S.to_bytes()


def found(before):
    """{area: {(kind, name, field or setting)}} between `before` and the open model."""
    now = snap()
    r = P.compare(*before, *now)
    json.dumps(r)
    # The quick read of the open model gives the same answer for the areas it holds.
    for old in (before[0],):
        a, b_ = P._plain(old, now[0])
        full, quick = P.model_data(b_, P.LIVE), P.model_data(P.open_records(b._model), P.LIVE)
        base = P.model_data(a, P.LIVE)
        assert [P._model_items(base[k], full[k]) for k in P.LIVE] == [P._model_items(base[k], quick[k]) for k in P.LIVE]
    for area in r["areas"]:
        assert area["added"] + area["modified"] + area["removed"] == len(area["items"])
    return {a["id"]: {(i["kind"], i["name"], i.get("field") or i.get("setting") or "") for i in a["items"]}
            for a in r["areas"]}


@pytest.fixture(params=["IFC4", "IFC4X3"])
def house(request):
    """Two levels, a grid, a wall, a slab and a named layer."""
    S.load(None)
    call("new_project", "Casa", request.param)
    l1 = call("storeys")["storeys"][0]["guid"]
    l2 = call("add_storey", "Level 2", 3.0)["guid"]
    wt = call("wall_types")["types"][0]["guid"]
    w1 = call("create_wall", l1, wt, 0, 0, 5, 0, 3.0)["guid"]
    call("add_grid_axis", l1, -1, 0, 9, 0, "A")
    call("add_grid_axis", l1, 0, -1, 0, 9, "1")
    call("create_layer", "Structure")
    yield {"l1": l1, "l2": l2, "wt": wt, "w1": w1}
    b._model = None
    S.load(None)
    V.forget()


def move_building(dx, dz=0.0):
    building = b._model.by_type("IfcBuilding")[0]
    m = ifcopenshell.util.placement.get_local_placement(building.ObjectPlacement).copy()
    m[0, 3], m[2, 3] = dx, dz
    ifcopenshell.api.geometry.edit_object_placement(b._model, product=building, matrix=m, is_si=False,
                                                    should_transform_children=True)


# ---- daily work: nothing in the areas that need approval ----

def daily(name, h):
    if name == "walls":
        for i in range(5):
            call("create_wall", h["l1"], h["wt"], 0, i + 1, 5, i + 1, 3.0)
        call("create_wall", h["l2"], h["wt"], 0, 0, 5, 0, 3.0)
    elif name == "door and slab":
        door = call("opening_types", "door")["types"][0]["guid"]
        call("insert_opening", "door", h["w1"], door, 2.0, 0.9, 2.1, 0.0)
        call("create_slab", h["l1"], call("slab_types")["types"][0]["guid"], json.dumps([[0, 0], [5, 0], [5, 4], [0, 4]]), 0.0)
    elif name == "layer":
        call("assign_layer", json.dumps([h["w1"]]), "Structure")
    elif name == "move and delete":
        call("move_elements", json.dumps([h["w1"]]), 1.0, 0.0)
        call("delete_elements", json.dumps([h["w1"]]))
    elif name == "hide a level":
        call("set_storey_shown", h["l2"], False)
    elif name == "view state":
        S.set_project_settings(json.dumps({"hidden_layers": ["Structure"], "drawing_scale": 50}))
    elif name == "room":
        call("create_wall", h["l1"], h["wt"], 5, 0, 5, 4, 3.0)
        call("create_wall", h["l1"], h["wt"], 5, 4, 0, 4, 3.0)
        call("create_wall", h["l1"], h["wt"], 0, 4, 0, 0, 3.0)
        call("auto_rooms", h["l1"]) if hasattr(b, "auto_rooms") else None


@pytest.mark.parametrize("name", ["walls", "door and slab", "layer", "move and delete", "hide a level", "view state", "room"])
def test_daily_work_is_not_reported(house, name):
    before = snap()
    daily(name, house)
    assert P.needs_approval(P.compare(*before, *snap()), P.DEFAULT_MODES) == []


# ---- real changes ----

def test_levels(house):
    before = snap()
    call("rename_storey", house["l2"], "First floor")
    assert found(before) == {"levels": {("modified", "First floor", "name")}}
    before = snap()
    call("set_storey_elevation", house["l2"], 3.2)
    assert found(before) == {"levels": {("modified", "First floor", "elevation")}}
    item, = P.compare(*before, *snap())["areas"][0]["items"]
    assert (item["old"], item["new"], item["guid"]) == ("3.00", "3.20", house["l2"])
    before = snap()
    l3 = call("add_storey", "Level 3", 6.0)["guid"]
    assert found(before) == {"levels": {("added", "Level 3", "")}}
    before = snap()
    call("delete_storey", l3)
    assert found(before) == {"levels": {("removed", "Level 3", "")}}


def test_a_level_without_elevation(house):
    """Its placement is all there is to compare."""
    level = b._model.by_guid(house["l2"])
    level.Elevation = None
    before = snap()
    m = ifcopenshell.util.placement.get_local_placement(level.ObjectPlacement).copy()
    m[2, 3] += 200
    ifcopenshell.api.geometry.edit_object_placement(b._model, product=level, matrix=m, is_si=False)
    assert set(found(before)) == {"levels"}


def test_grid_axes(house):
    before = snap()
    call("add_grid_axis", house["l1"], 5, -1, 5, 9, "2")
    r = found(before)
    assert set(r) == {"levels"} and {k for k, _, _ in r["levels"]} == {"added"}, r
    before = snap()
    axis = next(a for a in b._model.by_type("IfcGridAxis") if a.AxisTag == "2")
    points = axis.AxisCurve.Points
    for p in points:
        p.Coordinates = (p.Coordinates[0] + 100.0, *p.Coordinates[1:])
    r = found(before)
    assert set(r) == {"levels"} and {(k, f) for k, _, f in r["levels"]} == {("modified", "line")}, r


def test_the_building_moves_and_its_levels_do_not(house):
    before = snap()
    move_building(12000.0, 500.0)
    r = found(before)
    assert r == {"project": {("modified", "Building", "position")}}, r


def test_a_calculated_placement_is_not_a_change(house):
    call("set_storey_elevation", house["l2"], 3.0005)  # on the limit of a rounded millimetre
    before = snap()
    move_building(6100000123.4, 0.1)
    b._model.by_guid(house["l2"]).Elevation += 1e-9
    assert set(found(before)) == {"project"}


def test_project_info_and_location(house):
    before = snap()
    call("set_project_info", json.dumps({"name": "Casa Lagos", "client": "Ana"}))
    r = found(before)
    assert set(r) == {"project"}, r
    before = snap()
    call("set_georeferencing", json.dumps({"eastings": 500000.0, "northings": 6100000.0, "height": 35.0,
                                           "crs_name": "EPSG:32721", "true_north": 15.0}))
    assert set(found(before)) == {"project"}
    before = snap()
    call("set_georeferencing", json.dumps({"height": 40.0}))
    r = found(before)
    assert r == {"project": {("modified", "Georeference", "OrthogonalHeight")}}, r
    before = snap()
    call("set_true_north", 30.0)
    r = found(before)
    assert r == {"project": {("modified", "Casa", "true north")}}, r  # and no type, though every shape has it


def test_types_and_materials(house):
    before = snap()
    call("set_type_property", json.dumps([house["w1"]]), "Pset_WallCommon", "FireRating", json.dumps("REI 120"))
    r = found(before)
    assert set(r) == {"types"} and {k for k, _, _ in r["types"]} == {"modified"}, r

    state = call("materials_state")
    brick = next(m for m in state["materials"] if m["name"] == "Brick")
    before = snap()
    call("apply_materials", json.dumps({"materials": [{**brick, "name": "Clay brick"}]}))
    r = found(before)
    assert set(r) == {"types"} and {"added", "removed"} <= {k for k, _, _ in r["types"]}, r

    comp = next((c for c in call("materials_state")["composites"] if c.get("layers")), None)
    assert comp, "the template has a composite"
    layers = [dict(l) for l in comp["layers"]]
    layers[0]["thickness"] = float(layers[0]["thickness"]) + 0.01
    before = snap()
    call("apply_materials", json.dumps({"composites": [{**comp, "layers": layers}]}))
    r = found(before)
    assert set(r) == {"types"} and P.needs_approval(P.compare(*before, *snap()), P.DEFAULT_MODES), r

    before = snap()
    call("rename_layer", "Structure", "S-Structure")
    assert found(before) == {"types": {("added", "S-Structure", ""), ("removed", "Structure", "")}}


def test_an_added_type_needs_no_approval_by_default(house):
    before = snap()
    f = b._model
    ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcFurnitureType", name="Chair")
    r = P.compare(*before, *snap())
    assert [(a["id"], a["added"]) for a in r["areas"]] == [("types", 1)]
    assert P.needs_approval(r, P.DEFAULT_MODES) == []
    area, = P.needs_approval(r, {"types": "all"})
    assert area["label"] == "Types and materials" and area["items"][0]["name"] == "Chair"


# ---- a version that another program wrote ----

def test_an_odd_encoding_hides_nothing(house):
    (old, settings), key = snap(), "o/" + house["l2"]
    rec = json.loads(old[key])
    rec["a"].update(GlobalId="0" * 22, Name="Hidden")
    spaced = json.dumps(rec, indent=1).encode()
    escaped = json.dumps(rec, separators=(",", ":")).replace("IfcBuildingStorey", "\\u0049fcBuildingStorey").encode()
    for data in (spaced, escaped):
        assert json.loads(data)["t"] == "IfcBuildingStorey"
        area, = P.compare(old, settings, {**old, "o/" + "0" * 22: data}, settings)["areas"]
        assert (area["id"], area["added"]) == ("levels", 1)
    for name in ("IFCBUILDINGSTOREY", "ifcbuildingstorey", "IfcNothing"):
        with pytest.raises(ValueError, match="unknown class"):
            P.compare(old, settings, {**old, "o/" + "0" * 22: json.dumps({**rec, "t": name}).encode()}, settings)


def test_a_reference_cycle_ends(house):
    old, settings = snap()
    rec = json.loads(old["o/" + house["l2"]])
    rec["a"]["ObjectPlacement"] = {"@n": "f" * 32}
    new = {**old, "o/" + house["l2"]: json.dumps(rec).encode(), "n/" + "f" * 32: b'{"@n":"' + b"f" * 32 + b'"}'}
    with pytest.raises(ValueError, match="points to itself"):
        P.compare(old, settings, new, settings)


# ---- settings ----

def test_settings_by_entry():
    S.load(None)
    base = S.from_bytes(None)

    def items(area, **now):
        return [(i["kind"], i["name"], i["setting"]) for i in P.settings_items(area, base, {**base, **now})]

    from kimbim import graphics

    pens = graphics.effective("pen_sets", base)
    name = next(iter(pens))
    edited = {**pens[name], "pens": {**(pens[name].get("pens") or {}), "1": {"width": 0.99, "colour": "#ff0000"}}}
    assert items("graphics", pen_sets={**pens, name: edited}) == [("modified", name, "pen_sets")]  # a built-in, made the project's own
    assert items("graphics", pen_sets={**pens, "Office": pens[name]}) == [("added", "Office", "pen_sets")]
    assert items("rules", precommit_checks=[{"check": "model", "mode": "warn"}]) == [("modified", "precommit_checks", "precommit_checks")]
    assert items("project", sea_level=12.5) == [("modified", "sea_level", "sea_level")]
    assert items("graphics", current_pen=5, hidden_layers=["x"]) == []


def test_every_setting_exists():
    assert [k for keys in P.SETTINGS.values() for k in keys if k not in S.DEFAULTS] == []
    assert set(P.LABELS) == set(P.DEFAULT_MODES) == set(P.SETTINGS) and P.TABLES <= {k for v in P.SETTINGS.values() for k in v}


def test_other_units_do_not_move_the_levels(house):
    from ifcopenshell.util.unit import convert_file_length_units

    before = snap()
    assert P.compare(*before, *before) == {"areas": []}
    b._model = convert_file_length_units(b._model, "METRE")
    r = found(before)
    assert "levels" not in r and ("modified", "Casa", "units") in r["project"], r


def test_long_lists_keep_complete_counts():
    r = P.summary({"types": [{"kind": "added", "name": str(i)} for i in range(300)] + [{"kind": "removed", "name": "x"}]})
    area, = r["areas"]
    assert (area["added"], area["removed"], len(area["items"])) == (300, 1, P.MAX_ITEMS)
    assert area["items"][0]["kind"] == "removed"  # what matters most is never cut
