# SPDX-License-Identifier: GPL-3.0-or-later
"""Slice 16 (M4 exit): project info, sheets with a title block, drawings placed at scale, SVG export."""
import json
import re
import sys
from pathlib import Path

import ifcopenshell.validate
import pytest

from kimbim import app_bridge as b
from kimbim import drawings as D
from kimbim import sheets as Sh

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


def drawing(name):
    return next(d["guid"] for d in call("drawings")["drawings"] if d["name"] == name)


def test_project_info_lives_in_ifc_fields():
    assert call("new_project", "Casa")["ok"]
    info = {"number": "2026-014", "name": "Casa Lecot", "client": "Familia Lecot",
            "address": "Av. Siempreviva 742, Montevideo"}
    assert call("set_project_info", json.dumps(info))["ok"]
    assert call("project_info")["number"] == "2026-014"
    assert call("project_info")["client"] == "Familia Lecot"
    project = b._model.by_type("IfcProject")[0]
    assert project.Name == "2026-014" and project.LongName == "Casa Lecot"
    assert b._model.by_type("IfcBuilding")[0].BuildingAddress.AddressLines[0] == "Av. Siempreviva 742, Montevideo"
    actor = next(a for a in b._model.by_type("IfcActor"))
    assert actor.TheActor.Name == "Familia Lecot"
    assert call("undo")["ok"] and call("project_info")["client"] == ""


def test_changing_the_client_or_address_leaves_no_orphans():
    """Replacing the client removed the actor but left its organization and role behind (loose records
    that showed up in Compare); clearing the address left the postal address."""
    assert call("new_project", "Casa")["ok"]
    f = b._model
    before = {t: len(f.by_type(t)) for t in ("IfcOrganization", "IfcActorRole", "IfcPostalAddress")}
    for client in ("Ana", "Beto", ""):
        assert call("set_project_info", json.dumps({"client": client, "address": "Calle 1"}))["ok"]
    assert call("set_project_info", json.dumps({"address": ""}))["ok"]
    assert {t: len(f.by_type(t)) for t in before} == before
    assert call("project_info")["client"] == "" and call("project_info")["address"] == ""


def test_sheet_sets_for_batch_publishing(house):
    """D172: named sheet subsets for publishing, validated against the sheets."""
    a = call("add_sheet", "A3", "Planta")["number"]
    b = call("add_sheet", "A3", "Sección")["number"]
    assert call("save_sheet_set", "Issue 1", json.dumps([a]))["ok"]
    assert call("sheet_sets")["sets"] == [{"name": "Issue 1", "sheets": [a]}]
    assert not call("save_sheet_set", "", json.dumps([a]))["ok"]
    assert not call("save_sheet_set", "Bad", json.dumps(["NOPE"]))["ok"]
    assert call("save_sheet_set", "Both", json.dumps([a, b]))["ok"]
    assert [s["name"] for s in call("sheet_sets")["sets"]] == ["Both", "Issue 1"]
    assert call("delete_sheet_set", "Issue 1")["ok"]
    assert [s["name"] for s in call("sheet_sets")["sets"]] == ["Both"]
    assert not call("delete_sheet_set", "Issue 1")["ok"]


def test_revisions_and_sheet_revision(house):
    """D171: revisions are project records; a sheet carries one in its title block."""
    r = call("save_revision", "A", "2026-11-03", "First issue")
    assert r["ok"], r
    assert [x["code"] for x in call("revisions")["revisions"]] == ["A"]
    number = call("add_sheet", "A3", "Planta")["number"]
    assert call("set_sheet_revision", number, "A")["ok"]
    assert call("sheet_revision", number)["revision"] == "A"
    sheet = next(s for s in call("sheets")["sheets"] if s["number"] == number)
    assert sheet["title_block"]["fields"]["revision"] == "A"
    assert not call("set_sheet_revision", number, "Z")["ok"]  # not a project revision
    assert call("set_sheet_revision", number, "")["ok"]       # clear it
    assert call("sheet_revision", number)["revision"] == ""
    assert call("delete_revision", "A")["ok"]
    assert call("revisions")["revisions"] == []


def test_sheets_are_numbered_and_hold_drawings_at_scale(house):
    a1 = call("add_sheet", "A1", "Plans")
    a3 = call("add_sheet", "A3", "Details")
    assert a1["ok"] and a1["number"] == "A02" and a3["number"] == "A03"  # after the house's A01
    plan = drawing("Level 2 Floor Plan")
    r = call("place_drawing", "A02", plan, -1, -1, 100)
    assert r["ok"], r

    def view_of(number):
        return next(s for s in call("sheets")["sheets"] if s["number"] == number)["views"][0]

    sheet = next(s for s in call("sheets")["sheets"] if s["number"] == "A02")
    assert sheet["paper"] == "A1" and (sheet["width"], sheet["height"]) == (841, 594)
    view = view_of("A02")
    assert view["drawing"] == plan and view["scale"] == 100 and view["w"] > 50
    assert call("move_placed", "A02", plan, 40, 50)["ok"]
    view = view_of("A02")
    assert (view["x"], view["y"]) == (40, 50)
    assert call("set_placed_scale", "A02", plan, 50)["ok"]  # 1:50 doubles its size on the sheet
    assert abs(view_of("A02")["w"] - 2 * view["w"]) < 0.5
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    assert logger.statements == []
    assert call("delete_sheet", "A03")["ok"]
    assert [s["number"] for s in call("sheets")["sheets"]] == ["A01", "A02"]
    assert call("undo")["ok"] and len(call("sheets")["sheets"]) == 3


def test_a_drawing_with_its_own_scale_keeps_its_size_on_the_sheet(house):
    """A plan set to 1:250 is generated at 1:250; placed at 1:250 it must not be scaled again (it showed at
    1:625)."""
    plan = drawing("Level 2 Floor Plan")
    assert call("add_sheet", "A1", "Scaled")["number"] == "A02"
    assert call("place_drawing", "A02", plan, 20, 20, 100)["ok"]
    w100 = next(s for s in call("sheets")["sheets"] if s["number"] == "A02")["views"][0]["w"]
    assert json.loads(D.set_drawing_scale(plan, 250))["ok"]
    assert call("set_placed_scale", "A02", plan, 250)["ok"]
    svg = call("sheet_svg", "A02")["svg"]  # generates the drawing at 1:250 (sizes refresh after it)
    k = float(re.search(r'class="kimbim-view" transform="translate\([^)]*\) scale\(([\d.]+)\)', svg).group(1))
    assert abs(k - 1.0) < 1e-6  # the 1:250 SVG goes on the sheet as it is
    view = next(s for s in call("sheets")["sheets"] if s["number"] == "A02")["views"][0]
    # about 1/2.5 of the 1:100 width; labels and margins keep their paper size, so a little more
    assert 0.38 * w100 < view["w"] < 0.55 * w100, (view["w"], w100)


def test_a_cropped_drawing_is_clipped_to_its_crop_on_the_sheet(house):
    """A section cropped to a 15 m bay drew its slabs right across the sheet: the sheet put the cropped
    drawing's content in a group without clipping it to the drawing's viewBox."""
    plan = drawing("Level 2 Floor Plan")
    assert json.loads(D.set_drawing_crop(plan, 20, 20, 60, 50))["ok"]
    assert call("add_sheet", "A1", "Cropped")["number"] == "A02"
    assert call("place_drawing", "A02", plan, 30, 30, 100)["ok"]
    svg = call("sheet_svg", "A02")["svg"]
    clip = re.search(r'<defs><clipPath id="(kimbim-view-clip-\d+)"><rect x="20.000" y="20.000" width="40.000" '
                     r'height="30.000"/></clipPath></defs>', svg)
    assert clip, svg[:2000]
    assert f'clip-path="url(#{clip.group(1)})"' in svg
    from xml.dom import minidom
    minidom.parseString(svg)  # one id per view, inside <defs> (F15)


def test_sheet_settings_change_its_data_and_background(house):
    before = _sheet_of("A01")
    r = call("update_sheet", "A01", json.dumps({"title": "Ground plans", "number": "B01", "paper": "A3",
                                                "background": "#f4f0e6"}))
    assert r["ok"], r
    assert r["number"] == "B01"
    sheet = _sheet_of("B01")
    assert sheet["title"] == "Ground plans" and sheet["paper"] == "A3"
    assert sheet["background"] == "#f4f0e6"
    assert 'fill="#f4f0e6"' in call("sheet_svg", "B01")["svg"]
    # One undo step puts the number, title, paper and colour back.
    assert call("undo")["ok"]
    back = _sheet_of("A01")
    assert (back["title"], back["paper"], back["background"]) == (before["title"], before["paper"], "#ffffff")


def test_sheet_settings_rescale_and_remove_placed_drawings(house):
    sheet = _sheet_of("A01")
    guid = sheet["views"][0]["drawing"]
    assert call("update_sheet", "A01", json.dumps({"placements": {guid: {"scale": 50}}}))["ok"]
    view = next(v for v in _sheet_of("A01")["views"] if v["drawing"] == guid)
    assert view["scale"] == 50
    assert call("update_sheet", "A01", json.dumps({"removed": [guid]}))["ok"]
    assert all(v["drawing"] != guid for v in _sheet_of("A01")["views"])
    assert call("undo")["ok"]  # the removal and the scale change are undoable on their own
    assert any(v["drawing"] == guid for v in _sheet_of("A01")["views"])


def test_placed_drawing_settings_move_rescale_and_retitle(house):
    sheet = _sheet_of("A01")
    guid = sheet["views"][0]["drawing"]
    before = next(v for v in sheet["views"] if v["drawing"] == guid)
    r = call("update_placed", "A01", guid, json.dumps({"x": 25, "y": 30, "scale": 50,
                                                       "title": "Ground floor"}))
    assert r["ok"], r
    after = next(v for v in _sheet_of("A01")["views"] if v["drawing"] == guid)
    assert (after["x"], after["y"], after["scale"]) == (25, 30, 50)
    assert after["name"] == "Ground floor"
    assert call("undo")["ok"]
    back = next(v for v in _sheet_of("A01")["views"] if v["drawing"] == guid)
    assert (back["name"], back["scale"]) == (before["name"], before["scale"])


def test_deleting_a_drawing_removes_it_from_its_sheets(house):
    guid = _sheet_of("A01")["views"][0]["drawing"]
    assert call("delete_drawing", guid)["ok"]
    assert all(v["drawing"] != guid for s in call("sheets")["sheets"] for v in s["views"])
    assert call("undo")["ok"]  # the view goes back with the drawing
    assert any(v["drawing"] == guid for s in call("sheets")["sheets"] for v in s["views"])


def test_deleting_a_drawing_as_an_element_also_clears_its_sheets(house):
    guid = _sheet_of("A01")["views"][0]["drawing"]
    deleted = call("delete_elements", json.dumps([guid]))
    assert deleted["ok"], deleted
    assert all(v["drawing"] != guid for s in call("sheets")["sheets"] for v in s["views"])
    assert call("undo")["ok"]
    assert any(v["drawing"] == guid for s in call("sheets")["sheets"] for v in s["views"])


def test_listing_sheets_after_an_edit_never_generates_drawings(house, monkeypatch):
    """sheets() runs on the GUI thread after every edit. It measured each placed drawing at the new model
    state by generating it (52 s for a real elevation); it now reuses the last size until the background
    generation of the sheet brings the new one."""
    from kimbim import drawings as D

    sizes = {v["drawing"]: (v["w"], v["h"]) for s in call("sheets")["sheets"] for v in s["views"]}
    assert sizes
    first = next(iter(sizes))
    assert call("move_placed", "A01", first, 40, 50)["ok"]  # an edit: a new model state

    def generate(*_):
        raise AssertionError("sheets() generated a drawing on the GUI thread")

    with monkeypatch.context() as m:
        m.setattr(D, "generate_drawing", generate)
        after = {v["drawing"]: (v["w"], v["h"]) for s in call("sheets")["sheets"] for v in s["views"]}
    assert after == sizes
    assert call("sheet_svg", "A01")["ok"]  # the background generation of the sheet...
    with monkeypatch.context() as m:
        m.setattr(D, "generate_drawing", generate)
        assert {v["drawing"] for s in call("sheets")["sheets"] for v in s["views"]} == set(sizes)  # ...is reused


def test_every_reference_on_a_composed_sheet_resolves(house):
    """The drawings' <defs> (the serializer's dimension arrow markers) were dropped while their style,
    which points at them with url(#...), was kept."""
    import re

    svg = call("sheet_svg", "A01")["svg"]
    refs = set(re.findall(r"url\(#([^)]+)\)", svg)) | set(re.findall(r'href="#([^"]+)"', svg))
    ids = re.findall(r' id="([^"]+)"', svg)
    assert refs <= set(ids), refs - set(ids)
    assert "<style" not in svg  # D73: drawings are styled by attributes (graphics.style_svg), not CSS


def test_m4_exit_sheet_has_plan_section_elevation_and_title_block(house, tmp_path):
    # make_house builds the M4 exit sheet: the ground floor plan, a section and the south elevation.
    sheet = next(s for s in call("sheets")["sheets"] if s["number"] == "A01")
    names = sorted(v["name"] for v in sheet["views"])
    assert names == ["Level 1 Floor Plan", "Section 1", "South Elevation"]
    r = call("sheet_svg", "A01")
    assert r["ok"], r
    svg = r["svg"]
    assert re.search(r'<svg[^>]*width="420mm" height="297mm" viewBox="0 0 420 297"', svg)  # A3
    assert svg.count('class="kimbim-view"') == 3
    for text in ("NicBim two-storey house", "A01", "1:100", "Level 1 Floor Plan", "Section 1", "South Elevation"):
        assert f">{text}<" in svg, text
    out = tmp_path / "A01.svg"
    assert call("export_sheet_svg", "A01", str(out))["ok"] and out.read_text(encoding="utf-8") == svg


def test_sheets_work_on_ifc2x3_models(tmp_path):
    """IFC2X3 names the sheet number DocumentId and the drawing link ItemReference, and its references
    have no Description: adding an A1 sheet to the Clinic (IFC2X3) failed outright."""
    from kimbim.testing import _reset_owner, build_model
    path = tmp_path / "x3.ifc"
    try:
        build_model(schema="IFC2X3", walls=2).write(str(path))
        _check_ifc2x3_sheets(path)
    finally:
        _reset_owner()  # the IFC2X3 owner callbacks are global: later IFC4 models must not get them


def _check_ifc2x3_sheets(path):
    assert call("open_model", str(path))["ok"]
    storey = b._model.by_type("IfcBuildingStorey")[0].GlobalId
    assert call("create_plan", storey)["ok"]
    plan = drawing("Level 1 Floor Plan")
    a1 = call("add_sheet", "A1", "Plans")
    assert a1["ok"], a1
    r = call("place_drawing", a1["number"], plan, -1, -1, 100)
    assert r["ok"], r
    assert call("move_placed", a1["number"], plan, 40, 50)["ok"]
    sheet = next(s for s in call("sheets")["sheets"] if s["number"] == a1["number"])
    assert sheet["paper"] == "A1" and sheet["title"] == "Plans"
    assert [(v["drawing"], v["x"], v["y"]) for v in sheet["views"]] == [(plan, 40, 50)]
    assert call("edit_sheet", a1["number"], json.dumps({"number": "B01", "paper": "A3"}))["ok"]
    assert [s["number"] for s in call("sheets")["sheets"]] == ["B01"]
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    # (the test model's own CSG wall bodies break an IFC2X3 rule; only the sheet records matter here)
    assert [x for x in logger.statements if "Document" in str(x.get("instance"))] == []
    leg = call("place_legend", "B01")  # D74: legends use the same IFC2X3 fallback as placed drawings
    assert leg["ok"], leg
    assert call("move_legend", "B01", leg["id"], 200, 100)["ok"]
    assert [(x["x"], x["y"]) for x in next(s for s in call("sheets")["sheets"] if s["number"] == "B01")["legends"]] == [(200, 100)]
    assert 'class="kimbim-legend"' in call("sheet_svg", "B01")["svg"]
    assert call("remove_legend", "B01", leg["id"])["ok"]
    assert call("remove_placed", "B01", plan)["ok"]
    assert call("delete_sheet", "B01")["ok"] and call("sheets")["sheets"] == []


def test_sheet_weights_do_not_scale(house):
    """A pen prints at its weight whatever the scale: the sheet divides weights by its scaling (D73)."""
    from kimbim import settings as s
    number = call("add_sheet", "A1", "Weights")["number"]
    assert call("place_drawing", number, drawing("Level 1 Floor Plan"), -1, -1, 50)["ok"]
    svg = call("sheet_svg", number)["svg"]
    view = svg.split('class="kimbim-view"', 1)[1]
    widths = {float(w) for w in re.findall(r'<g [^>]*class="IfcWall"[^>]*stroke-width="([\d.]+)"', view)}
    assert widths == {0.25}  # 0.50 mm pen / k (k = 100/50 = 2): prints 0.50 mm on paper
    assert 'stroke="#5a3a22"' in svg  # the current purpose (Working)
    assert call("set_sheet_purpose", number, "Permit")["ok"]
    assert 'stroke="#5a3a22"' not in call("sheet_svg", number)["svg"]
    assert call("set_sheet_purpose", number, "")["ok"]
    assert not call("set_sheet_purpose", number, "Nope")["ok"]
    s.load(None)


# ---------------------------------------------------------------- legends (D74)

def _level1_wall():
    import ifcopenshell.util.element as U
    return next(w for w in b._model.by_type("IfcWall") if (U.get_container(w).Name or "") == "Level 1")


def _sheet_of(number):
    return next(s_ for s_ in call("sheets")["sheets"] if s_["number"] == number)


def test_a_legend_is_placed_moved_drawn_and_removed(house):
    wall = _level1_wall()
    assert call("set_status", json.dumps([wall.GlobalId]), "demolish")["ok"]
    number = call("add_sheet", "A3", "Demolition")["number"]
    assert call("place_drawing", number, drawing("Level 1 Floor Plan"), 10, 10, 100)["ok"]
    assert call("set_sheet_purpose", number, "Demolition")["ok"]
    r = call("place_legend", number)
    assert r["ok"], r
    (leg,) = _sheet_of(number)["legends"]
    assert leg["id"] == r["id"] and leg["w"] > 0 and leg["h"] > 0
    assert call("move_legend", number, leg["id"], 300, 200)["ok"]
    assert (_sheet_of(number)["legends"][0]["x"], _sheet_of(number)["legends"][0]["y"]) == (300, 200)
    svg = call("sheet_svg", number)["svg"]
    assert 'class="kimbim-legend" transform="translate(300.000 200.000)"' in svg and "To be demolished" in svg
    assert call("undo")["ok"]  # the move is one step
    assert _sheet_of(number)["legends"][0]["x"] == leg["x"]
    assert call("remove_legend", number, leg["id"])["ok"]
    assert _sheet_of(number)["legends"] == []
    assert not call("remove_legend", number, leg["id"])["ok"]


def test_the_legend_only_lists_what_the_sheet_shows(house):
    # D91: "used" lists only the rules the sheet's drawings use; the default "auto" lists them all.
    assert call("set_project_settings", json.dumps({"legend_mode": "used"}))["ok"]
    number = call("add_sheet", "A3", "Demolition")["number"]  # nothing demolished
    assert call("place_drawing", number, drawing("Level 1 Floor Plan"), 10, 10, 100)["ok"]
    assert call("set_sheet_purpose", number, "Demolition")["ok"]
    assert call("place_legend", number)["ok"]
    svg = call("sheet_svg", number)["svg"]
    assert "To be demolished" not in svg and "Everything is drawn with its element styles" in svg


def test_the_legend_lists_every_rule_when_it_fits(house):
    number = call("add_sheet", "A3", "Demolition")["number"]  # nothing demolished
    assert call("place_drawing", number, drawing("Level 1 Floor Plan"), 10, 10, 100)["ok"]
    assert call("set_sheet_purpose", number, "Demolition")["ok"]
    assert call("place_legend", number)["ok"]
    svg = call("sheet_svg", number)["svg"]  # the default "auto": the full legend fits on an A3
    assert "To be demolished" in svg and "Temporary" in svg and "Auxiliary" in svg


def test_a_sheet_text_can_be_placed_moved_edited_and_removed(house):
    number = call("add_sheet", "A3", "Working")["number"]
    r = call("place_sheet_symbol", number, "text", json.dumps({"text": "Hello", "x": 20, "y": 30}))
    assert r["ok"], r
    (sym,) = _sheet_of(number)["symbols"]
    assert sym["kind"] == "text" and sym["text"] == "Hello" and (sym["x"], sym["y"]) == (20, 30)
    assert "Hello" in call("sheet_svg", number)["svg"]
    assert call("set_sheet_symbol", number, sym["id"], json.dumps({"text": "Bye", "x": 40}))["ok"]
    svg = call("sheet_svg", number)["svg"]
    assert "Bye" in svg and "Hello" not in svg  # D91: sheet texts are editable
    assert call("move_sheet_symbol", number, sym["id"], 10, 10)["ok"]
    assert _sheet_of(number)["symbols"][0]["x"] == 10
    assert call("remove_sheet_symbol", number, sym["id"])["ok"]
    assert _sheet_of(number)["symbols"] == []
    assert not call("place_sheet_symbol", number, "text", json.dumps({"text": "  "}))["ok"]


def test_legends_are_not_drawings(house):
    number = call("add_sheet", "A3", "L")["number"]
    assert call("place_legend", number)["ok"]
    sheet = _sheet_of(number)
    assert sheet["views"] == [] and len(sheet["legends"]) == 1


def test_the_title_block_is_moved_and_its_fields_edited(house):
    number = call("add_sheet", "A3", "Plans")["number"]
    tb = _sheet_of(number)["title_block"]
    assert (tb["w"], tb["h"]) == (180, 50)
    assert (tb["x"], tb["y"]) == (420 - 10 - 180, 297 - 10 - 50)
    assert tb["fields"]["title"] == "Plans" and tb["fields"]["sheet_number"] == number
    assert call("move_title_block", number, 30, 40)["ok"]
    assert (_sheet_of(number)["title_block"]["x"], _sheet_of(number)["title_block"]["y"]) == (30, 40)
    fields = {"project": "Casa Lecot", "project_number": "2026-014", "client": "Familia Lecot",
              "title": "Planta baja", "date": "2026-10-20", "issued": "Estudio"}
    assert call("set_title_block", number, json.dumps({"fields": fields}))["ok"]
    svg = call("sheet_svg", number)["svg"]
    for key, value in fields.items():
        shown = f"Client: {value}" if key == "client" else value  # the client keeps its label
        assert f">{shown}<" in svg, value
    assert 'class="kimbim-title-block"' in svg
    # Saved with the sheet, not with the project info.
    assert "Casa Lecot" not in json.dumps(call("project_info"))
    assert call("undo")["ok"]
    assert "Planta baja" not in call("sheet_svg", number)["svg"]
    # A field equal to the derived default is not an override, so project info changes still show.
    assert call("set_title_block", number, json.dumps({"fields": {"title": "Plans"}}))["ok"]
    assert call("set_title_block", number, json.dumps({"fields": {"title": ""}}))["ok"]
    assert ">Plans<" not in call("sheet_svg", number)["svg"]


def test_a_title_block_never_overlaps_a_drawing_placed_on_a_free_spot(house):
    number = call("add_sheet", "A3", "Full")["number"]
    assert call("move_title_block", number, 0, 0)["ok"]
    spot = call("place_drawing", number, drawing("Level 1 Floor Plan"), -1, -1, 100)
    assert spot["ok"], spot
    (view,) = _sheet_of(number)["views"]
    tb = _sheet_of(number)["title_block"]
    assert not (view["x"] < tb["x"] + tb["w"] and tb["x"] < view["x"] + view["w"]
                and view["y"] < tb["y"] + tb["h"] and tb["y"] < view["y"] + view["h"])


# ---------------------------------------------------------------- schedules and lists on sheets

def _sheet_entity(number):
    sheet = Sh._sheet(number)
    assert sheet is not None
    return sheet


def _schedule_group(svg):
    m = re.search(r'<g class="kimbim-schedule".*?</g>', svg, re.S)
    return m.group(0) if m else ""


def _list_group(svg, kind):
    m = re.search(rf'<g class="kimbim-list" data-list="{kind}".*?</g>', svg, re.S)
    return m.group(0) if m else ""


def test_a_schedule_is_placed_rendered_persisted_and_removed(house):
    number = call("add_sheet", "A3", "Schedules")["number"]
    r = json.loads(Sh.place_schedule(number, "doors", 20, 20, 220))
    assert r["ok"], r
    assert r["index"] == 0
    svg = call("sheet_svg", number)["svg"]
    group = _schedule_group(svg)
    assert group, svg
    assert ">Doors<" in group              # the scheme's name
    assert "Width (m)" in group            # a header with its unit
    assert "Level 1" in group              # a cell value
    assert "font-weight=\"bold\"" in group  # header row bold
    # The placement lives in the sheet's own JSON (Description), versioned with the sheet.
    stored = json.loads(_sheet_entity(number).Description)
    assert stored["schedules"] == [{"scheme": "doors", "x": 20.0, "y": 20.0, "width": 220.0, "merge": False}]
    listed = json.loads(Sh.sheet_schedules(number))
    assert listed["ok"] and listed["schedules"][0]["scheme"] == "doors"
    assert listed["schedules"][0]["name"] == "Doors" and listed["schedules"][0]["index"] == 0
    # Removing it is undoable and the table leaves the composed SVG.
    assert json.loads(Sh.remove_schedule(number, 0))["ok"]
    assert "kimbim-schedule" not in call("sheet_svg", number)["svg"]
    assert json.loads(Sh.sheet_schedules(number))["schedules"] == []
    assert call("undo")["ok"]
    assert "kimbim-schedule" in call("sheet_svg", number)["svg"]
    assert json.loads(Sh.remove_schedule(number, 0))["ok"]


def test_a_schedule_placed_without_a_position_clears_the_drawings_and_title_block(house):
    number = call("add_sheet", "A3", "Auto")["number"]
    assert call("place_drawing", number, drawing("Level 1 Floor Plan"), 15, 15, 100)["ok"]
    r = json.loads(Sh.place_schedule(number, "doors", -1, -1, 120, "true"))
    assert r["ok"], r
    (entry,) = json.loads(Sh.sheet_schedules(number))["schedules"]
    assert entry["merge"] is True and entry["x"] >= 10 and entry["y"] >= 10
    (view,) = _sheet_of(number)["views"]
    tb = _sheet_of(number)["title_block"]
    boxes = [(entry["x"], entry["y"], entry["width"], entry["height"]),
             (view["x"], view["y"], view["w"], view["h"]), (tb["x"], tb["y"], tb["w"], tb["h"])]
    for i, a in enumerate(boxes):
        for b_ in boxes[i + 1:]:
            assert not (a[0] < b_[0] + b_[2] and b_[0] < a[0] + a[2]
                        and a[1] < b_[1] + b_[3] and b_[1] < a[1] + a[3]), (a, b_)


def test_drawing_and_sheet_lists_are_placed_rendered_and_removed(house):
    number = call("add_sheet", "A3", "Lists")["number"]
    plan = drawing("Level 1 Floor Plan")
    assert call("place_drawing", number, plan, 10, 10, 100)["ok"]
    r = json.loads(Sh.place_drawing_list(number, 20, 200, 150))
    assert r["ok"] and r["index"] == 0, r
    assert json.loads(Sh.place_sheet_list(number, 20, 240, 150))["ok"]
    svg = call("sheet_svg", number)["svg"]
    drawings = _list_group(svg, "drawings")
    assert "Drawing list" in drawings and "Level 1 Floor Plan" in drawings
    assert number in drawings and "1:100" in drawings  # where it is placed and at what scale
    sheets = _list_group(svg, "sheets")
    assert "Sheet list" in sheets and number in sheets and "Lists" in sheets and "A3" in sheets
    # Stored under "lists" in the sheet data and returned for the UI.
    stored = json.loads(_sheet_entity(number).Description)["lists"]
    assert [x["kind"] for x in stored] == ["drawings", "sheets"]
    assert [x["index"] for x in json.loads(Sh.sheet_schedules(number))["lists"]] == [0, 1]
    # Removing the drawing list leaves the sheet list alone.
    assert json.loads(Sh.remove_list(number, 0))["ok"]
    svg = call("sheet_svg", number)["svg"]
    assert 'data-list="drawings"' not in svg and 'data-list="sheets"' in svg
    assert json.loads(Sh.remove_list(number, 0))["ok"]
    assert 'data-list="sheets"' not in call("sheet_svg", number)["svg"]


def test_an_unknown_schedule_sheet_or_index_fails_cleanly(house):
    number = call("add_sheet", "A3", "Bad")["number"]
    r = json.loads(Sh.place_schedule(number, "nope"))
    assert not r["ok"] and "unknown schedule" in r["error"]
    assert not json.loads(Sh.place_schedule("Z99", "walls"))["ok"]
    assert not json.loads(Sh.place_drawing_list("Z99"))["ok"]
    assert not json.loads(Sh.place_sheet_list("Z99"))["ok"]
    assert not json.loads(Sh.remove_schedule(number, 0))["ok"]
    assert not json.loads(Sh.remove_list(number, 0))["ok"]
    assert not json.loads(Sh.sheet_schedules("Z99"))["ok"]
    assert not json.loads(Sh.place_schedule(number, "walls", 20, 20, 0))["ok"]


def test_a_formatted_schedule_renders_its_styles(house):
    number = call("add_sheet", "A3", "Styled")["number"]
    scheme = {"name": "Styled doors", "classes": ["IfcDoor"],
              "fields": [{"source": "info", "name": "level"}, {"source": "quantity", "name": "area"}],
              "group_by": ["info:level"],
              "grouping": {"headers": True, "footers": True, "totals": True},
              "formatting": [{"field": {"source": "quantity", "name": "area"}, "rules": [
                  {"op": "gt", "value": 1.5, "style": {"fill": "#ffe5e5", "text": "#990000", "bold": True}}]}]}
    r = json.loads(Sh.place_schedule(number, scheme, 20, 20, 220, "true"))
    assert r["ok"], r
    group = _schedule_group(call("sheet_svg", number)["svg"])
    assert group
    assert 'fill="#ffe5e5"' in group      # the data cells' fill
    assert 'fill="#990000"' in group      # the data cells' text
    assert group.count("font-weight=\"bold\"") >= 3  # header row, group headers/footers, styled data
    assert "Level 1" in group and "Level 2" in group


def test_a_schedule_that_cannot_be_computed_fails_the_sheet(house):
    number = call("add_sheet", "A3", "Broken")["number"]
    scheme = {"name": "Temp", "classes": ["IfcWall"],
              "fields": [{"source": "quantity", "name": "length"}]}
    assert call("save_schedule_scheme", json.dumps(scheme))["ok"]
    assert json.loads(Sh.place_schedule(number, "temp", 20, 20, 150))["ok"]
    assert call("sheet_svg", number)["ok"]
    assert call("delete_schedule_scheme", "temp")["ok"]
    r = call("sheet_svg", number)
    assert not r["ok"] and "schedule" in r["error"].lower()
    assert json.loads(Sh.remove_schedule(number, 0))["ok"]
    assert call("sheet_svg", number)["ok"]

def test_a_schedule_can_be_moved_on_the_sheet(house):
    number = call("add_sheet", "A3", "Move")["number"]
    assert json.loads(Sh.place_schedule(number, "doors", 20, 20, 180))["ok"]
    moved = json.loads(Sh.move_schedule(number, 0, 40, 55))
    assert moved["ok"], moved
    entry = json.loads(Sh.sheet_schedules(number))["schedules"][0]
    assert (entry["x"], entry["y"]) == (40.0, 55.0)
    assert call("undo")["ok"]
    entry = json.loads(Sh.sheet_schedules(number))["schedules"][0]
    assert (entry["x"], entry["y"]) == (20.0, 20.0)
    assert not json.loads(Sh.move_schedule(number, 5, 0, 0))["ok"]


# ---------------------------------------------------------------- title block templates (master layouts)

def test_a_title_block_template_is_saved_applied_replaced_and_deleted(house):
    from kimbim import settings as S

    assert json.loads(S.set_project_settings(json.dumps({"title_block_templates": {}})))["ok"]
    source = call("add_sheet", "A1", "Master")["number"]
    target = call("add_sheet", "A3", "Plans")["number"]
    assert call("move_title_block", source, 25, 30)["ok"]
    fields = {"project": "Casa Lecot", "client": "Familia Lecot", "issued": "Estudio"}
    assert call("set_title_block", source, json.dumps({"fields": fields}))["ok"]

    saved = json.loads(Sh.save_title_block_template("House master", source))
    assert saved["ok"], saved
    template = saved["template"]
    assert template["id"] == "house-master" and template["name"] == "House master"
    assert template["paper"] == "A1" and (template["x"], template["y"]) == (25, 30)
    assert template["fields"] == fields  # only the sheet's overrides, never the derived defaults
    assert [t["id"] for t in json.loads(Sh.title_block_templates())["templates"]] == ["house-master"]
    # It lives in the project settings, so it travels with the project and its versions.
    assert S.current()["title_block_templates"]["house-master"]["paper"] == "A1"

    # Applying it puts the position, the fields and the paper size on another sheet, in one undo step.
    applied = json.loads(Sh.apply_title_block_template(target, "house-master"))
    assert applied["ok"], applied
    assert (applied["title_block"]["x"], applied["title_block"]["y"]) == (25, 30)
    assert {k: applied["title_block"]["fields"][k] for k in fields} == fields  # the listing shows them
    sheet = _sheet_of(target)
    assert sheet["paper"] == "A1" and sheet["title_block"]["fields"]["client"] == "Familia Lecot"
    assert call("undo")["ok"]
    back = _sheet_of(target)
    assert back["paper"] == "A3"
    assert (back["title_block"]["x"], back["title_block"]["y"]) == (420 - 10 - 180, 297 - 10 - 50)
    assert back["title_block"]["fields"]["client"] != "Familia Lecot"

    # Saving a name that exists replaces that template, keeping its id; {"paper": false} leaves the paper out.
    assert call("move_title_block", source, 40, 50)["ok"]
    again = json.loads(Sh.save_title_block_template("House master", source, json.dumps({"paper": False})))
    assert again["ok"], again
    assert again["template"]["id"] == "house-master"
    assert (again["template"]["x"], again["template"]["y"]) == (40, 50)
    assert again["template"]["paper"] == ""
    assert len(json.loads(Sh.title_block_templates())["templates"]) == 1
    applied = json.loads(Sh.apply_title_block_template(target, "house-master", json.dumps({"paper": False})))
    assert applied["ok"] and _sheet_of(target)["paper"] == "A3"  # the sheet keeps its paper
    assert (_sheet_of(target)["title_block"]["x"], _sheet_of(target)["title_block"]["y"]) == (40, 50)

    # Rename keeps the id (menus and sheets keep referring to it); delete removes it.
    renamed = json.loads(Sh.rename_title_block_template("house-master", "Casa master"))
    assert renamed["ok"], renamed
    assert renamed["template"]["id"] == "house-master" and renamed["template"]["name"] == "Casa master"
    assert [t["name"] for t in json.loads(Sh.title_block_templates())["templates"]] == ["Casa master"]
    assert json.loads(Sh.delete_title_block_template("house-master"))["ok"]
    assert json.loads(Sh.title_block_templates())["templates"] == []
    assert not json.loads(Sh.delete_title_block_template("house-master"))["ok"]


def test_title_block_templates_fail_cleanly(house):
    number = call("add_sheet", "A3", "Bad")["number"]
    assert not json.loads(Sh.save_title_block_template("", number))["ok"]
    assert not json.loads(Sh.save_title_block_template("Master", "Z99"))["ok"]
    assert not json.loads(Sh.save_title_block_template("Master", number, "{nope"))["ok"]
    assert not json.loads(Sh.apply_title_block_template(number, "nope"))["ok"]
    assert not json.loads(Sh.apply_title_block_template("Z99", "nope"))["ok"]
    assert not json.loads(Sh.apply_title_block_template(number, "nope", "{nope"))["ok"]
    assert not json.loads(Sh.rename_title_block_template("nope", "Master"))["ok"]
    assert not json.loads(Sh.rename_title_block_template("nope", ""))["ok"]


def test_revision_schedule_lists_revisions_and_their_sheets(house):
    number = call("add_sheet", "A3", "Revised")["number"]
    assert call("save_revision", "A", "2026-11-01", "Planning issue")["ok"]
    assert call("save_revision", "B", "2026-11-09", "Client comments")["ok"]
    assert call("set_sheet_revision", number, "B")["ok"]
    assert json.loads(Sh.place_revision_list(number, 20, 200, 150))["ok"]
    svg = call("sheet_svg", number)["svg"]
    table = _list_group(svg, "revisions")
    assert "Revision schedule" in table and "Planning issue" in table and "Client comments" in table
    assert number in table  # sheet B is on


def test_iso_and_us_papers(house):
    papers = {p["name"]: p for p in call("papers")["papers"]}
    assert {"A0", "A1", "A2", "A3", "A4", "ANSI B", "ANSI D", "ARCH D", "ARCH E1", "ARCH E"} <= set(papers)
    assert papers["ARCH D"]["width"] == 914.4 and papers["ARCH D"]["height"] == 609.6  # 36 x 24 in
    number = call("add_sheet", "ARCH D", "US sheet")["number"]
    sheet = next(s for s in call("sheets")["sheets"] if s["number"] == number)
    assert sheet["width"] == 914.4 and sheet["height"] == 609.6
    assert call("sheet_svg", number)["ok"]
