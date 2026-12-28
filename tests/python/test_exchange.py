# SPDX-License-Identifier: GPL-3.0-or-later
"""D414: a file that went to another program comes back, and its changes are merged into the model.

`foreign` writes a file as Revit does it: new GlobalIds, its own names and tags, millimetres and another origin. The files
of the corpus (Revit 2011, Archicad 18) go through the same round trip in the slow tests."""
import json
import math
import time
from pathlib import Path

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.owner.settings
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.unit
import ifcopenshell.guid
import ifcopenshell.util.element
import ifcopenshell.util.placement
import ifcopenshell.util.unit
import ifcopenshell.validate
import numpy as np
import pytest

from kimbim import app_bridge as b
from kimbim import exchange


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def ok(fn, *args):
    r = call(fn, *args)
    assert r["ok"], r
    return r


@pytest.fixture
def house(tmp_path):
    """Four joined walls (10 x 6 m), a window, a door, a slab and a column; `sent` is the file for the other program."""
    ok("new_project", "Exchange")
    level = call("storeys")["storeys"][0]["guid"]
    kind = next(t for t in call("wall_types")["types"] if t["name"] == "Exterior 300")["guid"]
    corners, walls = [(0, 0), (10, 0), (10, 6), (0, 6)], []
    for i in range(4):
        (x1, y1), (x2, y2) = corners[i], corners[(i + 1) % 4]
        walls.append(ok("create_wall", level, kind, x1, y1, x2, y2, 3.0, walls[-1] if walls else "",
                        walls[0] if i == 3 else "")["guid"])
    fills = {}
    for name, wall, at in (("window", walls[0], 3.0), ("door", walls[2], 4.0)):
        t = call("opening_types", name)["types"][0]
        fills[name] = ok("insert_opening", name, wall, t["guid"], at, t["width"], t["height"], t["sill"])["guid"]
    slab = ok("create_slab", level, call("slab_types")["types"][0]["guid"], json.dumps([[0, 0], [10, 0], [10, 6], [0, 6]]))["guid"]
    column = ok("create_column", level, call("column_types")["types"][0]["guid"], 5.0, 3.0, 3.0)["guid"]
    ok("set_property", json.dumps([column]), "Pset_ColumnCommon", "FireRating", '"R60"')
    sent = str(tmp_path / "sent.ifc")
    ok("ifc_export", sent)
    return {"level": level, "walls": walls, "slab": slab, "column": column, **fills, "sent": sent,
            "back": str(tmp_path / "back.ifc")}


def product(f, guid):
    return f.by_guid(guid)


def shift(f, guid, dx=0.0, dy=0.0, dz=0.0, children=True):
    e = f.by_guid(guid)
    m = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)
    m[:3, 3] = m[:3, 3] * ifcopenshell.util.unit.calculate_unit_scale(f) + [dx, dy, dz]
    ifcopenshell.api.geometry.edit_object_placement(f, product=e, matrix=m, is_si=True, should_transform_children=children)


def foreign(f, path, origin=(0.0, 0.0, 0.0), angle=0.0, new_ids=True):
    """Write the file as another program does."""
    site = f.by_type("IfcSite")
    top = site[0] if site and site[0].ObjectPlacement else f.by_type("IfcBuilding")[0]
    c, s = math.cos(angle), math.sin(angle)
    m = np.array([[c, -s, 0, origin[0]], [s, c, 0, origin[1]], [0, 0, 1, origin[2]], [0, 0, 0, 1]])
    roots = [e for e in f.by_type("IfcProduct") if e.ObjectPlacement is not None and e.ObjectPlacement.PlacementRelTo is None]
    scale = ifcopenshell.util.unit.calculate_unit_scale(f)
    for e in roots:
        w = ifcopenshell.util.placement.get_local_placement(e.ObjectPlacement)
        w[:3, 3] *= scale
        ifcopenshell.api.geometry.edit_object_placement(f, product=e, matrix=m @ w, is_si=True, should_transform_children=True)
    assert top is not None
    names = {}
    if new_ids:
        for n, e in enumerate(f.by_type("IfcRoot")):
            names[e.GlobalId] = e.GlobalId = ifcopenshell.guid.new()
            if e.is_a("IfcElement") and not e.is_a("IfcOpeningElement"):
                e.Name, e.Tag = f"Basic Family:{e.Name}:{300000 + n}", str(300000 + n)
    f = ifcopenshell.util.unit.convert_file_length_units(f, "MILLIMETRE")
    f.write(path)


def review(house, sent=True):
    return ok("review_file", house["back"], house["sent"] if sent else "")


def by_kind(r, *kinds):
    return [c for c in r["changes"] if c["kind"] in (kinds or exchange.KINDS)]


def apply(changes):
    r = ok("apply_changes", json.dumps([c["id"] for c in changes]))
    assert r["failed"] == []
    return r


def place(guid):
    m = ifcopenshell.util.placement.get_local_placement(b._model.by_guid(guid).ObjectPlacement)
    return m[:3, 3] * ifcopenshell.util.unit.calculate_unit_scale(b._model)


def box(guid):
    s = exchange._Model(b._model).shapes[guid]
    return np.round(np.concatenate([s.low, s.high]), 3).tolist()


def valid():
    log = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(b._model, log, express_rules=True)
    assert log.statements == []


@pytest.mark.parametrize("sent", [True, False])
@pytest.mark.parametrize("origin, angle", [((0, 0, 0), 0.0), ((3000.5, -1200.25, 12.0), 0.0), ((50.0, 20.0, 0.0), math.radians(30))])
def test_nothing_changed_is_no_change(house, sent, origin, angle):
    foreign(ifcopenshell.open(house["sent"]), house["back"], origin, angle)
    r = review(house, sent)
    assert r["changes"] == [], r["changes"]
    assert r["identity"] == 1.0 and r["matched"]["shape"] == 8
    assert any("another origin" in n for n in r["notes"]) == (origin != (0, 0, 0))


def test_moves_and_shapes_come_back(house):
    f = ifcopenshell.open(house["sent"])
    shift(f, house["column"], 0.7, -0.4)
    shift(f, house["walls"][0], 0, -1.0)  # with its window
    foreign(f, house["back"], (100.0, 50.0, 0.0))
    r = review(house)
    assert {(c["kind"], c["guid"]) for c in r["changes"]} == {("moved", house["walls"][0]), ("moved", house["column"])}
    assert r["total"] == 2  # the window goes with its wall: one line
    window, column = place(house["window"]), place(house["column"])
    apply(r["changes"])
    assert place(house["window"]) - window == pytest.approx([0, -1, 0], abs=2e-3)
    assert place(house["column"]) - column == pytest.approx([0.7, -0.4, 0], abs=2e-3)
    wall = box(house["walls"][0])
    assert wall[1] == pytest.approx(-1.15, abs=3e-3) and wall[4] == pytest.approx(-0.85, abs=3e-3)
    valid()
    ok("undo")  # one step
    assert place(house["column"]) == pytest.approx(column)
    assert box(house["walls"][0])[1] == pytest.approx(-0.15, abs=3e-3)


def test_a_wall_of_ours_is_redrawn_and_keeps_its_layers(house):
    f = ifcopenshell.open(house["sent"])
    wall = f.by_guid(house["walls"][1])  # from (10, 0) to (10, 6)
    for solid in (x for r in wall.Representation.Representations for x in f.traverse(r) if x.is_a("IfcExtrudedAreaSolid")):
        solid.Depth *= 1.2
    foreign(f, house["back"])
    r = review(house)
    [c] = r["changes"]
    assert (c["kind"], c["guid"]) == ("shape", house["walls"][1]) and "height 3.6 m" in c["detail"]
    apply([c])
    assert box(house["walls"][1])[5] == pytest.approx(3.6, abs=2e-3)
    ours = b._model.by_guid(house["walls"][1])
    assert ifcopenshell.util.element.get_material(ours).is_a("IfcMaterialLayerSetUsage")
    valid()


def test_corners_cut_in_another_way_are_not_a_change(house):
    f = ifcopenshell.open(house["sent"])
    for i in (0, 2):  # two walls end square, at the inner face of the others
        wall = f.by_guid(house["walls"][i])
        body = next(r for r in wall.Representation.Representations if r.RepresentationIdentifier == "Body")
        ring = [(150.0, -150.0), (9850.0, -150.0), (9850.0, 150.0), (150.0, 150.0), (150.0, -150.0)]  # the project is in mm
        profile = f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, f.create_entity(
            "IfcPolyline", [f.create_entity("IfcCartesianPoint", p) for p in ring]))
        solid = f.create_entity("IfcExtrudedAreaSolid", profile, None, f.create_entity("IfcDirection", (0.0, 0.0, 1.0)), 3000.0)
        body.Items, body.RepresentationType = [solid], "SweptSolid"
    foreign(f, house["back"])
    for sent in (True, False):
        r = review(house, sent)
        assert r["changes"] == [], r["changes"]
        assert any("corners" in n for n in r["notes"])


def test_properties_conflicts_and_our_own_changes(house):
    f = ifcopenshell.open(house["sent"])
    column = f.by_guid(house["column"])
    pset = next(r.RelatingPropertyDefinition for r in column.IsDefinedBy if r.is_a("IfcRelDefinesByProperties")
                and r.RelatingPropertyDefinition.Name == "Pset_ColumnCommon")
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"FireRating": "R90", "LoadBearing": True})
    foreign(f, house["back"])
    ok("move_elements", json.dumps([house["slab"]]), 0.0, 0.0, -0.2)  # ours, meanwhile: not a change of theirs
    r = review(house)
    assert [(c["kind"], c["on"], c["conflict"]) for c in r["changes"]] == [("properties", True, False), ("new_properties", False, False)]
    assert "R60 -> R90" in r["changes"][0]["detail"]
    ok("set_property", json.dumps([house["column"]]), "Pset_ColumnCommon", "FireRating", '"R120"')
    r = review(house)
    assert [(c["on"], c["conflict"]) for c in by_kind(r, "properties")] == [(False, True)]
    apply(r["changes"])
    values = ifcopenshell.util.element.get_pset(b._model.by_guid(house["column"]), "Pset_ColumnCommon")
    assert values["FireRating"] == "R90" and values["LoadBearing"] is True
    valid()


def test_new_and_missing_elements(house):
    f = ifcopenshell.open(house["sent"])
    column = f.by_guid(house["column"])
    new = ifcopenshell.util.element.copy_deep(f, column.Representation, copied_entities={
        c.id(): c for c in f.by_type("IfcGeometricRepresentationContext")})
    beam = f.create_entity("IfcBeam", GlobalId=ifcopenshell.guid.new(), Name="From outside", Representation=new)
    ifcopenshell.api.spatial.assign_container(f, products=[beam], relating_structure=f.by_guid(house["level"]))
    ifcopenshell.api.geometry.edit_object_placement(f, product=beam, matrix=np.array(
        [[1, 0, 0, 2.0], [0, 1, 0, 3.0], [0, 0, 1, 0.0], [0, 0, 0, 1.0]]), is_si=True)
    ifcopenshell.api.pset.edit_pset(f, pset=ifcopenshell.api.pset.add_pset(f, product=beam, name="Pset_BeamCommon"),
                                    properties={"Span": f.create_entity("IfcPositiveLengthMeasure", 4500.0)})
    door = f.by_guid(house["door"])
    ifcopenshell.api.root.remove_product(f, product=door)
    foreign(f, house["back"], (10.0, 0.0, 0.0))
    r = review(house)
    assert {c["kind"] for c in r["changes"]} == {"added", "deleted"}, r["changes"]
    assert by_kind(r, "deleted")[0]["guid"] == house["door"] and by_kind(r, "deleted")[0]["on"]
    assert not by_kind(review(house, sent=False), "deleted")[0]["on"]  # without the sent file nobody knows who took it away
    r = review(house)
    apply(r["changes"])
    [beam] = b._model.by_type("IfcBeam")
    assert box(beam.GlobalId)[:2] == pytest.approx([2 - 0.15, 3 - 0.15], abs=0.2)
    assert ifcopenshell.util.element.get_container(beam).GlobalId == house["level"]
    assert ifcopenshell.util.element.get_pset(beam, "Pset_BeamCommon", "Span") == pytest.approx(4500.0)
    assert not b._model.by_type("IfcDoor")
    assert exchange._by_guid(beam.GlobalId) is not None
    valid()
    assert review(house)["changes"] == []  # the file is merged: a second look finds nothing


def test_a_new_window_brings_its_opening(house):
    f = ifcopenshell.open(house["sent"])
    foreign(f, house["back"])
    ok("delete_elements", json.dumps([house["window"]]))  # as if it were new in the file
    r = review(house, sent=False)
    [c] = r["changes"]
    assert c["kind"] == "added"
    volume = exchange._Model(b._model).net(house["walls"][0]).volume
    apply([c])
    [window] = b._model.by_type("IfcWindow")
    assert window.FillsVoids[0].RelatingOpeningElement.VoidsElements[0].RelatingBuildingElement.GlobalId == house["walls"][0]
    assert exchange._Model(b._model).net(house["walls"][0]).volume < volume - 0.05
    valid()


def test_a_change_that_fails_is_left_out(house, monkeypatch):
    f = ifcopenshell.open(house["sent"])
    shift(f, house["column"], 0.7)
    shift(f, house["slab"], 0, 0, -0.1)
    foreign(f, house["back"])
    r = review(house)
    real = exchange._move
    monkeypatch.setattr(exchange, "_move", lambda e, *a: real(e, *a) if e.is_a("IfcColumn") else 1 / 0)
    before = place(house["slab"])
    out = ok("apply_changes", json.dumps([c["id"] for c in r["changes"]]))
    assert out["applied"] == 1 and out["failed"][0]["label"].startswith("IfcSlab")
    assert place(house["slab"]) == pytest.approx(before)
    assert not call("apply_changes", "[0]")["ok"]  # a review is used once


def test_a_file_in_other_units_and_schema(house, monkeypatch):
    """Metres, degrees and IFC2X3 into a project in millimetres, radians and IFC4."""
    f = ifcopenshell.file(schema="IFC2X3")
    company = f.create_entity("IfcOrganization", Name="Other")
    user = f.create_entity("IfcPersonAndOrganization", f.create_entity("IfcPerson", FamilyName="Other"), company)
    program = f.create_entity("IfcApplication", company, "2026", "Revit", "Revit")
    monkeypatch.setattr(ifcopenshell.api.owner.settings, "get_user", lambda ifc: user if ifc is f else None)
    monkeypatch.setattr(ifcopenshell.api.owner.settings, "get_application", lambda ifc: program if ifc is f else None)
    project = ifcopenshell.api.root.create_entity(f, ifc_class="IfcProject", name="Revit")
    degree = ifcopenshell.api.unit.add_conversion_based_unit(f, name="degree")
    ifcopenshell.api.unit.assign_unit(f, units=[ifcopenshell.api.unit.add_si_unit(f, unit_type="LENGTHUNIT"), degree])
    context = ifcopenshell.api.context.add_context(f, context_type="Model")
    level = ifcopenshell.api.root.create_entity(f, ifc_class="IfcBuildingStorey", name="Nowhere")
    ifcopenshell.api.aggregate.assign_object(f, products=[level], relating_object=project)
    point = lambda *p: f.create_entity("IfcCartesianPoint", p)
    # Half a disc of radius 2 m, 1 m high: an arc from 0 to 180 degrees and its chord.
    circle = f.create_entity("IfcCircle", f.create_entity("IfcAxis2Placement2D", point(0.0, 0.0)), 2.0)
    arc = f.create_entity("IfcTrimmedCurve", circle, [f.create_entity("IfcParameterValue", 0.0)],
                          [f.create_entity("IfcParameterValue", 180.0)], True, "PARAMETER")
    chord = f.create_entity("IfcPolyline", [point(-2.0, 0.0), point(2.0, 0.0)])
    ring = f.create_entity("IfcCompositeCurve", [f.create_entity("IfcCompositeCurveSegment", "CONTINUOUS", True, c) for c in (arc, chord)], False)
    solid = f.create_entity("IfcExtrudedAreaSolid", f.create_entity("IfcArbitraryClosedProfileDef", "AREA", None, ring),
                            f.create_entity("IfcAxis2Placement3D", point(0.0, 0.0, 0.0)), f.create_entity("IfcDirection", (0.0, 0.0, 1.0)), 1.0)
    colour = f.create_entity("IfcSurfaceStyleRendering", f.create_entity("IfcColourRgb", None, 0.2, 0.4, 0.6), ReflectanceMethod="FLAT")
    f.create_entity("IfcStyledItem", solid, [f.create_entity("IfcPresentationStyleAssignment", [
        f.create_entity("IfcSurfaceStyle", "Blue", "BOTH", [colour])])])
    e = ifcopenshell.api.root.create_entity(f, ifc_class="IfcFlowTerminal", name="Basin")
    e.Representation = f.create_entity("IfcProductDefinitionShape", None, None, [
        f.create_entity("IfcShapeRepresentation", context, "Body", "SweptSolid", [solid])])
    ifcopenshell.api.spatial.assign_container(f, products=[e], relating_structure=level)
    ifcopenshell.api.geometry.edit_object_placement(f, product=e, matrix=np.array(
        [[1, 0, 0, 5.0], [0, 1, 0, 1.0], [0, 0, 1, 0.5], [0, 0, 0, 1.0]]), is_si=True)
    pset = ifcopenshell.api.pset.add_pset(f, product=e, name="Data")
    ifcopenshell.api.pset.edit_pset(f, pset=pset, properties={"Rim": f.create_entity("IfcLengthMeasure", 0.85),
                                                              "Flow": f.create_entity("IfcPositiveRatioMeasure", 0.0)})
    f.write(house["back"])
    [c] = by_kind(review(house, sent=False), "added")
    apply([c])
    [basin] = b._model.by_type("IfcFlowTerminal")
    assert box(basin.GlobalId) == pytest.approx([3, 1, 0.5, 7, 3, 1.5], abs=0.02)
    assert ifcopenshell.util.element.get_container(basin).GlobalId == house["level"]  # no level of that name
    [style] = basin.Representation.Representations[0].Items[0].StyledByItem[0].Styles
    assert style.is_a("IfcSurfaceStyle") and style.Name == "Blue"
    values = ifcopenshell.util.element.get_pset(basin, "Data")
    assert values["Rim"] == pytest.approx(850.0) and "Flow" not in values  # 0 is not a positive ratio
    valid()


def test_the_agent_reviews_and_merges(house):
    from kimbim.agent.catalogue import TOOLS

    look, merge = (TOOLS[f"exchange.{x}"].fn for x in ("review", "apply"))
    f = ifcopenshell.open(house["sent"])
    shift(f, house["column"], 0.7)
    foreign(f, house["back"])
    r = look(None, house["back"], house["sent"])
    assert r["counts"]["moved"] == 1 and r["changes"][0]["guid"] == house["column"]
    assert merge(None, house["back"], house["sent"], kinds=["added"]) == {"applied": 0, "failed": []}
    assert merge(None, house["back"], house["sent"]) == {"applied": 1, "failed": []}
    assert look(None, house["back"], house["sent"])["total"] == 0


def test_wrong_files(house, tmp_path):
    (tmp_path / "x.ifc").write_text("nothing")
    assert not call("review_file", str(tmp_path / "x.ifc"), "")["ok"]
    assert not call("review_file", str(tmp_path / "none.ifc"), "")["ok"]
    foreign(ifcopenshell.open(house["sent"]), house["back"])
    assert "not of this project" in call("review_file", house["back"], house["back"])["error"]


# ---------------------------------------------------------------- files of Revit and Archicad

CORPUS = Path(__file__).resolve().parents[1] / "corpus" / "files" / "community" / "IFC 2.3.0.1 (IFC 2x3)"
FILES = {"revit": CORPUS / "Medical-Dental Clinic" / "Clinic_Architectural.ifc",
         "archicad": CORPUS / "Schependomlaan" / "Design model IFC" / "IFC Schependomlaan.ifc"}


@pytest.mark.slow
@pytest.mark.parametrize("program", FILES)
def test_a_real_file_goes_out_and_comes_back(program, tmp_path):
    source = FILES[program]
    if not source.exists():
        pytest.skip("the corpus is not here")
    ok("open_model", str(source))
    f = ifcopenshell.open(str(source))
    columns = [e.GlobalId for e in f.by_type("IfcWall") if e.Representation and not ifcopenshell.util.element.get_aggregate(e)]
    shift(f, columns[10], 0.25, 0.1)
    back = str(tmp_path / "back.ifc")
    foreign(f, back, (12.0, -7.0, 0.0))
    start = time.perf_counter()
    r = ok("review_file", back, str(source))
    seconds = time.perf_counter() - start
    print(program, round(seconds, 1), r["elements"], r["matched"], r["identity"], r["counts"], r["notes"])
    assert r["identity"] > 0.97
    assert columns[10] in [c["guid"] for c in r["changes"] if c["kind"] == "moved"]
    assert r["total"] <= 0.02 * r["elements"] + 3
    out = ok("apply_changes", json.dumps([c["id"] for c in r["changes"] if c["guid"] == columns[10]]))
    assert out["applied"] == 1 and columns[10] in out["geometry"]["changed"]
