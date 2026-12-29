# SPDX-License-Identifier: GPL-3.0-or-later
"""D415: the building generator: plans from a room list, on a plot, checked, priced and built as one undo step."""
import collections
import json
import math

import ifcopenshell.util.element
import ifcopenshell.validate
import pytest
from kimbim import app_bridge as b
from kimbim import floorplans, generator
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

ROOMS = [{"name": "Living room", "area": 24}, {"name": "Kitchen", "area": 8}, {"name": "Main bedroom", "area": 12},
         {"name": "Bedroom", "area": 9, "count": 2}, {"name": "Bathroom", "area": 4.5}]
FLAT = [{"name": "Estar comedor", "area": 20}, {"name": "Cocina", "area": 7}, {"name": "Dormitorio", "area": 11},
        {"name": "Baño", "area": 4.5}]
PLOT = {"width": 16, "depth": 30}


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def ok(fn, *args):
    r = call(fn, *args)
    assert r["ok"], r
    return r


def options(**brief):
    return ok("generate_buildings", json.dumps({"rooms": ROOMS, "plot": PLOT, **brief}))["options"]


def create(option=0, **brief):
    return ok("create_building", json.dumps({"rooms": ROOMS, "plot": PLOT, **brief}), option)


def refused(**brief):
    r = call("generate_buildings", json.dumps({"rooms": ROOMS, "plot": PLOT, **brief}))
    assert not r["ok"]
    return r["error"]


def count(cls):
    return len(b._model.by_type(cls))


def lines():
    return {x for x in b._model.to_string().splitlines() if x.startswith("#")}


def rule(name, subject, field, op, value, when=()):
    ok("save_rule", name, json.dumps({"subject": subject, "field": field, "op": op, "value": value, "when": list(when)}), "")


def measure(name):
    return {"source": "measure", "name": name}


@pytest.fixture(autouse=True)
def project():
    ok("new_project", "Generator")
    ok("building_defaults")  # the types a new project gets when they are first listed


# ---------------------------------------------------------------- the plans

@pytest.mark.parametrize("name, kind", [("Estar comedor", "living"), ("Cocina", "kitchen"), ("Dormitorio 2", "room"),
                                        ("Baño principal", "bath"), ("WC", "toilet"), ("Laundry", "service"), ("Study", "room")])
def test_a_name_says_what_the_room_is(name, kind):
    assert floorplans.kind_of(name) == kind


@pytest.mark.parametrize("brief", [
    {}, {"storeys": 2}, {"storeys": 3, "roof": "hip", "rooms": [*ROOMS, {"name": "Study", "area": 9}, {"name": "Bathroom 2", "area": 4}]}, {"plot": {"width": 9, "depth": 30}, "storeys": 2, "window_distance": 2},
    {"kind": "apartments", "rooms": FLAT, "plot": {"width": 24, "depth": 30}, "storeys": 3},
    {"kind": "apartments", "rooms": FLAT, "per_floor": 1, "storeys": 2}])
def test_the_rooms_fill_the_floor(brief):
    """Each floor: the rooms do not overlap, fill the building, have a door and their area."""
    given = {"rooms": ROOMS, "plot": PLOT, **brief}
    b_ = generator._brief(given)
    designs = generator._designs(b_)
    assert designs
    for design in designs:
        asked = collections.Counter()
        for n, floor in enumerate(generator._drawn(design, b_)):
            shapes = [unary_union([Polygon(q) for q in r["outline"]]) for r in floor["rooms"]]
            whole = unary_union(shapes)
            assert sum(s.area for s in shapes) == pytest.approx(whole.area, abs=0.01)
            t = b_["outer"]
            assert whole.area == pytest.approx((design["size"][0] - t) * (design["size"][1] - t), abs=0.05)
            for r in floor["rooms"]:
                if r["asked"]:
                    asked[r["unit"], r["name"]] += 1
                    assert r["area"] > 0.75 * r["asked"], (r["name"], r["area"], r["asked"])
            regions = floorplans.regions(design, n, b_)
            doors = {o["room"] for o in floor["openings"] if o["kind"] == "door"}
            windows = {o["room"] for o in floor["openings"] if o["kind"] == "window"}
            for k, r in enumerate(regions):
                if r["asked"] and not design["wrong"]:
                    assert k in doors, r["name"]
                    assert k in windows or r["kind"] not in floorplans.LIT, r["name"]
            assert (n == 0) == any(o.get("entry") for o in floor["openings"])
            for o in floor["openings"]:  # inside its wall, and not over another one
                w = floor["walls"][o["wall"]]
                assert 0 < o["along"] - o["width"] / 2 and o["along"] + o["width"] / 2 < math.dist(w["p"], w["q"])
                for x in floor["openings"]:
                    if x is not o and x["wall"] == o["wall"]:
                        assert abs(x["along"] - o["along"]) >= (x["width"] + o["width"]) / 2
        dwellings = 1 if design["kind"] == "house" else b_["per_floor"] * b_["storeys"]
        assert sum(asked.values()) == len(b_["rooms"]) * dwellings


def test_no_door_stands_in_the_way_in():
    b_ = generator._brief({"rooms": ROOMS, "plot": PLOT, "storeys": 2})
    for design in generator._designs(b_):
        rooms = floorplans.regions(design, 0, b_)
        plan = floorplans.walls(rooms)
        holes = [o for o in floorplans.openings(rooms, plan, b_, design, 0)[0] if o["kind"] == "door"]
        way_in = next(floorplans._on(plan[o["wall"]], o["along"]) for o in holes if o.get("entry"))
        assert all(math.dist(way_in, floorplans._on(plan[o["wall"]], o["along"])) > 1.2 for o in holes if not o.get("entry"))


def test_the_same_brief_gives_the_same_options():
    assert options(storeys=2) == options(storeys=2)


def test_the_options_are_different_and_the_best_is_first():
    found = options()
    assert len(found) >= 3
    assert len({(o["width"], o["depth"], o["entry"]) for o in found}) == len(found)
    assert [o["errors"] for o in found] == sorted(o["errors"] for o in found)
    assert len(options(count=2)) == 2


# ---------------------------------------------------------------- the plot and the limits

def test_the_setbacks_are_kept():
    for o in options(setback_front=4, setback_side=2, setback_back=5):
        assert box(2, 4, 14, 25).buffer(1e-3).covers(Polygon(o["outline"]))


def test_a_turned_and_uneven_plot():
    angle = math.radians(30)
    corners = [(0, 0), (20, 2), (18, 30), (-3, 26)]
    plot = [(x * math.cos(angle) - y * math.sin(angle) + 100, x * math.sin(angle) + y * math.cos(angle) + 50) for x, y in corners]
    inside = Polygon(plot).buffer(-1.5 + 1e-3)
    for turned in (plot, plot[::-1]):  # either way round
        for o in options(plot=turned, setback_front=1.5, setback_side=1.5, setback_back=1.5):
            assert inside.covers(Polygon(o["outline"]))


def test_the_street_side_is_chosen():
    o = options(front=2, setback_front=4)[0]  # the side at y = 30
    ys = [p[1] for p in o["outline"]]
    assert max(ys) == pytest.approx(26, abs=0.01)


def test_windows_only_where_the_boundary_is_far():
    """On a 9 m plot the sides are near the boundary: no windows on them."""
    for o in options(plot={"width": 9, "depth": 30}, storeys=2, window_distance=2):
        for f in o["floors"]:
            for w in (w for w in f["openings"] if w["kind"] == "window"):
                p, q = f["walls"][w["wall"]]["p"], f["walls"][w["wall"]]["q"]
                assert min(p[0], 9 - p[0]) >= 2 or p[1] == pytest.approx(q[1], abs=1e-3)


def test_the_limits_of_the_brief():
    assert all(o["coverage"] <= 15 for o in options(max_coverage=15, storeys=2))
    assert "no plan fits" in refused(max_coverage=10)
    assert "no plan fits" in refused(max_height=5, storeys=2)
    assert "no plan fits" in refused(max_floor_ratio=10)


def test_the_limits_of_the_rules():
    rule("Coverage", "building", measure("coverage"), "lte", 15)
    rule("Bedrooms", "rooms", {"source": "quantity", "name": "area"}, "gte", 11,
         [{"field": {"source": "attribute", "name": "LongName"}, "op": "contains", "value": "bedroom"}])
    rule("Stairs", "stairs", measure("stair_width"), "gte", 1.1)
    rule("Railings", "railings", measure("railing_height"), "gte", 1.0)
    assert generator.building_limits() == {"max_coverage": 15, "stair_width": 1.1, "railing": 1.0}
    assert generator.room_limits("Bedroom 2") == {"area": 11}
    assert generator.room_limits("Kitchen") == {}
    found = ok("generate_buildings", json.dumps({"rooms": ROOMS, "plot": PLOT, "storeys": 2}))
    assert found["rules"] == 4
    for o in found["options"]:
        assert o["coverage"] <= 15
        assert not [i for i in o["issues"] if i["rule"] in ("Coverage", "Stairs", "Railings")]
    best = found["options"][0]
    assert best["errors"] == 0, best["issues"]
    rule("Storeys", "building", measure("storeys"), "lte", 1)
    assert "allow 1 storeys" in refused(storeys=2)


def test_what_a_rule_finds_is_listed():
    rule("Low", "building", measure("building_height"), "gte", 50)  # not one the search can follow
    o = options()[0]
    assert o["errors"] >= 1 and any(i["rule"] == "Low" for i in o["issues"])


def test_the_height_under_a_slab():
    rule("Height", "rooms", {"source": "quantity", "name": "height"}, "gte", 2.9)
    assert not [i for i in options()[0]["issues"] if "slab" in i["message"]]
    assert [i for i in options(storeys=2)[0]["issues"] if "slab" in i["message"]]


# ---------------------------------------------------------------- the model

def test_the_options_do_not_change_the_model():
    level = call("storeys")["storeys"][0]["guid"]
    kind = call("wall_types")["types"][0]["guid"]
    for y in (100, 105):
        ok("create_wall", level, kind, 0, y, 5, y, 3.0, "", "")
    ok("undo")
    call("opening_types", "door"), call("opening_types", "window")
    before, state = lines(), call("state")
    options(storeys=2)
    assert not lines() ^ before
    assert call("state") == state
    ok("redo")
    assert count("IfcWall") == 2
    ok("undo")
    assert count("IfcWall") == 1


@pytest.mark.parametrize("brief", [
    {}, {"storeys": 2, "roof": "gable"}, {"kind": "apartments", "rooms": FLAT, "plot": {"width": 24, "depth": 30}, "storeys": 3}])
def test_an_option_is_built_as_it_was_shown(brief):
    o = options(**brief)[0]
    walls = count("IfcWall")
    create(o["id"], **brief)
    storeys = o["storeys"]
    assert count("IfcWall") == walls + sum(len(f["walls"]) for f in o["floors"])
    assert count("IfcDoor") + count("IfcWindow") == sum(len(f["openings"]) for f in o["floors"])
    assert count("IfcStair") == storeys - 1 and count("IfcRoof") == 1
    assert count("IfcZone") == (o["dwellings"] if o["dwellings"] > 1 else 0)
    levels = sorted(call("storeys")["storeys"], key=lambda s: s["elevation"])
    for level, floor in zip(levels, o["floors"]):
        built = collections.Counter()
        for r in call("rooms", level["guid"])["rooms"]:
            built[r["name"]] += r["area"]
        shown = collections.Counter()
        for r in floor["rooms"]:
            shown[r["name"]] += r["area"]
        assert set(built) == set(shown)
        for name, area in shown.items():
            assert built[name] == pytest.approx(area, rel=0.03, abs=0.1), name
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, log, express_rules=True)
    assert log.statements == []
    assert not [i for i in ok("run_check", "model")["issues"] if i["severity"] == "error"]


def test_one_undo_step():
    before = {e.GlobalId for e in b._model.by_type("IfcProduct")}
    create(storeys=2)
    ok("undo")
    assert {e.GlobalId for e in b._model.by_type("IfcProduct")} == before
    ok("redo")
    assert count("IfcStair") == 1


def test_the_elements_are_normal_ones():
    create()
    wall = next(w for w in b._model.by_type("IfcWall") if ifcopenshell.util.element.get_type(w).Name == "Exterior 300")
    assert ok("delete_elements", json.dumps([wall.GlobalId]))
    assert count("IfcRoof") == 1


def test_levels_that_are_there_are_used():
    ok("add_storey", "First floor", 3.0)
    create(storeys=2)
    assert [s["name"] for s in sorted(call("storeys")["storeys"], key=lambda s: s["elevation"])][1:] == ["First floor", "Roof"]


def test_a_failure_leaves_nothing(monkeypatch):
    from kimbim import roofs

    call("opening_types", "door"), call("opening_types", "window")
    before = lines()
    monkeypatch.setattr(roofs, "create_roof", lambda *a: json.dumps({"ok": False, "error": "no roof today"}))
    assert refused() == "no roof today"
    assert call("create_building", json.dumps({"rooms": ROOMS, "plot": PLOT}), 0)["error"] == "no roof today"
    assert not lines() ^ before


def test_the_cost_of_an_option():
    assert all(o["cost"] == 0 for o in options())
    ok("set_cost_rates", json.dumps([{"type": "Exterior 300", "unit": "m2", "rate": 100}]))
    o = options()[0]
    assert o["cost"] > 0 and o["unpriced"] > 0
    create(o["id"])
    assert ok("cost_estimate")["total"] == pytest.approx(o["cost"], abs=0.05)
    assert options(plot=[[100, 0], [116, 0], [116, 30], [100, 30]])[0]["cost"] == pytest.approx(o["cost"], abs=0.05)  # only its own


# ---------------------------------------------------------------- wrong briefs

@pytest.mark.parametrize("brief, message", [
    ({"rooms": []}, "from 2 to"), ({"rooms": ROOMS[1:]}, "one living room"), ({"rooms": [{"name": "Living", "area": -1}]}, "each room"),
    ({"rooms": [*ROOMS, {"name": "X", "area": 5, "count": 99}]}, "each room"), ({"storeys": 4}, "1 to 3"), ({"storeys": 0}, "storeys"),
    ({"kind": "castle"}, "kind"), ({"plot": {"width": 0, "depth": 5}}, "plot"), ({"plot": [[0, 0], [9, 9], [9, 0], [0, 9]]}, "crosses"),
    ({"plot": None}, "site boundary"), ({"front": 7}, "street side"), ({"setback_side": 8}, "no room"), ({"setback_side": -1}, "setback_side"),
    ({"floor_height": 1}, "floor height"), ({"outer_type": "none"}, "no type"), ({"colour": 1}, "colour"), ({"plot": {"width": 5, "depth": 5}}, "no plan")])
def test_what_is_wrong_is_said(brief, message):
    assert message in refused(**brief)


def test_an_option_that_is_not_there():
    assert "no option" in call("create_building", json.dumps({"rooms": ROOMS, "plot": PLOT}), 50)["error"]
    assert not call("generate_buildings", "nothing")["ok"]


# ---------------------------------------------------------------- the agent

def test_the_agent_tools():
    from kimbim.agent import tools  # noqa: F401
    from kimbim.agent.catalogue import TOOLS

    assert {n: TOOLS[n].writes for n in TOOLS if n.startswith("generator.")} == {
        "generator.limits": False, "generator.options": False, "generator.create": True}
    limits, look, make = (TOOLS[f"generator.{x}"].fn for x in ("limits", "options", "create"))
    assert limits(None)["plot"] == []
    r = look(None, rooms=ROOMS, plot=PLOT)
    assert {x["name"] for x in r["options"][0]["floors"][0]} >= {"Living room", "Bedroom 1", "Bedroom 2"}
    assert "walls" not in json.dumps(r)
    assert make(None, option=r["options"][0]["id"], rooms=ROOMS, plot=PLOT)["created"] > 10
    assert count("IfcRoof") == 1
