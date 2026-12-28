# SPDX-License-Identifier: GPL-3.0-or-later
"""D396: wind cases on the frame, sway, and force diagrams."""
import json

import ifcopenshell.validate
import numpy as np
import pytest
from test_structanalysis import bay, call

from kimbim import app_bridge as B
from kimbim import engsettings as E
from kimbim import structanalysis as SA
from kimbim import windload as W
from kimbim.structdiagrams import structure_diagrams


def wind(**more):
    assert call(E.set_engineering_settings, "structure_settings", json.dumps({"wind_speed": 26.0, **more}))["ok"]


def test_peak_pressure_follows_en_1991():
    # terrain II, 10 m, 26 m/s: exposure factor 2.35 on 0.4225 kN/m2
    assert W.peak_pressure(26, "II", 10) == pytest.approx(0.994, abs=0.01)
    assert W.peak_pressure(26, "IV", 10) < W.peak_pressure(26, "II", 10) < W.peak_pressure(26, "0", 10)
    assert W.peak_pressure(26, "II", 0.5) == W.peak_pressure(26, "II", 2)


def test_without_a_wind_speed_nothing_changes():
    bay()
    r = SA.run_analysis()
    assert r["wind"] is None and set(r["combinations"]) == {"ULS", "SLS"}
    assert any("No wind" in a for a in r["assumptions"])


def test_the_wind_reaches_the_supports_and_the_checks():
    bay()
    calm = SA.run_analysis()
    wind()
    r = SA.run_analysis()
    assert r["ok"] and r["warnings"] == []
    an, w = r["_analysis"], r["wind"]
    # one level at +3: half the storey below it plus the slab's thickness above, over a 4 m wide facade
    x = next(row for row in w["levels"] if row["direction"] == "X")
    applied = sum(v[0] for v in an.cases["Wx"]["node"].values())
    assert applied == pytest.approx(x["force_kN"], abs=0.01) and len(an.cases["Wx"]["node"]) == 4
    # half the storey below the level (its node is at the beam's axis) up to the top of the building
    node = w["levels"][0]["z"]
    assert applied == pytest.approx(w["pressure"] * 4.0 * (w["height"] - node / 2), rel=0.02)
    case = SA._solve_cases(an, 4)["Wx"]
    assert sum(v[0] for v in case["reactions"].values()) == pytest.approx(-applied, rel=1e-6)
    assert len(r["combinations"]) == 2 + 3 * 16  # full, at an angle and off centre, for three sets of factors
    # the columns now bend: never better than without wind, and the forces' envelope grows
    before = {m["guid"]: m for m in calm["members"]}
    assert all(m["utilisation"] >= before[m["guid"]]["utilisation"] for m in r["members"])
    columns = [m for m in r["members"] if m["kind"] == "column"]
    assert any(max(m["My"], m["Mz"]) > max(before[m["guid"]]["My"], before[m["guid"]]["Mz"]) * 1.05 for m in columns)
    assert r["sway"]["displacement"] > 0 and r["sway"]["status"] == "pass"


def test_wind_is_saved_to_ifc_and_replaced():
    bay()
    wind()
    for _ in range(2):
        assert call(SA.analyse_structure, True)["ok"]
        assert len(B._model.by_type("IfcStructuralPointAction")) == 16  # four columns, X and Y, centred and off centre
        assert {c.ActionSource for c in B._model.by_type("IfcStructuralLoadCase")} >= {"WIND_W"}
        assert len(B._model.by_type("IfcStructuralPointConnection")) == 8
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(B._model, logger, express_rules=True)
    assert logger.statements == []


def test_a_flexible_frame_reports_its_sway():
    bay()
    wind(wind_speed=60.0, sway_limit=10000.0)
    r = SA.run_analysis()
    assert r["sway"]["status"] == "fail" and any("sways" in w for w in r["warnings"])


def test_bending_is_drawn_on_the_tension_side():
    assert call("new_project", "Lintel")["ok"]
    level = call("storeys")["storeys"][0]["guid"]
    wt = call("wall_types")["types"][0]["guid"]
    for x in (0, 5):
        assert call("create_wall", level, wt, x, -1, x, 1, 3.0)["ok"]
    assert call("create_beam", level, call("beam_types")["types"][0]["guid"], 0, 0, 5, 0, 3.4)["ok"]
    r = call(structure_diagrams, "My")
    assert r["ok"], r
    beam = max(r["members"], key=lambda m: abs(m["value"]))
    base, curve = np.array(beam["base"]), np.array(beam["curve"])
    drop = curve[:, 2] - base[:, 2]
    middle = len(drop) // 2
    assert drop[middle] < -0.2 and abs(drop[0]) < 0.01  # sagging: below the beam, nothing at its pinned ends
    shape = call(structure_diagrams, "deflection")
    bent = next(m for m in shape["members"] if m["guid"] == beam["guid"])
    assert np.array(bent["curve"])[middle][2] < np.array(bent["base"])[middle][2] and shape["unit"] == "mm"


def test_diagrams_follow_the_model_and_refuse():
    assert not call(structure_diagrams, "Q")["ok"]
    bay()
    first = call(structure_diagrams, "N")
    assert len(first["members"]) == 8 and min(m["value"] for m in first["members"]) < 0  # columns in compression
    wind()
    assert len(call(structure_diagrams, "N")["combinations"]) == 1 + 2 * 16
    call("new_project", "Empty")
    assert "nothing" in call(structure_diagrams, "N")["error"] or "no columns" in call(structure_diagrams, "N")["error"]
