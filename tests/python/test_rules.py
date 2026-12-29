# SPDX-License-Identifier: GPL-3.0-or-later
"""D413: project rules (a building code's limits, written by the user) and the check while drawing."""
import json

import pytest

from kimbim import app_bridge as b
from kimbim import rules


def call(fn, *args):
    return json.loads(getattr(rules if fn == "read_text" else b, fn)(*args))


def ok(fn, *args):
    r = call(fn, *args)
    assert r["ok"], r
    return r


def measure(name):
    return {"source": "measure", "name": name}


def rule(subject, field, op, value=None, **more):
    return {"subject": subject, "field": measure(field) if isinstance(field, str) else field, "op": op,
            **({} if value is None else {"value": value}), **more}


def save(name, r, replaces=""):
    return ok("save_rule", name, json.dumps(r), replaces)


def check():
    return ok("run_check", "rules")


def live(changed=(), removed=(), near=()):
    return ok("live_check", json.dumps(list(changed)), json.dumps(list(removed)), json.dumps(list(near)))


@pytest.fixture
def flat():
    """A 10 x 6 m box of 300 mm walls (axes) split at x = 4: a bedroom (left) and a kitchen (right)."""
    ok("new_project", "Flat")
    level = call("storeys")["storeys"][0]["guid"]
    types = {t["name"]: t for t in call("wall_types")["types"]}
    outer = types["Exterior 300"]["guid"]
    inner = next(t for n, t in types.items() if n != "Exterior 300")
    corners, walls = [(0, 0), (10, 0), (10, 6), (0, 6)], []
    for i in range(4):
        (x1, y1), (x2, y2) = corners[i], corners[(i + 1) % 4]
        walls.append(ok("create_wall", level, outer, x1, y1, x2, y2, 3.0, walls[-1] if walls else "",
                        walls[0] if i == 3 else "")["guid"])
    partition = ok("create_wall", level, inner["guid"], 4, 0, 4, 6, 3.0, "", "")["guid"]
    ok("create_room", level, 2.0, 3.0, "Bedroom")
    ok("create_room", level, 7.0, 3.0, "Kitchen")
    rooms = {r["name"]: r["guid"] for r in call("rooms", level)["rooms"]}
    half = inner["thickness"] / 2
    return {"level": level, "walls": walls, "partition": partition, "rooms": rooms, "outer": outer,
            "bedroom": (3.85 - half, 5.7), "kitchen": (5.85 - half, 5.7)}


def test_the_narrowest_width_of_a_room(flat):
    width = flat["bedroom"][0]
    save("Bedrooms", rule("rooms", "narrowest", "gte", round(width + 0.1, 3), reference="Art. 5"))
    r = check()
    assert [i["guids"] for i in r["issues"]] == [[flat["rooms"]["Bedroom"]]]
    assert r["issues"][0]["severity"] == "error" and "(Art. 5)" in r["issues"][0]["message"]
    assert r["groups"] == [{"name": "Bedrooms", "status": "fail", "detail": "1"}]
    save("Bedrooms", rule("rooms", "narrowest", "gte", round(width, 3)), "Bedrooms")  # the limit itself passes
    assert check()["issues"] == []


def test_conditions_pick_the_elements(flat):
    name = {"field": {"source": "attribute", "name": "LongName"}, "op": "contains", "value": "kitch"}
    save("Kitchens", rule("rooms", "narrowest", "gte", 50, when=[name], severity="warning"))
    r = check()
    assert [(i["guids"], i["severity"]) for i in r["issues"]] == [([flat["rooms"]["Kitchen"]], "warning")]


def test_windows_to_the_outside(flat):
    kinds = {k: call("opening_types", k)["types"][0] for k in ("window", "door")}

    def insert(kind, wall, at):
        t = kinds[kind]
        ok("insert_opening", kind, wall, t["guid"], at, t["width"], t["height"], t["sill"])
        return t["width"] * t["height"]

    window = insert("window", flat["walls"][0], 2.0)  # the bedroom's, in the south wall
    insert("door", flat["partition"], 3.0)  # between the rooms: not to the outside
    save("Light", rule("rooms", "window_ratio", "gte", 1000))
    save("Air", rule("rooms", "opening_area", "gte", 1000))
    r = check()
    texts = {(i["group"], i["guids"][0]): i["message"] for i in r["issues"]}
    w, d = flat["bedroom"]
    ratio = f"{100 * window / (w * d):.2f}".rstrip("0").rstrip(".")
    assert f": {ratio} %" in texts["Light", flat["rooms"]["Bedroom"]]
    assert ": 0 %" in texts["Light", flat["rooms"]["Kitchen"]]
    assert f": {window:.2f} m²" in texts["Air", flat["rooms"]["Bedroom"]]
    door = insert("door", flat["walls"][1], 3.0)  # the kitchen's, in the east wall
    texts = {(i["group"], i["guids"][0]): i["message"] for i in check()["issues"]}
    assert f": {door:.2f} m²" in texts["Air", flat["rooms"]["Kitchen"]]
    assert ": 0 %" in texts["Light", flat["rooms"]["Kitchen"]]


def test_the_whole_building(flat):
    slab = call("slab_types")["types"][0]["guid"]
    ok("create_slab", flat["level"], slab, json.dumps([[0, 0], [10, 0], [10, 6], [0, 6]]))
    save("Footprint", rule("building", "footprint", "lte", 50))
    save("Coverage", rule("building", "coverage", "lte", 50))
    save("Height", rule("building", "building_height", "lte", 2.5))
    r = check()
    found = {i["group"]: i for i in r["issues"]}
    assert "60.00 m²" in found["Footprint"]["message"] and ": 3 m" in found["Height"]["message"]
    # No plot: it can't be said, so it is not passed and not failed.
    assert found["Coverage"]["severity"] == "info" and "could not be measured" in found["Coverage"]["message"]
    assert {g["name"]: g["status"] for g in r["groups"]} == {"Footprint": "fail", "Coverage": "info", "Height": "fail"}


def test_property_rules_and_ifc_classes(flat):
    fire = {"source": "property", "pset": "Pset_WallCommon", "name": "FireRating"}
    save("Fire", rule({"classes": ["IfcWall"]}, fire, "is_not_empty"))
    assert len(check()["issues"]) == 5
    save("Fire", rule({"classes": ["IfcWall"]}, fire, "is_not_empty", enabled=False), "Fire")
    assert check()["issues"] == []


@pytest.mark.parametrize("bad", [
    rule("rooms", "narrowest", "gte"), rule("rooms", "narrowest", "gte", "wide"), rule("rooms", "narrowest", "gte", True),
    rule("rooms", "riser", "lte", 0.18), rule("rooms", "nope", "lte", 1), rule("nope", "narrowest", "gte", 1),
    rule("building", {"source": "quantity", "name": "area"}, "gte", 1), rule({"classes": ["Wall"]}, "narrowest", "gte", 1),
    rule("rooms", "narrowest", "gte", 1, severity="fatal"), rule("rooms", "narrowest", "between", 1), [], {}])
def test_a_bad_rule_is_refused(flat, bad):
    assert not call("save_rule", "Bad", json.dumps(bad))["ok"]
    assert call("rule_list")["rules"] == {}
    assert not call("set_project_settings", json.dumps({"check_rules": {"Bad": bad}}))["ok"]


def count(op, value, per="building"):
    return {"op": op, "value": value, "per": per}


@pytest.mark.parametrize("bad", [
    count("gt", 1), count("gte", -1), count("gte", 1.5), count("gte", True), count("gte", 1, "zone"), {}, None])
def test_a_bad_count_is_refused(flat, bad):
    assert not call("save_rule", "Bad", json.dumps(rule("rooms", "narrowest", "gte", 1, count=bad)))["ok"]


def test_what_can_not_be_counted_is_refused(flat):
    assert not call("save_rule", "Bad", json.dumps(rule("building", "storeys", "gte", 1, count=count("gte", 1))))["ok"]
    assert not call("save_rule", "Bad", json.dumps(rule("railings", "railing_height", "gte", 1, count=count("gte", 1, "dwelling"))))["ok"]


def test_a_rule_counts_the_elements(flat):
    """D433: one room of the size, not all of them."""
    big = [{"field": {"source": "quantity", "name": "area"}, "op": "gte", "value": 30}]
    save("Big", rule("rooms", "narrowest", "gte", 5, when=big, count=count("gte", 1), reference="Art. 9"))  # the kitchen is 33 m2
    assert check()["issues"] == []
    save("Big", rule("rooms", "narrowest", "gte", 5, when=big, count=count("gte", 2), reference="Art. 9"), "Big")
    issue, = check()["issues"]
    assert issue["severity"] == "error" and issue["message"] == (
        "1 rooms with Area: at least 30.00 m², Narrowest width: at least 5 m; the rule asks for at least 2 (Art. 9)")
    save("Big", rule("rooms", "narrowest", "gte", 1, count=count("lte", 1)), "Big")
    issue, = check()["issues"]
    assert set(issue["guids"]) == set(flat["rooms"].values())  # the ones that are too many
    save("Big", rule("rooms", "narrowest", "gte", 1, count=count("eq", 2)), "Big")
    assert check()["issues"] == []


def test_a_count_on_each_level(flat):
    upper = ok("add_storey", "Upper", 3.0)["guid"]
    save("One", rule("walls", {"source": "quantity", "name": "length"}, "gte", 8, count=count("gte", 1, "level")))
    assert check()["issues"] == []  # a level without walls is not asked
    ok("create_wall", upper, flat["outer"], 0, 0, 5, 0, 3.0, "", "")
    issue, = check()["issues"]
    assert issue["message"].startswith("Upper: 0 walls with ")


def test_a_count_in_each_dwelling(flat):
    bedroom, kitchen = flat["rooms"]["Bedroom"], flat["rooms"]["Kitchen"]
    save("Big", rule("rooms", {"source": "quantity", "name": "area"}, "gte", 30, count=count("gte", 1, "dwelling")))
    assert check()["issues"] == []  # no dwellings: the project is one
    ok("set_dwelling", json.dumps([bedroom, kitchen]), "101")
    assert check()["issues"] == []
    ok("set_dwelling", json.dumps([bedroom]), "102")  # it leaves the first one
    issue, = check()["issues"]
    assert issue["message"].startswith("102: 0 rooms") and issue["guids"] == [bedroom]
    ok("undo")
    assert check()["issues"] == []
    ok("redo")
    ok("set_dwelling", json.dumps([bedroom]), "")
    assert [z.Name for z in b._model.by_type("IfcZone")] == ["101"]  # an empty dwelling goes
    assert not call("set_dwelling", json.dumps([flat["walls"][0]]), "101")["ok"]


def test_a_count_with_a_value_that_is_not_known(flat):
    """Two railings of another program: their gaps may or may not be right."""
    a = ok("create_railing", flat["level"], json.dumps([[1, 1], [3, 1]]))["guid"]
    save("Gap", rule("railings", "railing_gap", "lte", 0.14, count=count("gte", 1)))
    assert check()["issues"] == []
    import ifcopenshell.api.pset
    import ifcopenshell.util.element

    pset = ifcopenshell.util.element.get_psets(b._model.by_guid(a))["KIMBIM_Railing"]["id"]
    ifcopenshell.api.pset.edit_pset(b._model, pset=b._model.by_id(pset), properties={"Gap": None})
    issue, = check()["issues"]
    assert issue["severity"] == "info" and "1 could not be measured" in issue["message"]


def test_the_gaps_of_a_railing(flat):
    railing = ok("create_railing", flat["level"], json.dumps([[1, 1], [2.43, 1]]))["guid"]
    save("Gap", rule("railings", "railing_gap", "lte", 0.14))
    assert check()["issues"] == []
    save("Gap", rule("railings", "railing_gap", "lte", 0.05), "Gap")
    assert [i["guids"] for i in check()["issues"]] == [[railing]]


def test_the_live_check_says_when_a_count_breaks(flat):
    """While drawing, a room that is not there yet is not a finding; one that was there and is not any more is."""
    save("Big", rule("rooms", {"source": "quantity", "name": "area"}, "gte", 30, count=count("gte", 1)))
    save("Three", rule("rooms", {"source": "quantity", "name": "area"}, "gte", 1, count=count("gte", 3)))
    save("Two", rule("rooms", {"source": "quantity", "name": "area"}, "gte", 1, count=count("lte", 1)))
    assert [i["group"] for i in live([flat["partition"]])["new"]] == ["Two"]  # too many is always one
    moved = ok("move_elements", json.dumps([flat["partition"]]), 1.0, 0.0)["geometry"]
    assert [i["group"] for i in live(moved["changed"], moved["removed"])["new"]] == ["Big"]
    assert live([flat["walls"][1]])["new"] == []
    back = ok("undo")["geometry"]
    assert [i["group"] for i in live(back["changed"], back["removed"])["issues"]] == ["Two"]


def test_rules_are_undone_renamed_and_shared(flat, tmp_path):
    assert check()["empty"] == "no_rules"
    save("A", rule("rooms", "narrowest", "gte", 1))
    save("B", rule("doors", {"source": "quantity", "name": "width"}, "gte", 0.8))
    assert not call("save_rule", "B", json.dumps(rule("rooms", "narrowest", "gte", 1)))["ok"]  # the name is taken
    save("C", rule("rooms", "narrowest", "gte", 2), "A")
    assert set(call("rule_list")["rules"]) == {"B", "C"}
    path = str(tmp_path / "rules.json")
    assert ok("export_rules", path)["rules"] == 2
    ok("undo")
    assert set(call("rule_list")["rules"]) == {"A", "B"}
    ok("change_rules", '["A"]', "delete")
    assert not call("change_rules", '["A"]', "delete")["ok"]
    assert ok("import_rules", path)["rules"] == 2
    assert set(call("rule_list")["rules"]) == {"B", "C"}
    (tmp_path / "other.json").write_text("{}")
    assert not call("import_rules", str(tmp_path / "other.json"))["ok"]


def test_only_errors_block_a_version(flat, tmp_path):
    ok("enable_versioning", str(tmp_path / "project"), "Start")
    ok("set_project_settings", json.dumps({"precommit_checks": [{"check": "rules", "mode": "block"}]}))
    save("Width", rule("rooms", "narrowest", "gte", 50))
    r = call("save_version", "Too narrow")
    assert not r["ok"] and r["blocked"]
    save("Width", rule("rooms", "narrowest", "gte", 50, severity="warning"), "Width")
    assert ok("save_version", "Noted")["checks"][0]["failed"]
    save("Width", rule("building", "coverage", "lte", 50), "Width")  # no plot: recorded, not failed
    assert not ok("save_version", "Not measured")["checks"][0]["failed"]


def test_an_agents_proposal_waits_for_approval(flat):
    first = {**rule("rooms", "narrowest", "gte", 50, reference="Art. 1", quote="no less than 50 m"), "name": "Width"}
    second = {**rule("rooms", {"source": "quantity", "name": "height"}, "gte", 40, reference="Art. 2", quote="40 m high"),
              "name": "Height"}
    assert not call("propose_rules", "Code", "", json.dumps([first, {**second, "quote": ""}]))["ok"]
    assert call("rule_list")["rules"] == {}  # all or none
    ok("propose_rules", "Code", "code.pdf", json.dumps([first, second]))
    stored = call("rule_list")["rules"]
    assert {r["set"] for r in stored.values()} == {"Code"} and all(r["proposed"] for r in stored.values())
    assert check()["issues"] == [] and live(flat["walls"])["issues"] == []
    ok("change_rules", '["Width"]', "enable")
    assert {i["group"] for i in check()["issues"]} == {"Width"}
    assert "Width: there is already" in call("propose_rules", "Code", "", json.dumps([first]))["error"]
    ok("change_rules", '["Width", "Height"]', "disable")
    assert check()["issues"] == [] and call("rule_list")["rules"]["Height"]["proposed"]  # off is not approved
    ok("undo")
    assert len(check()["issues"]) == 2


def test_a_regulation_is_read_as_text(tmp_path):
    import fitz

    pdf = fitz.open()
    for n in (1, 2, 3):
        pdf.new_page().insert_text((72, 72), f"Article {n}")
    pdf.save(tmp_path / "code.pdf")
    r = ok("read_text", str(tmp_path / "code.pdf"), 2, 5)
    assert r["pages"] == 3 and [t["page"] for t in r["text"]] == [2, 3] and "Article 2" in r["text"][0]["text"]
    (tmp_path / "code.html").write_text("<style>p {}</style><p>Lado m&iacute;nimo</p>")
    assert ok("read_text", str(tmp_path / "code.html"), 1, 1)["text"][0]["text"].strip() == "Lado mínimo"
    (tmp_path / "bad.pdf").write_text("x")
    assert not call("read_text", str(tmp_path / "bad.pdf"), 1, 1)["ok"]
    assert not call("read_text", str(tmp_path / "secret.key"), 1, 1)["ok"]


# ---------------------------------------------------------------- while drawing

def test_the_live_check_follows_the_edits(flat):
    save("Width", rule("rooms", "narrowest", "gte", 3.5))
    assert live([flat["partition"]])["issues"] == []
    moved = ok("move_elements", json.dumps([flat["partition"]]), -1.0, 0.0)["geometry"]
    r = live(moved["changed"], moved["removed"])
    assert [i["guids"] for i in r["new"]] == [[flat["rooms"]["Bedroom"]]]
    again = live([flat["walls"][1]])
    assert len(again["issues"]) == 1 and again["new"] == []  # still there, and said once
    back = ok("undo")["geometry"]
    assert live(back["changed"], back["removed"])["issues"] == []


def test_the_live_check_finds_clashes_of_what_changed(flat):
    ok("set_project_settings", json.dumps({"clash_sets": {"Columns": {
        "a": {"classes": ["IfcColumn"]}, "b": {"classes": ["IfcWall"]}, "mode": "hard", "tolerance": 0.002}}}))
    kind = call("column_types")["types"][0]["guid"]
    free = ok("create_column", flat["level"], kind, 7.0, 3.0, 3.0)["guid"]
    assert live([free], [], [free])["issues"] == []
    hit = ok("create_column", flat["level"], kind, 5.0, 0.0, 3.0)["guid"]
    r = live([hit], [], [hit, flat["walls"][0]])
    assert [set(i["guids"]) for i in r["new"]] == [{hit, flat["walls"][0]}]
    assert len(live([free], [], [free])["issues"]) == 1  # another edit keeps it
    ok("delete_elements", json.dumps([hit]))
    assert live([], [hit])["issues"] == []


def test_the_live_check_forgets_an_edited_rule_and_can_be_off(flat):
    everything = [*flat["walls"], flat["partition"]]
    save("Width", rule("rooms", "narrowest", "gte", 50))
    assert len(live(everything)["issues"]) == 2
    save("Width", rule("rooms", "narrowest", "gte", 1), "Width")
    assert live()["issues"] == []
    save("Width", rule("rooms", "narrowest", "gte", 50), "Width")
    assert len(live(everything)["issues"]) == 2
    ok("set_project_settings", json.dumps({"live_checks": False}))
    assert live(everything)["issues"] == []
    ok("new_project", "Other")
    assert live()["issues"] == []


def test_a_bad_clash_set_does_not_stop_the_drawing(flat):
    ok("set_project_settings", json.dumps({"clash_sets": {"Gone": {
        "a": {"criteria": "Deleted"}, "mode": "hard", "tolerance": 0.002}}}))
    assert not call("live_check", json.dumps(flat["walls"]))["ok"]  # an answer, not an exception


def test_the_montevideo_rules_load_and_check_a_dwelling(flat):
    """docs/rules: the file loads as it is, picks rooms by their Spanish names and finds what is too small."""
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "docs" / "rules" / "uy-montevideo-vivienda.json"
    for r in json.loads(path.read_text(encoding="utf-8"))["rules"].values():
        assert r["reference"].startswith("D.33") and r["quote"] and r["source"].startswith("https://normativa.montevideo.gub.uy/")
    ok("import_rules", str(path))
    bedroom, kitchen = flat["rooms"]["Bedroom"], flat["rooms"]["Kitchen"]
    ok("edit_room", bedroom, json.dumps({"name": "Dormitorio"}))
    ok("edit_room", kitchen, json.dumps({"name": "Cocina"}))

    def found(guid):
        return {i["group"]: i["severity"] for i in check()["issues"] if i["guids"] == [guid]}

    assert found(bedroom) == {"Habitación: iluminación y ventilación": "error"}  # big enough, without a window
    assert found(kitchen) == {"Cocina: ventana": "warning", "Cocina: superficie mínima de la ventana": "warning"}
    t = call("opening_types", "window")["types"][0]
    ok("insert_opening", "window", flat["walls"][3], t["guid"], 3.0, 2.0, 1.2, 0.9)  # 2.4 of about 21 m2
    assert found(bedroom) == {}
    ok("edit_room", bedroom, json.dumps({"name": "Pasillo"}))  # not a habitable room any more
    assert found(bedroom) == {}
    ok("move_elements", json.dumps([flat["partition"]]), -1.0, 0.0)
    ok("create_wall", flat["level"], flat["outer"], 1.3, 0, 1.3, 6, 3.0, "", "")  # under 1.8 m is left
    ok("edit_room", bedroom, json.dumps({"name": "Dormitorio"}))
    assert found(bedroom)["Habitación: lado"] == "error"
    big = "Una habitación de 10 m² con un lado de 2,50 m"  # D433: the only bedroom is narrow now
    assert [i["guids"] for i in check()["issues"] if i["group"] == big] == [[]]
    ok("edit_room", kitchen, json.dumps({"name": "Estar"}))
    assert not [i for i in check()["issues"] if i["group"] == big]
    ok("set_dwelling", json.dumps([bedroom]), "101")  # the living room is not in this dwelling
    assert [i["guids"] for i in check()["issues"] if i["group"] == big] == [[bedroom]]
