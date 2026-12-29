# SPDX-License-Identifier: GPL-3.0-or-later
"""Project fonts (D419): roles, font files kept with the project, and the families drawings and sheets
print with."""
import json
from xml.dom import minidom
import re

import pytest

from kimbim import annotations as N
from kimbim import app_bridge as b
from kimbim import fonts as F
from kimbim import layout
from kimbim import settings as s
from kimbim import sheets as SH
from kimbim import underlays as U


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture(autouse=True)
def data_dir(tmp_path):
    s.load(None)
    call("set_app_paths", str(tmp_path / "data"))
    yield tmp_path / "data"
    s.load(None)


def tiny_font(path, family="Test Grotesk", style="Regular"):
    """A valid one-glyph TrueType font, so the tests need no font files."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    fb = FontBuilder(1000, isTTF=True)
    fb.setupGlyphOrder([".notdef", "A"])
    fb.setupCharacterMap({0x41: "A"})
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0)), pen.lineTo((500, 700)), pen.lineTo((1000, 0)), pen.closePath()
    glyph = pen.glyph()
    fb.setupGlyf({".notdef": glyph, "A": glyph})
    fb.setupHorizontalMetrics({".notdef": (1000, 0), "A": (1000, 0)})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": family, "styleName": style})
    fb.setupOS2()
    fb.setupPost()
    fb.save(str(path))
    return path


def test_roles_resolve_with_fallbacks():
    assert F.family("body") == "sans-serif"
    assert F.family("heading") == "sans-serif"
    assert json.loads(F.set_fonts(json.dumps({"body": "Barlow"})))["ok"]
    assert F.family("heading") == "Barlow"  # heading falls back to body
    assert json.loads(F.set_fonts(json.dumps({"heading": "Barlow Condensed", "accent": "Archivo"})))["ok"]
    assert (F.family("body"), F.family("heading"), F.family("accent")) == ("Barlow", "Barlow Condensed", "Archivo")
    assert F.family("caption") == "Barlow"  # a role that is not set
    assert F.family("Playfair Display") == "Playfair Display"  # a family named directly
    assert json.loads(F.set_fonts(json.dumps({"accent": ""})))["roles"] == {
        "body": "Barlow", "heading": "Barlow Condensed"}  # empty clears a role


@pytest.mark.parametrize("bad", [
    [], {"body": "Barlow, sans-serif"}, {"body": "'Barlow'"}, {"Body": "Barlow"}, {"body": 3}])
def test_bad_roles_are_refused(bad):
    r = json.loads(s.set_project_settings(json.dumps({"fonts": bad})))
    assert not r["ok"]
    assert s.current()["fonts"] == {}


def test_bad_font_files_are_refused():
    assert not json.loads(s.set_project_settings(json.dumps({"font_files": ["x.ttf"]})))["ok"]
    assert json.loads(s.set_project_settings(json.dumps({"font_files": ["ab" * 20 + ".otf"]})))["ok"]


def test_apply_sets_single_families_and_is_idempotent():
    F.set_fonts(json.dumps({"body": "Barlow", "heading": "Barlow Condensed"}))
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><g font-family="sans-serif">'
           '<text>a</text><text data-font="heading">b</text><g data-font="Work Sans"><text>c</text></g></g></svg>')
    out = F.apply(svg)
    assert 'font-family="sans-serif"' not in out
    assert '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10" font-family="Barlow">' in out
    assert 'data-font="heading" font-family="Barlow Condensed"' in out
    assert 'data-font="Work Sans" font-family="Work Sans"' in out
    assert F.apply(out) == out  # applied again (a drawing inside a sheet): no duplicate attributes
    assert all("," not in v for v in re.findall(r'font-family="([^"]*)"', out))  # Qt reads one family


def test_a_marked_element_that_already_has_a_family_gets_one_family():
    """The sheet legend wrote font-family="sans-serif" and data-font="heading" on one <text>: the SVG had the
    attribute twice and Qt could not read the sheet."""
    F.set_fonts(json.dumps({"body": "Archivo", "heading": "Archivo Expanded"}))
    svg = ('<svg viewBox="0 0 10 10"><text x="0" y="5" font-family="sans-serif" data-font="heading">Legend</text>'
           '<rect data-font="heading" font-family="Inter"/></svg>')
    out = F.apply(svg)
    for tag in re.findall(r"<(?:text|rect)[^>]*>", out):
        assert tag.count("font-family=") == 1, tag
    assert '<text x="0" y="5" data-font="heading" font-family="Archivo Expanded">Legend</text>' in out
    assert '<rect data-font="heading" font-family="Archivo Expanded"/>' in out
    assert F.apply(out) == out
    minidom.parseString(out)  # well-formed


def test_without_fonts_the_svg_keeps_the_generic_family():
    svg = '<svg viewBox="0 0 1 1"><g font-family="sans-serif"><text>a</text></g></svg>'
    assert F.apply(svg) == '<svg viewBox="0 0 1 1" font-family="sans-serif"><g font-family="sans-serif"><text>a</text></g></svg>'


def test_font_files_are_kept_with_the_project(tmp_path):
    path = tiny_font(tmp_path / "grotesk.ttf")
    r = call("add_font_file", str(path))
    assert r["ok"], r
    assert (r["family"], r["style"]) == ("Test Grotesk", "Regular")
    assert r["file"] == U.blob_name(path.read_bytes(), ".ttf")
    assert s.current()["font_files"] == [r["file"]]
    assert call("add_font_file", str(path))["file"] == r["file"]  # the same file again: no second entry
    assert s.current()["font_files"] == [r["file"]]
    listed = call("fonts")
    assert listed["files"] == [{"file": r["file"], "family": "Test Grotesk", "style": "Regular", "available": True}]
    assert listed["families"] == ["Test Grotesk"]
    assert call("font_paths")["paths"] == [r["path"]]
    # stored like underlays: in each version's tree, and staged for the snapshot and export helpers
    assert f"files/{r['file']}" in layout.referenced_files(s.to_bytes())
    assert r["file"] in U.referenced(s.current())
    assert U.file_path(r["file"]) is not None
    assert call("remove_font_file", r["file"])["ok"]
    assert s.current()["font_files"] == []
    assert not call("remove_font_file", r["file"])["ok"]


def test_a_file_that_is_not_a_font_is_refused(tmp_path):
    fake = tmp_path / "fake.ttf"
    fake.write_bytes(b"not a font at all")
    assert not call("add_font_file", str(fake))["ok"]
    assert not call("add_font_file", str(tmp_path / "missing.ttf"))["ok"]
    (tmp_path / "f.woff").write_bytes(b"x")
    assert not call("add_font_file", str(tmp_path / "f.woff"))["ok"]
    assert s.current()["font_files"] == []


def test_sheet_titles_use_the_heading_and_text_the_body():
    assert call("new_project", "Fonts")["ok"]
    F.set_fonts(json.dumps({"body": "Barlow", "heading": "Barlow Condensed"}))
    number = call("add_sheet", "A3", "Plans")["number"]
    svg = json.loads(SH.sheet_svg(number))["svg"]
    assert re.search(r'<svg [^>]*font-family="Barlow"', svg)
    assert 'font-family="sans-serif"' not in svg
    title_block = svg[svg.index('class="kimbim-title-block"'):]
    assert re.search(r'font-size="5.0" data-font="heading" font-family="Barlow Condensed">Fonts<', title_block)
    assert re.search(r'font-size="4.5" data-font="heading" font-family="Barlow Condensed">Plans<', title_block)
    assert re.search(r'font-size="7" data-font="heading" font-family="Barlow Condensed">' + number + '<', title_block)


def test_an_annotation_can_use_its_own_font():
    assert call("new_project", "Fonts")["ok"]
    storey = call("storeys")["storeys"][0]["guid"]
    guid = call("add_annotation", storey, "text", json.dumps([[1.0, 2.0]]), "Plaza")["guid"]
    assert call("set_annotation_font", guid, "heading")["ok"]
    from kimbim import drawgen as G

    f = b._model
    storey_entity = f.by_guid(storey)
    svg = "\n".join(G.plan_annotations(storey_entity, lambda x, y, z=0.0: (x * 10, y * 10)))
    assert 'data-font="heading"' in svg
    F.set_fonts(json.dumps({"body": "Inter", "heading": "Space Grotesk"}))
    assert 'data-font="heading" font-family="Space Grotesk"' in F.apply(f"<svg>{svg}</svg>")
    assert call("set_annotation_font", guid, "")["ok"]  # back to the body font
    svg = "\n".join(G.plan_annotations(storey_entity, lambda x, y, z=0.0: (x * 10, y * 10)))
    assert "data-font" not in svg
    assert not call("set_annotation_font", guid, "Barlow, serif")["ok"]
    assert not call("set_annotation_font", "nope", "heading")["ok"]
