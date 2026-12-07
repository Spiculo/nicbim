# SPDX-License-Identifier: GPL-3.0-or-later
"""The first slice of the Revit parity corpus (docs/25): lock the schedule engine's existing output.

The schemes are data in tests/fixtures/schedules/parity_schemes.json. Expected values are explicit so a
reviewer can see what changed. The house is the deterministic M3/M4 fixture."""
import json
import sys
from pathlib import Path

import pytest

from kimbim import app_bridge as b
from kimbim import sheets as Sh

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import make_house  # noqa: E402

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "schedules"
SCHEMES = {s["id"]: s for s in json.loads((FIXTURES / "parity_schemes.json").read_text())["schemes"]}

NEW_KEYS = {"filters", "sort", "grouping", "formatting"}

EXPECTED = {
    "doors-by-level": {
        "count": 2,
        "rows": 2,
        "levels": ["Level 1", "Level 2"],
        "totals": {"quantity:area": 3.78},
    },
    "walls-face-areas": {
        "count": 8,
        "rows": 8,
        "totals": {
            "quantity:length": 72.0,
            "quantity:opening_area": 15.3,
            "quantity:net_side_area": 229.541533,
            "quantity:volume": 68.86246,
        },
    },
    "rooms": {
        "count": 2,
        "rows": 2,
        "names": ["101", "201"],
        "totals": {"quantity:area": 149.38, "quantity:perimeter": 69.6},
    },
    "materials": {
        "count": 30,
        "rows": 30,
        "totals": {"quantity:count": 30.0, "quantity:volume": 144.59166},
        "materials": {"Block", "Brick", "Concrete", "Insulation"},
    },
}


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


def test_the_baseline_uses_no_new_keys():
    for sid, scheme in SCHEMES.items():
        assert not (NEW_KEYS & set(scheme)), sid


@pytest.mark.parametrize("sid", list(SCHEMES))
def test_baseline_scheme(house, sid):
    scheme = SCHEMES[sid]
    data = call("schedule", json.dumps(scheme), "false")
    assert data["ok"], data
    expected = EXPECTED[sid]
    assert data["count"] == expected["count"]
    assert len(data["rows"]) == expected["rows"]
    keys = [c["key"] for c in data["columns"]]
    assert len(set(keys)) == len(keys)
    for row in data["rows"]:
        assert row["guids"] and len(row["guids"]) == row["count"]
        assert len(row["values"]) == len(keys)
    totals = dict(zip(keys, data["totals"]))
    for key, value in expected["totals"].items():
        assert totals[key] == pytest.approx(value, abs=1e-3), (sid, key, totals[key])
    if "levels" in expected:
        assert [row["values"][keys.index("info:level")] for row in data["rows"]] == expected["levels"]
    if "names" in expected:
        assert [row["values"][keys.index("attribute:Name")] for row in data["rows"]] == expected["names"]
    if "materials" in expected:
        material = keys.index("info:material")
        assert {row["values"][material] for row in data["rows"]} >= expected["materials"]


def test_baseline_exports(house, tmp_path):
    out = tmp_path / "doors.csv"
    r = call("export_schedule", json.dumps(SCHEMES["doors-by-level"]), "false", str(out))
    assert r["ok"] and r["rows"] == 2
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("Mark,Name,Type,Level,Width (m),Height (m),Area (m²)")
    assert lines[-1].startswith("Total")

    out = tmp_path / "walls.xlsx"
    r = call("export_schedule", json.dumps(SCHEMES["walls-face-areas"]), "false", str(out))
    assert r["ok"] and r["rows"] == 8
    import openpyxl

    ws = openpyxl.load_workbook(out).active
    assert ws.cell(1, 4).value == "Length (m)"
    assert ws.cell(ws.max_row, 1).value == "Total"
    assert ws.cell(ws.max_row, 4).value == pytest.approx(72.0)


def test_a_baseline_schedule_renders_on_a_sheet(house):
    number = call("add_sheet", "A3", "Schedules")["number"]
    r = json.loads(Sh.place_schedule(number, SCHEMES["doors-by-level"], 20, 20, 220))
    assert r["ok"], r
    svg = call("sheet_svg", number)["svg"]
    assert "kimbim-schedule" in svg
    assert "Doors by level" in svg
    assert "Width (m)" in svg
    assert "Level 1" in svg and "Level 2" in svg
