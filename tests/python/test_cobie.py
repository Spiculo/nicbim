# SPDX-License-Identifier: GPL-3.0-or-later
"""W9.2: COBie workbook export."""
import json

import pytest

from kimbim import app_bridge as b


def call(fn, *args):
    return json.loads(getattr(b, fn)(*args))


@pytest.fixture
def flat():
    assert call("new_project", "COBie")["ok"]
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
    return {"l1": l1, "walls": walls, "room": room}


def test_cobie_export_has_the_core_sheets(flat, tmp_path):
    import openpyxl

    out = tmp_path / "model.xlsx"
    r = call("export_cobie", str(out))
    assert r["ok"], r
    wb = openpyxl.load_workbook(out)
    assert {"Facility", "Floor", "Space", "Type", "Component", "Attribute"} <= set(wb.sheetnames)
    assert wb["Space"].max_row == 2  # header + one room
    assert wb["Space"].cell(2, 1).value == "Living room"
    assert wb["Component"].max_row >= 5  # header + four walls
    assert wb["Type"].max_row >= 2
    assert wb["Attribute"].max_row >= 2


def test_cobie_refuses_a_bad_path(flat, tmp_path):
    r = call("export_cobie", str(tmp_path / "missing-dir" / "model.xlsx"))
    assert not r["ok"]


def test_cobie_validation_reports_missing_sheets_and_columns(flat, tmp_path):
    out = tmp_path / "model.xlsx"
    assert call("export_cobie", str(out))["ok"]
    ok = call("validate_cobie", str(out))
    assert ok["ok"], ok
    assert ok["counts"]["Space"] == 1
    import openpyxl

    wb = openpyxl.load_workbook(out)
    del wb["Type"]
    wb["Space"].cell(1, 1, "Wrong")
    bad = tmp_path / "bad.xlsx"
    wb.save(bad)
    r = call("validate_cobie", str(bad))
    assert not r["ok"]
    assert any("Type" in error for error in r["errors"])
    assert any("Space" in error for error in r["errors"])


def test_cobie_systems_contacts_and_documents(flat, tmp_path):
    import openpyxl

    system = call("create_mep_system", "Supply air 1", "supply_air")
    assert system["ok"], system
    terminal = call("place_mep_terminal", "supply_diffuser", flat["l1"], 2, 2)
    assert terminal["ok"], terminal
    assert call("assign_to_system", json.dumps([terminal["guid"]]), "Supply air 1")["ok"]
    zone = call("create_zone", "Zone 1", json.dumps([]))
    assert zone["ok"], zone
    assert call("set_project_info", json.dumps({"client": "Acme Ltd"}))["ok"]
    assert call("add_sheet", "A3", "Test sheet")["ok"]

    out = tmp_path / "model.xlsx"
    r = call("export_cobie", str(out))
    assert r["ok"], r
    assert r["systems"] >= 1 and r["zones"] >= 1 and r["contacts"] >= 1
    wb = openpyxl.load_workbook(out)
    assert {"System", "Zone", "Contact", "Document"} <= set(wb.sheetnames)
    system_rows = list(wb["System"].iter_rows(min_row=2, values_only=True))
    assert any(row[0] == "Supply air 1" and row[2] for row in system_rows)
    contact_rows = list(wb["Contact"].iter_rows(min_row=2, values_only=True))
    assert any(row[0] == "Acme Ltd" or row[3] == "Acme Ltd" for row in contact_rows)
    document_rows = list(wb["Document"].iter_rows(min_row=2, values_only=True))
    assert any(row[0] for row in document_rows)
    ok = call("validate_cobie", str(out))
    assert ok["ok"], ok
    assert ok["counts"]["System"] >= 1 and ok["counts"]["Contact"] >= 1
