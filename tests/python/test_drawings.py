# SPDX-License-Identifier: GPL-3.0-or-later
"""Slice 14 (M4): sections and elevations (D60 drawing definitions, D61 Archicad conventions)."""
import json
import math
import re
import sys
from pathlib import Path

import ifcopenshell.api.root
import ifcopenshell.util.element
import ifcopenshell.validate
import pytest

from kimbim import app_bridge as b
from kimbim import sheets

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
    return call("storeys")["storeys"][0]["guid"]


def drawings():
    return {d["name"]: d for d in call("drawings")["drawings"]}


def sections():
    return {n: d for n, d in drawings().items() if d["kind"] == "section"}


def drawing(guid):
    return next((d for d in call("drawings")["drawings"] if d["guid"] == guid), None)


def new_sections(before):
    return {n for n in sections() if n not in before}


def test_new_project_has_the_four_template_elevations():
    assert call("new_project", "Casa")["ok"]
    listed = {n: d for n, d in drawings().items() if d["kind"] == "elevation"}
    assert sorted(listed) == ["East Elevation", "North Elevation", "South Elevation", "West Elevation"]
    assert all(d["kind"] == "elevation" and d["auto"] and d["depth"] is None for d in listed.values())
    assert drawings()["Level 1 Floor Plan"]["kind"] == "plan"  # Archicad: every story has a floor plan
    assert call("state")["dirty"] is False and call("state")["can_undo"] is False  # part of the new project


def test_opening_a_file_adds_no_drawings(tmp_path):
    assert call("new_project", "Casa")["ok"]
    for d in call("drawings")["drawings"]:
        assert call("delete_drawing", d["guid"])["ok"]
    assert call("save", str(tmp_path / "plain.ifc"))["ok"]
    assert call("open_model", str(tmp_path / "plain.ifc"))["ok"]
    assert call("drawings")["drawings"] == []


def test_model_view_options_and_drawing_scale():
    assert call("new_project", "Casa")["ok"]
    plan = next(d for d in call("drawings")["drawings"] if d["kind"] == "plan")
    assert call("set_drawing_scale", plan["guid"], 200)["ok"]
    updated = drawing(plan["guid"])
    assert updated["scale"] == 200
    assert ifcopenshell.util.element.get_pset(b._model.by_guid(plan["guid"]), "KIMBIM_Drawing")["Scale"] == 200
    assert call("set_drawing_scale", plan["guid"], 0)["ok"] is False
    assert call("set_drawing_scale", plan["guid"], 5000)["ok"] is False

    furniture = ifcopenshell.api.root.create_entity(b._model, ifc_class="IfcFurniture", name="Chair")
    assert call("set_project_settings", json.dumps({"model_view_options": {
        "coarse_from": 200, "coarse_hidden_classes": ["IfcFurniture"]}}))["ok"]
    from kimbim import drawings as DR

    assert DR.hidden_by_scale(100) == set()
    assert furniture.GlobalId in DR.hidden_by_scale(200)
    assert call("set_project_settings", json.dumps({"model_view_options": {
        "coarse_from": 0}}))["ok"] is False
    assert call("set_project_settings", json.dumps({"model_view_options": {
        "coarse_hidden_classes": "IfcFurniture"}}))["ok"] is False

    # The base SVG leaves the hidden element out of both the cut and the projection.
    g = {"bounds": [0, 0, 1, 1], "cut": [{"guid": furniture.GlobalId,
         "loops": [[(0, 0), (1, 0), (1, 1)]]}], "proj": [{"guid": "other",
         "loops": [[(0, 0), (1, 0), (1, 1)]]}]}
    svg = DR._plan_base_svg(g, 200, {furniture.GlobalId})
    assert furniture.GlobalId not in svg and 'ifc:guid="other"' in svg


def test_a_drawing_can_be_cropped_to_a_paper_rectangle():
    """D190: a hand crop replaces the automatic tight fit; clearing it restores the whole drawing."""
    assert call("new_project", "Casa")["ok"]
    plan = drawings()["Level 1 Floor Plan"]
    assert plan["crop"] is None
    assert call("set_drawing_crop", plan["guid"], 10, 20, 210, 120)["ok"]
    updated = drawing(plan["guid"])
    assert updated["crop"] == pytest.approx([10.0, 20.0, 210.0, 120.0])
    pset = ifcopenshell.util.element.get_pset(b._model.by_guid(plan["guid"]), "KIMBIM_Drawing")
    assert pset["Crop"] == "[10.0,20.0,210.0,120.0]"

    geom = {"cut": [{"guid": plan["guid"], "loops": [[[0, 0], [4, 0], [4, 3], [0, 3]]]}],
            "proj": [{"guid": plan["guid"], "loops": [[[5, 0], [7, 0], [7, 2], [5, 2]]]}],
            "bounds": [0, 0, 7, 3]}
    r = call("generate_plan_drawing", plan["guid"], json.dumps(geom))
    assert r["ok"], r
    assert 'viewBox="10.000 20.000 200.000 100.000"' in r["svg"]
    assert 'width="200.00mm" height="100.00mm"' in r["svg"]

    # out-of-order corners are normalised; a degenerate rectangle is refused
    assert call("set_drawing_crop", plan["guid"], 210, 120, 10, 20)["ok"]
    assert drawing(plan["guid"])["crop"] == pytest.approx([10.0, 20.0, 210.0, 120.0])
    assert call("set_drawing_crop", plan["guid"], 10, 10, 10, 20)["ok"] is False

    assert call("set_drawing_crop", plan["guid"], 0, 0, 0, 0)["ok"]
    assert drawing(plan["guid"])["crop"] is None
    r = call("generate_plan_drawing", plan["guid"], json.dumps(geom))
    assert r["ok"] and 'viewBox="10.000 20.000' not in r["svg"]


def test_a_3d_document_stores_its_direction_and_up():
    assert call("new_project", "Casa")["ok"]
    r = call("create_3d", json.dumps([1, -1, -1]), json.dumps([0, 0, 1]), "Axonometric")
    assert r["ok"], r
    d = drawing(r["guid"])
    assert d is not None, d
    assert d["kind"] == "3d" and d["name"] == "Axonometric"
    assert d["direction"] == pytest.approx([1 / math.sqrt(3), -1 / math.sqrt(3), -1 / math.sqrt(3)])
    assert d["up"] == pytest.approx([0.0, 0.0, 1.0])
    assert call("state")["can_undo"]
    entity = b._model.by_guid(r["guid"])
    data = ifcopenshell.util.element.get_pset(entity, "KIMBIM_Drawing")
    assert data["Kind"] == "3d" and json.loads(data["Direction"]) and json.loads(data["Up"])
    assert call("create_3d", json.dumps([0, 0, 0]), json.dumps([0, 0, 1]))["ok"] is False
    assert call("create_3d", json.dumps([0, 0, 1]), json.dumps([0, 0, 2]))["ok"] is False


def test_section_from_two_points_and_a_look_side(house):
    before = set(sections())  # the house already has its M4 section
    r = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)  # look north, infinite depth
    assert r["ok"], r
    d = drawing(r["guid"])
    assert d["guid"] == r["guid"] and d["kind"] == "section" and d["depth"] is None and d["stale"]
    assert call("state")["can_undo"]
    entity = b._model.by_guid(r["guid"])
    assert entity.is_a("IfcAnnotation") and entity.ObjectType == "DRAWING"
    assert entity.Representation.Representations[0].Items[0].TreeRootExpression.is_a("IfcBlock")
    assert r["guid"] not in [a["guid"] for a in call("annotations", house)["annotations"]]  # not a plan annotation
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, logger, express_rules=True)
    assert logger.statements == []
    assert call("undo")["ok"] and new_sections(before) == set()


def test_section_shows_cut_walls_and_slabs_filled_and_the_rest_in_projection(house):
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)["guid"]
    r = call("generate_drawing", guid, "")
    assert r["ok"], r
    svg = r["svg"]
    assert 'class="section"' in svg
    cut = re.findall(r'class="(IfcWall|IfcSlab)"', svg)
    assert "IfcWall" in cut and "IfcSlab" in cut
    assert 'class="projection' in svg
    assert "IfcOpeningElement" not in svg  # openings are voids, not cut fill
    w, h = (float(v) for v in re.search(r'width="([\d.]+)mm" height="([\d.]+)mm"', svg).groups())
    assert 100 < w < 175 and 60 < h < 110  # 1:100, cropped to the 10 m x ~7 m house section and its level marks beside it
    assert not drawing(guid)["stale"]
    again = call("generate_drawing", guid, "")
    assert again["cached"] and again["svg"] == svg


def test_editing_a_wall_makes_drawings_stale_and_regenerating_shows_it(house):
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)["guid"]
    before = call("generate_drawing", guid, "")["svg"]
    wall = next(w for w in b._model.by_type("IfcWall") if abs(_x(w) - 10.0) < 1e-6)  # the east wall
    assert call("move_elements", json.dumps([wall.GlobalId]), 1.0, 0.0, 0.0)["ok"]
    assert drawing(guid)["stale"]
    after = call("generate_drawing", guid, "")
    assert not after["cached"] and after["svg"] != before
    assert call("undo")["ok"]
    assert call("generate_drawing", guid, "")["svg"] == before  # back to the cached state


def _x(e):
    return e.ObjectPlacement.RelativePlacement.Location.Coordinates[0] / 1000.0


def test_template_elevations_follow_the_model_and_show_the_facade():
    assert call("new_project", "Casa")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    ext = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    assert call("create_wall", l1, ext, 20, 20, 30, 20, 3.0, "", "")["ok"]  # far from the template markers
    south = drawings()["South Elevation"]
    r = call("generate_drawing", south["guid"], "")
    assert r["ok"], r
    projection = r["svg"].split('class="projection IfcWall"', 1)[1]  # D73: projection grouped per element
    assert projection.count("<path") >= 1  # the wall's face
    w = float(re.search(r'width="([\d.]+)mm"', r["svg"]).group(1))
    assert 95 < w < 160  # the 10 m wall at 1:100, cropped, with the level marks beside it (D426)


def test_depth_and_delete(house):
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, 0.5)["guid"]
    assert drawing(guid)["depth"] == 0.5
    assert call("set_drawing_depth", guid, -1)["ok"] and drawing(guid)["depth"] is None
    assert call("rename_drawing", guid, "A-A")["ok"] and "A-A" in drawings()
    n = len(b._model.by_type("IfcShapeRepresentation"))
    psets = len([p for p in b._model.by_type("IfcPropertySet") if p.Name in ("KIMBIM_Drawing", "EPset_Drawing")])
    assert call("delete_drawing", guid)["ok"] and drawing(guid) is None
    assert len(b._model.by_type("IfcShapeRepresentation")) == n - 1
    assert len([p for p in b._model.by_type("IfcPropertySet") if p.Name in ("KIMBIM_Drawing", "EPset_Drawing")]) == psets - 2
    assert call("undo")["ok"] and "A-A" in drawings()


def test_bad_section_input_is_refused(house):
    assert not call("create_section", 1, 1, 1, 1, 2, 2, -1)["ok"]  # zero length
    assert not call("create_section", 0, 0, 1, 0, "x", 1, -1)["ok"]
    assert not call("generate_drawing", "nope", "")["ok"]


def test_drawings_are_not_meshed_in_3d():
    assert call("new_project", "Casa")["ok"]
    guids = [d["guid"] for d in call("drawings")["drawings"]]
    assert b.mesh_elements(json.dumps(guids)) is None


def test_moving_or_rotating_a_marker_moves_the_drawing_and_keeps_it_there(house):
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)["guid"]
    assert call("move_elements", json.dumps([guid]), 0.0, -2.0, 0.0)["ok"]
    d = drawing(guid)
    assert d["points"] == [[-1.0, 2.5], [11.0, 2.5]] and d["look"][1] > 2.5  # still looks north
    assert call("generate_drawing", guid, "")["ok"]  # refitting the infinite range keeps the move
    assert drawing(guid)["points"] == [[-1.0, 2.5], [11.0, 2.5]]
    assert call("rotate_elements", json.dumps([guid]), 5.0, 2.5, math.pi / 2)["ok"]
    d = drawing(guid)
    assert [[round(c, 6) for c in p] for p in d["points"]] == [[5.0, -3.5], [5.0, 8.5]] and d["look"][0] < 5.0


def test_a_moved_template_elevation_stays_where_it_was_put():
    assert call("new_project", "Casa")["ok"]
    south = drawings()["South Elevation"]
    assert call("move_elements", json.dumps([south["guid"]]), 0.0, -5.0, 0.0)["ok"]
    moved = drawings()["South Elevation"]
    assert not moved["auto"]
    assert call("generate_drawing", south["guid"], "")["ok"]
    assert drawings()["South Elevation"]["points"] == moved["points"]


def test_create_elevations_adds_the_missing_ones_to_an_opened_file(tmp_path):
    assert call("new_project", "Casa")["ok"]
    south = drawings()["South Elevation"]["guid"]
    assert call("delete_drawing", south)["ok"]
    r = call("create_elevations")
    assert r["ok"] and r["created"] == 1
    assert sorted(n for n in drawings() if "Elevation" in n) == ["East Elevation", "North Elevation", "South Elevation", "West Elevation"]
    assert call("create_elevations")["created"] == 0  # nothing missing
    assert call("undo")["ok"] and "South Elevation" not in drawings()  # one step; the no-op made none



# ---------------------------------------------------------------- D110: bent, curved and oblique markers

def test_a_bent_section_keeps_its_path_and_moves_with_it(house):
    r = call("create_drawing_path", "section", json.dumps([[0.0, 4.5], [6.0, 4.5], [6.0, 8.0]]),
             json.dumps([0.0, 0.0]), 4.0, 8.0, -1)
    assert r["ok"], r
    d = drawing(r["guid"])
    assert d["kind"] == "section" and d["points"] == [[0.0, 4.5], [6.0, 4.5], [6.0, 8.0]]
    assert d["bulges"] == [0.0, 0.0]
    assert d["tilt"] == 0.0
    # The path lives in the drawing's own frame: moving and rotating carry every vertex.
    assert call("move_elements", json.dumps([r["guid"]]), 1.0, 2.0, 0.0)["ok"]
    assert drawing(r["guid"])["points"] == [[1.0, 6.5], [7.0, 6.5], [7.0, 10.0]]
    assert call("rotate_elements", json.dumps([r["guid"]]), 0.0, 0.0, math.pi / 2)["ok"]
    pts = drawing(r["guid"])["points"]
    assert [[round(c, 6) for c in p] for p in pts] == [[-6.5, 1.0], [-6.5, 7.0], [-10.0, 7.0]]


def test_a_curved_section_stores_its_bulge(house):
    # Start, end, and a point on the arc 1 m from the 8 m chord: bulge = 2 * 1 / 8 = 0.25.
    r = call("create_drawing_path", "section", json.dumps([[0.0, 4.5], [8.0, 4.5]]),
             json.dumps([0.25]), 4.0, 8.0, -1)
    assert r["ok"], r
    d = drawing(r["guid"])
    assert d["points"] == [[0.0, 4.5], [8.0, 4.5]] and d["bulges"] == [0.25]
    # A path edit keeps the arcs it is given, and refuses a degenerate one.
    assert call("set_drawing_path", r["guid"], json.dumps([[0.0, 4.5], [6.0, 4.5], [6.0, 8.0]]),
                json.dumps([0.5, 0.0]))["ok"]
    d = drawing(r["guid"])
    assert d["points"] == [[0.0, 4.5], [6.0, 4.5], [6.0, 8.0]] and d["bulges"] == [0.5, 0.0]
    assert not call("set_drawing_path", r["guid"], json.dumps([[0.0, 4.5], [0.0, 4.5]]), "[]")["ok"]


def test_an_oblique_section_tilts_about_its_line(house):
    guid = call("create_section", 0.0, 4.5, 10.0, 4.5, 5.0, 8.0, -1)["guid"]
    assert drawing(guid)["tilt"] == 0.0
    assert call("set_drawing_tilt", guid, 25)["ok"]
    assert drawing(guid)["tilt"] == 25.0
    assert call("set_drawing_base", guid, 1.4)["ok"]
    from kimbim import drawgen
    m, (_w, _h, _d) = drawgen.camera(drawing(guid)["points"], drawing(guid)["look"],
                                     drawgen.EMPTY_BOUNDS, None, 25.0)
    # The camera looks square at the tilted plane: its Z has the plane's tilt.
    assert abs(-m[2, 2] - math.sin(math.radians(25))) < 1e-6
    assert not call("set_drawing_tilt", guid, 89)["ok"]  # a section cannot collapse to horizontal
    assert not call("set_drawing_tilt", guid, "steep")["ok"]


def test_properties_show_the_section_group(house):
    guid = call("create_section", 0.0, 4.5, 10.0, 4.5, 5.0, 8.0, -1)["guid"]
    assert call("set_drawing_tilt", guid, 10)["ok"]
    props = call("properties_multi", json.dumps([guid]))["psets"]["Section"]
    assert props["Tilt (°)"]["value"] == 10.0 and props["Tilt (°)"]["editable"]
    assert props["Base (m)"]["editable"] and props["Depth (m)"]["editable"]
    assert props["Vertices"]["value"] == 2 and not props["Vertices"]["editable"]
    assert props["Shape"]["value"] == "Straight"


def test_a_folded_view_is_laid_out_strip_by_strip(house):
    """The app sends strips (one camera per segment); the SVG places their geometry side by side,
    keeps the cut's per-strip world mapping, and crops to the result."""
    guid = call("create_drawing_path", "section", json.dumps([[0.0, 4.5], [6.0, 4.5], [6.0, 8.0]]),
                json.dumps([0.0, 0.0]), 4.0, 8.0, -1)["guid"]
    identity = [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1]
    geom = {"proj": [{"guid": guid, "lines": [[0, 0, 2, 0], [5, 0, 8, 0]]}],
            "cut": [{"guid": guid, "loops": [[[0, 0], [1, 0], [1, 1], [0, 1]]], "strip": 1}],
            "view": identity,
            "strips": [{"view": identity, "x": 2.5}, {"view": identity, "x": 8.5}]}
    r = call("generate_view_drawing", guid, json.dumps(geom))
    assert r["ok"], r
    assert r["svg"].count("<path") >= 2 and 'ifc:guid="' + guid + '"' in r["svg"]
    assert 'class="section"' in r["svg"] and "ifc:matrix3" in r["svg"]



def test_every_level_gets_a_floor_plan_and_an_opened_file_can_add_them(tmp_path):
    assert call("new_project", "Casa")["ok"]
    assert call("add_storey", "Level 2", 3.0)["ok"]
    plans = [d["name"] for d in call("drawings")["drawings"] if d["kind"] == "plan"]
    assert plans == ["Level 1 Floor Plan", "Level 2 Floor Plan"]  # ordered by height, listed first
    assert call("undo")["ok"]
    assert [d["name"] for d in call("drawings")["drawings"] if d["kind"] == "plan"] == ["Level 1 Floor Plan"]
    for d in call("drawings")["drawings"]:
        assert call("delete_drawing", d["guid"])["ok"]
    assert call("create_drawings")["created"] == 5  # the plan and the four elevations
    assert call("create_drawings")["created"] == 0


def test_house_floor_plan_reads_like_a_permit_plan(house):
    assert call("create_drawings")["ok"]
    plan = drawings()["Level 1 Floor Plan"]
    r = call("generate_drawing", plan["guid"], "")
    assert r["ok"], r
    svg = r["svg"]
    assert 'class="IfcWall"' in svg and 'class="section"' in svg  # walls cut (poché)
    assert svg.count('class="swing"') >= 1  # the front door swings
    overlay = svg.split('class="kimbim-overlay"', 1)[1]
    assert ">Living room</text>" in overlay  # the plan's text label
    assert ">10.00</text>" in overlay  # the dimension, measured
    assert ">South Elevation</text>" in overlay and ">North Elevation</text>" in overlay  # markers
    upper = call("generate_drawing", drawings()["Level 2 Floor Plan"]["guid"], "")["svg"]
    assert ">Living room</text>" not in upper  # annotations belong to their level


def test_drawings_are_styled_by_the_purpose(house):
    from kimbim import settings as s
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)["guid"]
    working = call("generate_drawing", guid, "")["svg"]
    assert 'stroke="#5a3a22"' in working  # Working: walls cut, dark brown
    assert call("set_purpose", "Permit")["ok"]
    permit = call("generate_drawing", guid, "")["svg"]
    assert 'stroke="#5a3a22"' not in permit and 'stroke="#000000"' in permit
    assert call("set_purpose", "Working")["ok"]
    s.load(None)


def test_hidden_kinds_are_left_out_of_drawings(house):
    from kimbim import settings as s
    guid = call("create_section", -1.0, 4.5, 11.0, 4.5, 5.0, 8.0, -1)["guid"]
    assert "IfcWall" in call("generate_drawing", guid, "")["svg"]
    vis = {**call("graphics_tables")["tables"]["visibility_sets"], "No walls": {"hidden_kinds": ["walls"], "rules": []}}
    purposes = {**call("graphics_tables")["tables"]["purposes"],
                "NW": {"pen_set": "Working", "visibility": "No walls", "overrides": "None", "layers": None}}
    assert call("set_graphics", json.dumps({"visibility_sets": vis, "purposes": purposes}))["ok"]
    assert call("set_purpose", "NW")["ok"]
    assert "IfcWall" not in call("generate_drawing", guid, "")["svg"]
    s.load(None)


def test_plan_drawing_from_mesh_geometry():
    """The plan is built from the app's meshes (cut + projection loops), not the serializer's slow
    hidden-line pass: the base SVG carries the elements and the plane/matrix3 the overlays need."""
    assert call("new_project", "Casa")["ok"]
    plan = drawings()["Level 1 Floor Plan"]
    geom = {"cut": [{"guid": plan["guid"], "loops": [[[0, 0], [4, 0], [4, 3], [0, 3]]]}],
            "proj": [{"guid": plan["guid"], "loops": [[[5, 0], [7, 0], [7, 2], [5, 2]]]}],
            "bounds": [0, 0, 7, 3]}
    r = call("generate_plan_drawing", plan["guid"], json.dumps(geom))
    assert r["ok"] and r["svg"].count("<path") >= 2
    assert f'ifc:guid="{plan["guid"]}"' in r["svg"]
    assert 'class="section"' in r["svg"] and "ifc:matrix3" in r["svg"]
    # the second call is served from the cache (the geometry is unchanged)
    assert call("generate_plan_drawing", plan["guid"], json.dumps(geom))["ok"]


def test_section_drawing_from_mesh_geometry():
    """A section is built from the app's meshes (projected edges + the cut), not the serializer."""
    assert call("new_project", "Casa")["ok"]
    guid = call("create_section", "0", "0", "5", "0", "0", "5", "-1")["guid"]
    geom = {"proj": [{"guid": guid, "lines": [[0, 0, 3, 0], [3, 0, 3, 2]]}],
            "cut": [{"guid": guid, "loops": [[[0, 0], [1, 0], [1, 1], [0, 1]]]}],
            "view": [1, 0, 0, 0, 0, 0, -1, 0, 0, 1, 0, 0, 0, 0, 0, 1]}
    r = call("generate_view_drawing", guid, json.dumps(geom))
    assert r["ok"] and r["svg"].count("<path") >= 2
    assert f'ifc:guid="{guid}"' in r["svg"] and "ifc:matrix3" in r["svg"]


def test_drawing_bounds_lists_the_buildings_elements(house):
    """The app frames sections and elevations on the meshes of the building's elements, so the bounds
    carry their GlobalIds: the walls, the roof and the D86 tree inside the building, not the drawing
    markers. Cached per model state (the app asks for every drawing it generates)."""
    from kimbim import drawings as D

    r = call("drawing_bounds")
    assert r["ok"] and len(r["lo"]) == 3 and len(r["hi"]) == 3
    classes = {b._model.by_guid(g).is_a() for g in r["guids"]}
    assert {"IfcWall", "IfcRoof", "IfcSlab", "IfcGeographicElement"} <= classes
    assert "IfcAnnotation" not in classes
    assert D._building_cache, "cached for this model state"
    assert call("drawing_bounds")["guids"] == r["guids"]


def test_a_plan_view_sees_a_depth_below_the_level(house):
    from kimbim import drawgen, settings as S

    assert S.DEFAULTS["view_depth"] == 0.5 and S.DEFAULTS["view_depth_levels"] == {}
    plan = drawings()["Level 1 Floor Plan"]
    assert plan["view_depth"] == 0.5  # the project default
    # A view overrides it, then falls back to its level's override, then to the project's.
    assert call("set_view_depth", plan["guid"], 1.3)["ok"]
    assert drawing(plan["guid"])["view_depth"] == 1.3
    assert call("set_project_settings", json.dumps({"view_depth_levels": {house: 0.9}}))["ok"]
    assert call("set_view_depth", plan["guid"], -1)["ok"]
    assert drawing(plan["guid"])["view_depth"] == 0.9
    assert call("set_project_settings", json.dumps({"view_depth": 0.7}))["ok"]
    assert call("set_project_settings", json.dumps({"view_depth_levels": {}}))["ok"]
    assert drawing(plan["guid"])["view_depth"] == 0.7
    # The depth reaches below the level in the camera (cut above + depth below).
    storey = b._model.by_guid(house)
    _m, (_w, _h, depth) = drawgen.plan_camera(storey, 1.2, drawgen.EMPTY_BOUNDS, 0.7)
    assert depth == pytest.approx(1.2 + 0.7)


def test_an_element_can_override_the_view_depth_below(house):
    from kimbim import drawgen

    plan = drawings()["Level 1 Floor Plan"]
    guid = call("generate_drawing", plan["guid"], "")["svg"]
    wall = b._model.by_type("IfcWall")[0]
    assert f'ifc:guid="{wall.GlobalId}"' in guid
    assert call("set_element_view_depth", json.dumps([wall.GlobalId]), 1.4)["ok"]
    assert drawgen.element_view_depth(wall) == 1.4
    assert call("set_element_view_depth", json.dumps([wall.GlobalId]), -1)["ok"]
    assert drawgen.element_view_depth(wall) is None
    assert not call("set_element_view_depth", json.dumps([wall.GlobalId]), "deep")["ok"]


def test_annotation_crop_clips_only_the_overlay(house):
    """W5.7: a second crop clips tags and symbols without changing the model crop."""
    assert call("create_drawings")["ok"]
    assert call("add_annotation", house, "text", json.dumps([[2, 2]]), "Note")["ok"]
    plan = drawings()["Level 1 Floor Plan"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert "kimbim-annotation-crop" not in svg
    assert call("set_annotation_crop", plan["guid"], 10, 20, 210, 120)["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    clip = re.search(r'<defs><clipPath id="(kimbim-annotation-crop-[A-Za-z0-9-]+)"', svg)
    # In <defs> (Qt draws a bare clipPath's rect as a black box) and named per drawing (a sheet holds several)
    assert clip, svg[:400]
    assert f'clip-path="url(#{clip.group(1)})"' in svg
    assert plan["guid"].replace("$", "-").replace("_", "-") in clip.group(1)
    assert call("set_annotation_crop", plan["guid"], 210, 120, 10, 20)["ok"]
    assert call("set_annotation_crop", plan["guid"], 10, 10, 10, 20)["ok"] is False
    assert call("set_annotation_crop", plan["guid"], 0, 0, 0, 0)["ok"]
    assert "kimbim-annotation-crop" not in call("generate_drawing", plan["guid"], "")["svg"]


def test_the_hand_crop_reaches_generated_drawings_and_sheets(house):
    """D190: generate_drawing (exports) and sheets use the hand crop (found by the POC projects: a
    cropped plan printed whole, uncut, on its sheet)."""
    assert call("create_drawings")["ok"]
    plan = drawings()["Level 1 Floor Plan"]
    whole = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'viewBox="10.000 20.000' not in whole
    assert call("set_drawing_crop", plan["guid"], 10, 20, 110, 90)["ok"]
    svg = call("generate_drawing", plan["guid"], "")["svg"]
    assert 'viewBox="10.000 20.000 100.000 70.000"' in svg
    sheet = call("add_sheet", "A3", "Plan")["number"]
    assert call("place_drawing", sheet, plan["guid"], 30, 30, 100)["ok"]
    page = json.loads(sheets.sheet_svg(sheet))["svg"]
    # the sheet places the cropped view at its cropped size (the hand crop reached raw_drawing)
    assert 'class="kimbim-view" transform="translate(30.000 30.000) scale(1) translate(-10.000 -20.000)"' in page
    assert call("set_drawing_crop", plan["guid"], 0, 0, 0, 0)["ok"]
