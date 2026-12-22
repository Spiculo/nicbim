# SPDX-License-Identifier: GPL-3.0-or-later
"""W9.1: gbXML export of the thermal model."""
import json
import xml.etree.ElementTree as ET

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "gbXML")["ok"]
    l1 = call("storeys")["storeys"][0]["guid"]
    wall_type = call("wall_types")["types"][0]["guid"]
    walls, last = [], ""
    corners = [(0, 0), (6, 0), (6, 4), (0, 4)]
    for i in range(4):
        (x1, y1), (x2, y2) = corners[i], corners[(i + 1) % 4]
        walls.append(call("create_wall", l1, wall_type, x1, y1, x2, y2, 3.0, last,
                          walls[0] if i == 3 else "")["guid"])
        last = walls[-1]
    room = call("create_room", l1, 3.0, 2.0, "Living room")["guid"]
    return {"l1": l1, "room": room}


def test_gbxml_export_has_a_space_with_surfaces(flat, tmp_path):
    out = tmp_path / "model.xml"
    r = call("export_gbxml", str(out))
    assert r["ok"], r
    assert r["spaces"] == 1
    root = ET.parse(out).getroot()
    assert root.tag.endswith("gbXML")
    spaces = root.findall(".//{http://www.gbxml.org/schema}Space")
    assert len(spaces) == 1
    kinds = [s.get("surfaceType") for s in spaces[0].findall("{http://www.gbxml.org/schema}Surface")]
    assert kinds.count("Floor") == 1 and kinds.count("Roof") == 1
    assert kinds.count("ExteriorWall") == 4
    area = float(spaces[0].find("{http://www.gbxml.org/schema}Area").text)
    room_area = call("rooms", flat["l1"])["rooms"][0]["area"]
    assert area == pytest.approx(room_area, abs=0.1)


def test_gbxml_refuses_an_empty_model(tmp_path):
    assert call("new_project", "Empty")["ok"]
    assert not call("export_gbxml", str(tmp_path / "empty.xml"))["ok"]


def test_gbxml_import_creates_rooms(flat, tmp_path):
    out = tmp_path / "model.xml"
    assert call("export_gbxml", str(out))["ok"]
    assert call("new_project", "Imported")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    r = call("import_gbxml", str(out), level)
    assert r["ok"], r
    assert r["count"] == 1
    rooms = call("rooms", level)["rooms"]
    assert len(rooms) == 1 and rooms[0]["name"] == "Living room"
    assert rooms[0]["area"] == pytest.approx(22.04, abs=0.2)
