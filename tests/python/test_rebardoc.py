# SPDX-License-Identifier: GPL-3.0-or-later
"""W3.3: rebar tags, a bending detail and a reinforcement sheet."""
import json

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


def test_rebar_tags_bending_detail_and_a_reinforcement_sheet():
    assert call("new_project", "Rebar docs")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    wall = call("create_wall", level, wall_type, 0, 0, 6, 0, 3.0)["guid"]
    assert call("create_rebar", wall, 0.2, 0.1, 0.3, 5.8, 0.1, 0.3,
                0.016, 0.03, "straight", "B1")["ok"]
    assert call("create_rebar", wall, 0.5, 0.5, 0.5, 3.5, 0.5, 0.5,
                0.016, 0.03, "L", "L1", "Steel", [0, 0, 1])["ok"]
    assert call("create_stirrup", wall, 3, 0.5, 1.5, 0.5, 0.8, 0.012, 0.03, "ST1")["ok"]
    tags = call("tag_rebars", wall)
    assert tags["ok"], tags
    assert tags["count"] == 3
    annotations = [a for a in b._model.by_type("IfcAnnotation") if a.ObjectType == "TAG"]
    assert len(annotations) == 3
    detail = call("bending_detail", wall)
    assert detail["ok"], detail
    assert detail["count"] == 3
    assert {row["shape"] for row in detail["rows"]} == {"straight", "L", "stirrup"}
    sheet = call("create_rebar_sheet", wall, "A3")
    assert sheet["ok"], sheet
    assert sheet["views"] == 1 and sheet["tables"] == 2
    info = next(s for s in call("sheets")["sheets"] if s["number"] == sheet["sheet"])
    assert len(info["views"]) == 1 and info["has_tables"]
    svg = call("sheet_svg", sheet["sheet"])["svg"]
    assert "Bar schedule" in svg and "Bending schedule" in svg
    assert call("undo")["ok"]
    assert not call("sheets")["sheets"]
    assert call("undo")["ok"]
    assert not [a for a in b._model.by_type("IfcAnnotation") if a.ObjectType == "TAG"]
    assert not call("tag_rebars", "missing")["ok"]
